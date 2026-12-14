"""ESP32 balance-board simulator, wire format v2 (see simulator/wire_v2.py).

Behaves like the firmware should:

  * One TCP connection to the server: TLS in secure mode, plain in bench mode.
    NONCE -> HELLO (token HMAC) -> STATE. STATE carries stream_on, batch
    interval, rate, mode (passive/active), difficulty (1-5) and the live key.
  * Samples at 100 Hz: CoP x/y (before disturbance), roll/pitch, and the
    disturbance vector. While stream_on, every sample goes into a ring buffer
    (BATCH over TCP, freed on ACK) and into UDP LIVE packets: AES-GCM with the
    live key in secure mode, HMAC with the token in bench mode.
  * Active mode: the board drifts 4 load-cell offsets (in % body weight)
    towards random targets; the limit, drift speed and hold time grow with
    difficulty. The 4 offsets are sent as one vector from the board centre.
  * CMD: CALIBRATE (tilts the board 3 deg left/right in 1 s, then front/back
    in 1 s) and CLEAR_FAULT, each answered with exactly one CMD_RESULT.
  * Answers PING with PONG and STATUS_REQ with STATUS (alive poll).
  * Fault injection: Wi-Fi drop, dropped connection, reboot (new boot_id),
    UDP loss, lost ACKs, sensor fault.

A web UI (default http://127.0.0.1:8088) shows what is sent and lets you
switch each channel between simulated and manual values.

Examples:
    python simulator/esp32_sim.py --bench                             # plain TCP, HMAC UDP
    python simulator/esp32_sim.py --host 1.2.3.4                      # secure, checks pivot.donatotvos.com cert
    python simulator/esp32_sim.py --host 127.0.0.1 --ca-file dev-ca.pem
    python simulator/esp32_sim.py --host 127.0.0.1 --insecure-skip-verify   # dev only
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import socket
import ssl
import sys
import time
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wire_v2 as w  # noqa: E402

FIRMWARE_VERSION = 0x0200
UI_FILE = Path(__file__).resolve().parent / "ui.html"
STATE_TIMEOUT_S = 10      # no STATE this long after HELLO -> reconnect
IDLE_TIMEOUT_S = 15       # no frame from the server this long -> reconnect
LOG_LINES = 300

# The balance model (motion "balance"): a person standing on a wobble board.
# Per axis (x / roll side to side, y / pitch front to back):
#   board:  tilt'' = BAL_GAIN * push + BAL_FALL * tilt - BAL_DAMPING * tilt'
#           (push = the person's CoP plus the board's disturbance, mm). The
#           board tips toward the weight and, left alone, falls further
#           (BAL_FALL > 0), up to MAX_TILT_DEG where it rests on its stop.
#   person: sees the board reaction_ms late and moves the CoP against it,
#           target = -BAL_KP * tilt - BAL_KD * tilt' - BAL_COUNTER * push
#           + drift, reaching it with a muscle lag (BAL_MUSCLE_S). The board's
#           disturbance push is felt through the feet, also late, and mostly
#           leaned against (BAL_COUNTER). The drift is slow random weight shift
#           (breathing, talking, fidgeting): its spread is
#           BAL_NOISE_PER_SWAY_MM * sway_mm, its time scale BAL_DRIFT_S.
# Tuned to look plausible (default settings: about 0.5 deg tilt SD, 80% of
# the time within a third of the maximum tilt, about 20 mm/s CoP speed), not
# measured on a real board.
MAX_TILT_DEG = 4.0          # the board's stop, each way
BAL_GAIN = 0.16             # deg/s^2 per mm of push
BAL_FALL = 0.5              # 1/s^2: how fast the board falls further on its own
BAL_DAMPING = 1.5           # 1/s
BAL_KP = 15.0               # mm of counter-pressure per deg of tilt
BAL_KD = 2.0                # mm per deg/s
BAL_COUNTER = 0.8           # share of the board's disturbance push the person leans against
BAL_MUSCLE_S = 0.1          # s for the CoP to follow what the person wants
BAL_DRIFT_S = 3.0           # s, time scale of the random weight shift
BAL_NOISE_PER_SWAY_MM = 0.3 # drift spread (mm) per mm of the sway setting


class Disturbance:
    """Smooth drift of 4 load-cell offsets (fractions of body weight).

    Picks a random target for each cell within +/- the difficulty's limit,
    eases towards it (smoothstep), holds it, then picks the next one. Higher
    difficulty = bigger limit, faster ramps, shorter holds.
    """

    def __init__(self) -> None:
        self.offsets = [0.0, 0.0, 0.0, 0.0]      # FL, FR, BL, BR
        self._from = [0.0] * 4
        self._to = [0.0] * 4
        self._t = 0.0
        self._ramp = 1.0
        self._hold = 0.0
        self.id = 0

    @staticmethod
    def timing(level: int) -> tuple[float, float]:
        """(ramp seconds, hold seconds) for a difficulty level."""
        lvl = min(5, max(1, level))
        return 3.0 - 0.6 * (lvl - 1), 6.0 - 1.1 * (lvl - 1)

    def step(self, dt: float, active: bool, level: int) -> None:
        self._t += dt
        if not active:
            # Ease back to zero, reusing the current ramp.
            if any(self._to):
                self._start([0.0] * 4, 1.0, 0.0)
        elif self._t >= self._ramp + self._hold:
            limit = w.DIFFICULTY_MAX_BW.get(level, 0.05)
            ramp, hold = self.timing(level)
            self._start([random.uniform(-limit, limit) for _ in range(4)],
                        ramp * random.uniform(0.8, 1.2), hold * random.uniform(0.7, 1.3))
            self.id += 1
        k = min(1.0, self._t / self._ramp) if self._ramp > 0 else 1.0
        k = k * k * (3 - 2 * k)
        self.offsets = [a + (b - a) * k for a, b in zip(self._from, self._to)]

    def _start(self, target: list[float], ramp: float, hold: float) -> None:
        self._from, self._to, self._t, self._ramp, self._hold = list(self.offsets), target, 0.0, ramp, hold


class Board:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.token = a.token.encode()
        self.device_id = a.device_id
        self.t0 = time.monotonic()
        self.log_lines: deque[tuple[int, str]] = deque(maxlen=LOG_LINES)
        self.log_seq = 0

        # Everything the UI can change at runtime.
        self.settings = {
            "cop_source": "sim", "imu_source": "sim", "dist_source": "sim",
            "motion": a.motion, "sway_mm": a.sway_mm, "reaction_ms": a.reaction_ms, "weight_kg": a.weight_kg,
            "tilt_lag_ms": a.tilt_lag_ms, "tilt_speed": a.tilt_speed,
            "manual_cop_x": 0.0, "manual_cop_y": 0.0, "manual_roll": 0.0, "manual_pitch": 0.0,
            "manual_offsets_pct": [0.0, 0.0, 0.0, 0.0],
            "loss": a.loss, "ack_loss": a.ack_loss, "live_per_packet": a.live_per_packet,
            "clock_offset_ms": a.clock_offset_ms,
        }

        # The balance model's state, per axis [x, y]: board tilt (deg) and its
        # rate (deg/s), the person's CoP (mm) and slow weight drift (mm), and
        # the board and its disturbance push over the last 2 s (what the
        # person feels, late).
        self.bal_tilt = [0.0, 0.0]
        self.bal_rate = [0.0, 0.0]
        self.bal_cop = [0.0, 0.0]
        self.bal_drift = [0.0, 0.0]
        self.bal_history: deque[tuple[float, ...]] = deque(maxlen=200)
        # The board without the balancing person (motions sway and still, or a
        # manual CoP), per axis [roll, pitch]: its tilt (deg) and how fast it
        # turns (deg/s). Weight off centre turns it (tilt_speed), centred weight
        # stops it where it is; tilt_lag_ms is its inertia (see board_tilt).
        self.board_tilt = [0.0, 0.0]
        self.board_rate = [0.0, 0.0]

        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.setblocking(False)
        self.ssl_ctx = None if a.bench else self._make_ssl()
        self.aesgcm_cls = None
        if not a.bench:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            self.aesgcm_cls = AESGCM

        self.wifi_up = True
        self.wifi_down_until = 0.0
        self.tcp_writer: asyncio.StreamWriter | None = None
        self.conn_state = "disconnected"
        self.stats = {"udp_sent": 0, "udp_lost": 0, "batches": 0, "acks": 0, "connects": 0,
                      "cmds": 0, "status_replies": 0, "pings": 0}
        self.last_sample: w.Sample | None = None
        self.last_rx = 0.0
        self._boot()

    def _boot(self) -> None:
        """Everything a real reboot resets."""
        self.boot_id = random.getrandbits(32)
        self.boot_t = time.monotonic()
        self.seq = 0
        self.ring: deque[tuple[int, bytes]] = deque(maxlen=self.a.ring_samples)
        self.ring_overflowed = False
        self.last_acked = -1
        self.last_sent = -1
        self.epoch_us: int | None = None          # set from the first PING
        self.streaming = False
        self.rate_hz = 100
        self.batch_interval = 2.0
        self.mode = w.MODE_PASSIVE
        self.difficulty = 0
        self.live_key: bytes | None = None
        self.aesgcm = None
        self.live_counter = 0
        self.live_pending: list[bytes] = []
        self.registered = False
        self.op_state = w.OP_IDLE
        self.fault_code = 0
        self.calibrating_until = 0.0
        self.calib_start = 0.0
        self.cmd_results: dict[int, int] = {}     # cmd_id -> reason, for resent CMDs
        self.dist = Disturbance()

    # ------------------------------------------------------------------ helpers

    def _make_ssl(self) -> ssl.SSLContext:
        a = self.a
        ctx = ssl.create_default_context(cafile=a.ca_file) if a.ca_file else ssl.create_default_context()
        if a.insecure_skip_verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def log(self, msg: str) -> None:
        line = f"[board {self.device_id} +{time.monotonic() - self.t0:7.1f}s] {msg}"
        print(line, flush=True)
        self.log_seq += 1
        self.log_lines.append((self.log_seq, line))

    def board_us(self) -> int:
        """Board clock. Until the first PING of this boot it runs from the
        system clock (flagged CLOCK_UNSYNCED); then epoch = t1 - monotonic,
        set once and never adjusted, like the firmware."""
        off = int(self.settings["clock_offset_ms"] * 1000)
        if self.epoch_us is None:
            return time.time_ns() // 1000 + off
        return self.epoch_us + time.monotonic_ns() // 1000 + off

    def unacked(self) -> int:
        return sum(1 for s, _ in self.ring if s > self.last_acked)

    def send(self, data: bytes) -> None:
        if self.tcp_writer and not self.tcp_writer.is_closing():
            self.tcp_writer.write(data)

    def send_event(self, code: int, args: bytes = b"") -> None:
        if not self.registered:
            return    # events are sent once and not queued, like the firmware
        self.send(w.event(self.board_us(), self.seq, code, args))

    def set_op_state(self, new: int) -> None:
        if new == self.op_state:
            return
        old, self.op_state = self.op_state, new
        self.log(f"op_state {w.OP_NAMES[old]} -> {w.OP_NAMES[new]}")
        self.send_event(w.EV_STATE_CHANGED, w.EV_STATE_CHANGED_ARGS.pack(old, new))

    def resting_op_state(self) -> int:
        if self.fault_code:
            return w.OP_FAULT
        if not self.streaming:
            return w.OP_IDLE
        return w.OP_ACTIVE if self.mode == w.MODE_ACTIVE else w.OP_PASSIVE

    # ------------------------------------------------------------------ sensor model

    def calibration_tilt(self, now: float) -> tuple[float, float] | None:
        """Roll then pitch sweep: centre -> -3 -> +3 -> centre, 1 s each axis."""
        if now >= self.calibrating_until:
            return None
        t = now - self.calib_start
        amp = self.a.calib_deg
        if t < 1.0:
            return -amp * math.sin(2 * math.pi * t), 0.0
        return 0.0, -amp * math.sin(2 * math.pi * (t - 1.0))

    def balance(self, dt: float) -> tuple[float, float, float, float]:
        """One step of the balance model (see BAL_* at the top): the person
        reacts to the board (and its push) as it was reaction_ms ago, the board tips under the
        person's CoP plus the disturbance. With a manual CoP the board tips
        under that instead. Returns the CoP x/y (mm) and roll/pitch (deg),
        without sensor noise."""
        st = self.settings
        dt = min(dt, 0.05)  # a stalled loop mustn't throw the board
        dist = w.disturbance_vector(*getattr(self, "current_offsets", [0.0] * 4))
        self.bal_history.append((self.bal_tilt[0], self.bal_tilt[1], self.bal_rate[0], self.bal_rate[1],
                                 dist[0], dist[1]))
        delay = int(round(float(st["reaction_ms"]) / 10))  # in samples, 100 Hz
        seen = self.bal_history[max(0, len(self.bal_history) - 1 - delay)]
        sigma = BAL_NOISE_PER_SWAY_MM * float(st["sway_mm"]) / math.sqrt(BAL_DRIFT_S / 2)
        for ax, manual_key, drift_scale in ((0, "manual_cop_x", 1.0), (1, "manual_cop_y", 0.7)):
            self.bal_drift[ax] += (-self.bal_drift[ax] / BAL_DRIFT_S * dt
                                   + sigma * math.sqrt(dt) * random.gauss(0, 1))
            if st["cop_source"] == "manual":
                self.bal_cop[ax] = float(st[manual_key])
            else:
                target = (-BAL_KP * seen[ax] - BAL_KD * seen[2 + ax] - BAL_COUNTER * seen[4 + ax]
                          + drift_scale * self.bal_drift[ax])
                self.bal_cop[ax] += (target - self.bal_cop[ax]) * dt / BAL_MUSCLE_S
            push = self.bal_cop[ax] + dist[ax]
            self.bal_rate[ax] += (BAL_GAIN * push + BAL_FALL * self.bal_tilt[ax]
                                  - BAL_DAMPING * self.bal_rate[ax]) * dt
            self.bal_tilt[ax] += self.bal_rate[ax] * dt
            if abs(self.bal_tilt[ax]) >= MAX_TILT_DEG:
                self.bal_tilt[ax] = math.copysign(MAX_TILT_DEG, self.bal_tilt[ax])
                self.bal_rate[ax] = 0.0
        return self.bal_cop[0], self.bal_cop[1], self.bal_tilt[0], self.bal_tilt[1]

    def board_tilt_step(self, cop_x: float, cop_y: float, dt: float) -> tuple[float, float]:
        """One step of the plain board (no balancing person): weight off centre
        turns it toward that side, tilt_speed deg/s for every 100 mm; centred
        weight lets it stop and stay at the tilt it has (it doesn't level out by
        itself). tilt_lag_ms is its inertia: about how long it takes to get to
        that speed, or to stop. It rests on its stop at MAX_TILT_DEG until the
        weight pushes it back. Returns roll and pitch (deg), without sensor noise."""
        st = self.settings
        dt = min(dt, 0.05)  # a stalled loop mustn't throw the board
        follow = min(1.0, dt / max(0.001, float(st["tilt_lag_ms"]) / 1000))
        for ax, cop in ((0, cop_x), (1, cop_y)):
            target = float(st["tilt_speed"]) * cop / 100
            self.board_rate[ax] += (target - self.board_rate[ax]) * follow
            self.board_tilt[ax] += self.board_rate[ax] * dt
            if abs(self.board_tilt[ax]) >= MAX_TILT_DEG:
                self.board_tilt[ax] = math.copysign(MAX_TILT_DEG, self.board_tilt[ax])
                # On the stop it can only turn back.
                if self.board_rate[ax] * self.board_tilt[ax] > 0:
                    self.board_rate[ax] = 0.0
        return self.board_tilt[0], self.board_tilt[1]

    def measure(self, dt: float) -> w.Sample:
        st = self.settings
        now = time.monotonic()
        el = now - self.t0
        flags = 0
        # The balance model only with its own (simulated) person; a CoP set by
        # hand moves the plain board (board_tilt) instead.
        bal = self.balance(dt) if st["motion"] == "balance" and st["cop_source"] == "sim" else None

        # CoP from the (simulated) load cells, before any disturbance offset.
        if st["cop_source"] == "manual":
            x, y = float(st["manual_cop_x"]), float(st["manual_cop_y"])
        else:
            if bal:
                x, y = bal[0], bal[1]
            elif st["motion"] == "sway":
                amp = float(st["sway_mm"])
                x = amp * math.sin(2 * math.pi * 0.31 * el) + 0.25 * amp * math.sin(2 * math.pi * 1.1 * el)
                y = 0.7 * amp * math.sin(2 * math.pi * 0.23 * el + 1.0)
            else:
                x = y = 0.0
            x += random.gauss(0, 0.3)
            y += random.gauss(0, 0.3)
            # Round-trip through 4 cells so the numbers come from the same
            # formula the firmware uses.
            wkg, L = float(st["weight_kg"]), w.HALF_SPAN_MM
            x, y = w.centre_of_pressure(wkg / 4 * (1 - x / L + y / L), wkg / 4 * (1 + x / L + y / L),
                                        wkg / 4 * (1 - x / L - y / L), wkg / 4 * (1 + x / L - y / L))

        # IMU
        if st["imu_source"] == "manual":
            roll, pitch = float(st["manual_roll"]), float(st["manual_pitch"])
        elif bal:
            roll = bal[2] + random.gauss(0, 0.03)
            pitch = bal[3] + random.gauss(0, 0.03)
        else:
            roll, pitch = self.board_tilt_step(x, y, dt)
            roll += random.gauss(0, 0.03)
            pitch += random.gauss(0, 0.03)

        calib = self.calibration_tilt(now)
        if calib:
            roll, pitch = roll + calib[0], pitch + calib[1]
            flags |= w.FLAG_CALIBRATING
        elif self.op_state == w.OP_CALIBRATING:
            self._finish_calibration()

        # Disturbance: 4 offsets -> one vector.
        active = self.streaming and self.mode == w.MODE_ACTIVE and not calib and not self.fault_code
        self.dist.step(dt, active, self.difficulty)
        if st["dist_source"] == "manual":
            offsets = [float(v) / 100 for v in st["manual_offsets_pct"]]
        else:
            offsets = self.dist.offsets
        self.current_offsets = offsets
        dx, dy = w.disturbance_vector(*offsets)
        if any(abs(o) > 1e-4 for o in offsets):
            flags |= w.FLAG_DISTURBANCE

        if self.fault_code:
            flags |= w.FLAG_SENSOR_FAULT
        if self.epoch_us is None:
            flags |= w.FLAG_CLOCK_UNSYNCED
        if self.ring_overflowed:
            flags |= w.FLAG_QUEUE_DROPPED
            self.ring_overflowed = False

        s = w.Sample(self.board_us(), self.seq, x, y, roll, pitch, dx, dy,
                     self.op_state, self.difficulty, flags)
        self.seq += 1
        return s

    def _finish_calibration(self) -> None:
        r_off, p_off = random.gauss(0, 0.2), random.gauss(0, 0.2)
        self.log(f"calibration done (roll offset {r_off:+.2f} deg, pitch offset {p_off:+.2f} deg)")
        self.send_event(w.EV_CALIBRATION_RESULT,
                        w.EV_CALIBRATION_RESULT_ARGS.pack(1, w.R_OK, round(r_off * 100), round(p_off * 100)))
        self.set_op_state(self.resting_op_state())

    # ------------------------------------------------------------------ sampling + UDP

    async def sampler(self) -> None:
        next_tick = time.monotonic()
        last = next_tick
        while True:
            now = time.monotonic()
            if not self.wifi_up and now >= self.wifi_down_until:
                self.wifi_up = True
                self.log(f"*** Wi-Fi BACK: {self.unacked()} unacked samples in buffer")
            sample = self.measure(now - last)
            last = now
            self.last_sample = sample
            if self.op_state not in (w.OP_CALIBRATING,):
                self.set_op_state(self.resting_op_state())

            if self.streaming:
                packed = sample.pack()
                if len(self.ring) == self.ring.maxlen and self.ring[0][0] > self.last_acked:
                    self.ring_overflowed = True     # an unacked sample falls out: real gap
                self.ring.append((sample.seq, packed))
                if self.registered and self.wifi_up:
                    self.live_pending.append(packed)
                    if len(self.live_pending) >= max(1, int(self.settings["live_per_packet"])):
                        self.send_live()
            else:
                self.live_pending.clear()

            next_tick += 1.0 / max(1, self.rate_hz)
            delay = next_tick - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            else:
                next_tick = time.monotonic()

    def send_live(self) -> None:
        pending, self.live_pending = self.live_pending, []
        if random.random() < float(self.settings["loss"]):
            self.stats["udp_lost"] += 1
            return
        if self.a.bench:
            pkt = w.encode_bench(self.token, w.MSG_LIVE, self.device_id, self.boot_id, pending)
        else:
            if self.aesgcm is None:
                return
            pkt = w.encode_live_secure(self.aesgcm, self.device_id, self.boot_id, self.live_counter, pending)
            self.live_counter += 1
        try:
            self.udp.sendto(pkt, (self.a.host, self.a.udp_port))
            self.stats["udp_sent"] += 1
        except (BlockingIOError, OSError):
            self.stats["udp_lost"] += 1

    # ------------------------------------------------------------------ TCP

    async def tcp_loop(self) -> None:
        backoff = 0.5
        while True:
            if not self.wifi_up:
                self.conn_state = "wifi down"
                await asyncio.sleep(0.2)
                continue
            self.conn_state = "connecting"
            try:
                kw = {}
                if self.ssl_ctx:
                    kw = {"ssl": self.ssl_ctx, "server_hostname": self.a.server_name}
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.a.host, self.a.tcp_port, **kw), 10)
            except (OSError, asyncio.TimeoutError, ssl.SSLError) as e:
                self.conn_state = "disconnected"
                self.log(f"TCP connect failed ({e.__class__.__name__}: {e}), retry in {backoff:.1f}s")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 5)
                continue
            backoff = 0.5
            self.stats["connects"] += 1
            try:
                await self.session(reader, writer)
            except (asyncio.IncompleteReadError, ConnectionError, OSError, w.ProtocolError,
                    asyncio.TimeoutError, ssl.SSLError) as e:
                self.log(f"TCP connection lost ({e.__class__.__name__}: {e})")
            finally:
                self.tcp_writer = None
                self.registered = False
                self.live_key = self.aesgcm = None
                self.conn_state = "disconnected"
                writer.close()
            await asyncio.sleep(0.2)

    async def session(self, reader, writer) -> None:
        self.conn_state = "waiting for NONCE"
        ftype, nonce = await asyncio.wait_for(w.read_frame(reader, w.MAX_RX_SERVER_FRAME), IDLE_TIMEOUT_S)
        if ftype != w.F_NONCE or len(nonce) != w.NONCE_LEN:
            raise ConnectionError("expected NONCE")
        flags = (w.HELLO_FLAG_WIFI_POWERSAVE if self.a.powersave else 0) | (w.HELLO_FLAG_BENCH if self.a.bench else 0)
        writer.write(w.frame(w.F_HELLO, w.hello_payload(self.token, nonce, self.device_id, self.boot_id,
                                                        FIRMWARE_VERSION, flags)))
        await writer.drain()
        self.tcp_writer = writer
        self.last_sent = self.last_acked       # resend everything not ACKed
        self.conn_state = "HELLO sent"
        tls = "" if self.a.bench else f", TLS {writer.get_extra_info('ssl_object').version()}"
        self.log(f"connected{tls}, HELLO sent (boot {self.boot_id:#010x}); {self.unacked()} samples to resend")
        hello_t = time.monotonic()

        batcher = asyncio.create_task(self.batcher(writer))
        try:
            while True:
                timeout = IDLE_TIMEOUT_S if self.registered else max(0.1, STATE_TIMEOUT_S - (time.monotonic() - hello_t))
                try:
                    ftype, payload = await asyncio.wait_for(w.read_frame(reader, w.MAX_RX_SERVER_FRAME), timeout)
                except asyncio.TimeoutError:
                    raise ConnectionError("no STATE within 10 s" if not self.registered else "server silent 15 s")
                self.last_rx = time.monotonic()
                self.handle_frame(ftype, payload)
                await writer.drain()
        finally:
            batcher.cancel()

    def handle_frame(self, ftype: int, payload: bytes) -> None:
        if ftype == w.F_STATE:
            self.on_state(payload)
        elif ftype == w.F_ACK:
            boot, seq = w.ACK.unpack(payload)
            if random.random() < float(self.settings["ack_loss"]):
                return                          # pretend it never arrived
            if boot == self.boot_id and seq > self.last_acked:
                self.last_acked = seq
                while self.ring and self.ring[0][0] <= seq:
                    self.ring.popleft()
                self.stats["acks"] += 1
        elif ftype == w.F_PING:
            (t1,) = w.PING.unpack(payload)
            if self.epoch_us is None:
                self.epoch_us = t1 - time.monotonic_ns() // 1000
                self.log("clock set from first PING")
            t2 = self.board_us()
            self.send(w.frame(w.F_PONG, w.PONG.pack(t1, t2, self.board_us())))
            self.stats["pings"] += 1
        elif ftype == w.F_CMD:
            self.on_cmd(payload)
        elif ftype == w.F_STATUS_REQ:
            (poll_id,) = w.STATUS_REQ.unpack(payload)
            self.send(w.frame(w.F_STATUS, w.STATUS.pack(
                poll_id, self.op_state, self.fault_code, int(time.monotonic() - self.boot_t),
                random.randint(-62, -50), int(self.streaming), min(0xFFFF, self.unacked()),
                max(0, self.last_acked) & 0xFFFFFFFF, 140 + random.randint(-5, 5), FIRMWARE_VERSION)))
            self.stats["status_replies"] += 1
        else:
            self.log(f"ignoring unknown frame type {ftype}")

    def on_state(self, payload: bytes) -> None:
        if len(payload) != w.STATE.size:
            raise w.ProtocolError(f"STATE must be {w.STATE.size} bytes, got {len(payload)}")
        on, interval_ms, rate, mode, difficulty, key = w.STATE.unpack(payload)
        if not self.a.bench:
            if key == bytes(32):
                raise w.ProtocolError("secure mode needs a live key in STATE")
            if key != self.live_key:
                self.live_key, self.aesgcm, self.live_counter = key, self.aesgcm_cls(key), 0
        changed = (bool(on), mode, difficulty) != (self.streaming, self.mode, self.difficulty)
        self.streaming = bool(on)
        self.batch_interval = (interval_ms or 2000) / 1000
        if rate and rate != 100:
            self.log(f"STATE asks {rate} Hz; board runs a fixed 100 Hz")
        self.mode = mode if mode in (w.MODE_PASSIVE, w.MODE_ACTIVE) else w.MODE_PASSIVE
        self.difficulty = difficulty if 1 <= difficulty <= 5 else 0
        if not self.registered or changed:
            self.log(f"STATE stream_{'on' if on else 'off'}, {'active' if self.mode else 'passive'}, "
                     f"difficulty {self.difficulty}, batch {self.batch_interval:.1f} s"
                     + ("" if self.a.bench else ", live key set"))
        self.registered = True
        self.conn_state = "registered"
        if self.op_state != w.OP_CALIBRATING:
            self.set_op_state(self.resting_op_state())

    def on_cmd(self, payload: bytes) -> None:
        if len(payload) < w.CMD_HEAD.size:
            raise w.ProtocolError("short CMD")
        cmd_id, cmd = w.CMD_HEAD.unpack_from(payload)
        name = w.CMD_NAMES.get(cmd, f"#{cmd}")
        self.stats["cmds"] += 1
        if cmd_id in self.cmd_results:
            reason = self.cmd_results[cmd_id]
            self.log(f"CMD {name} id {cmd_id} repeated: answering from dedup table")
        else:
            reason = self.run_cmd(cmd)
            self.cmd_results[cmd_id] = reason
            if len(self.cmd_results) > 64:
                self.cmd_results.pop(next(iter(self.cmd_results)))
            self.log(f"CMD {name} id {cmd_id} -> {'ok' if reason == w.R_OK else f'reason {reason}'}")
        self.send_event(w.EV_CMD_RESULT, w.EV_CMD_RESULT_ARGS.pack(cmd_id, int(reason == w.R_OK), reason))

    def run_cmd(self, cmd: int) -> int:
        if cmd == w.CMD_CALIBRATE:
            if self.op_state == w.OP_CALIBRATING:
                return w.R_BUSY
            if self.fault_code:
                return w.R_INVALID_STATE
            self.calib_start = time.monotonic()
            self.calibrating_until = self.calib_start + 2.0
            self.set_op_state(w.OP_CALIBRATING)
            return w.R_OK
        if cmd == w.CMD_CLEAR_FAULT:
            self.fault_code = 0
            self.set_op_state(self.resting_op_state())
            return w.R_OK
        return w.R_UNKNOWN_CMD

    async def batcher(self, writer) -> None:
        while True:
            await asyncio.sleep(self.batch_interval)
            if not self.registered:
                continue
            while True:
                pending = [p for s, p in self.ring if s > self.last_sent][: self.a.max_batch]
                if not pending:
                    break
                last_seq = w.SAMPLE.unpack_from(pending[-1], 0)[1]
                writer.write(w.frame(w.F_BATCH, w.encode_bench(self.token, w.MSG_BATCH, self.device_id,
                                                               self.boot_id, pending)))
                await writer.drain()
                self.last_sent = last_seq
                self.stats["batches"] += 1
                if len(pending) < self.a.max_batch:
                    break

    # ------------------------------------------------------------------ fault injection

    def abort_tcp(self) -> None:
        if self.tcp_writer:
            self.tcp_writer.transport.abort()

    def wifi_drop(self, seconds: float) -> None:
        self.log(f"*** Wi-Fi DROP for {seconds:.0f} s: UDP and TCP dark, still sampling into the buffer")
        self.wifi_up = False
        self.wifi_down_until = time.monotonic() + seconds
        self.abort_tcp()

    def reboot(self) -> None:
        self.log("*** REBOOT: new boot_id, seq from 0, buffer and settings lost")
        self.abort_tcp()
        self._boot()
        self.wifi_up = False
        self.wifi_down_until = time.monotonic() + 1.5      # boot + Wi-Fi join time

    def set_fault(self, code: int) -> None:
        self.fault_code = code
        self.log(f"*** FAULT {code}")
        self.send_event(w.EV_FAULT, w.EV_FAULT_ARGS.pack(code))
        self.set_op_state(w.OP_FAULT)

    async def wifi_chaos(self) -> None:
        if self.a.wifi_drop_at is None:
            return
        await asyncio.sleep(self.a.wifi_drop_at)
        while True:
            self.wifi_drop(self.a.wifi_drop_for)
            if not self.a.wifi_drop_repeat:
                return
            await asyncio.sleep(self.a.wifi_drop_for + self.a.wifi_drop_repeat)

    async def status(self) -> None:
        while True:
            await asyncio.sleep(10)
            s = self.stats
            self.log(f"{self.conn_state} | {w.OP_NAMES[self.op_state]} | seq {self.seq} | udp sent {s['udp_sent']} "
                     f"lost {s['udp_lost']} | batches {s['batches']} acks {s['acks']} | "
                     f"buffer {len(self.ring)} (unacked {self.unacked()})")

    # ------------------------------------------------------------------ UI

    def snapshot(self, since_log: int) -> dict:
        s = self.last_sample
        return {
            "device_id": self.device_id, "mode_build": "bench" if self.a.bench else "secure",
            "server": f"{self.a.host} tcp {self.a.tcp_port} / udp {self.a.udp_port}"
                      + ("" if self.a.bench else f" (TLS name {self.a.server_name})"),
            "conn_state": self.conn_state, "wifi_up": self.wifi_up,
            "wifi_back_in": max(0.0, self.wifi_down_until - time.monotonic()) if not self.wifi_up else 0,
            "boot_id": f"{self.boot_id:#010x}", "uptime_s": round(time.monotonic() - self.boot_t, 1),
            "seq": self.seq, "op_state": w.OP_NAMES[self.op_state], "fault_code": self.fault_code,
            "stream_on": self.streaming, "mode": "active" if self.mode else "passive",
            "difficulty": self.difficulty, "batch_interval_s": self.batch_interval,
            "live_key": bool(self.live_key), "clock_synced": self.epoch_us is not None,
            "buffer": len(self.ring), "buffer_max": self.ring.maxlen, "unacked": self.unacked(),
            "last_acked": self.last_acked, "stats": self.stats,
            "max_offset_pct": w.DIFFICULTY_MAX_BW.get(self.difficulty, 0) * 100,
            "offsets_pct": [round(o * 100, 2) for o in getattr(self, "current_offsets", [0] * 4)],
            "sample": None if s is None else {
                "cop_x": round(s.cop_x, 1), "cop_y": round(s.cop_y, 1),
                "roll": round(s.roll, 2), "pitch": round(s.pitch, 2),
                "dist_x": round(s.dist_x, 1), "dist_y": round(s.dist_y, 1), "flags": s.flags},
            "settings": self.settings,
            "log": [{"id": i, "line": l} for i, l in self.log_lines if i > since_log],
        }

    def apply_settings(self, data: dict) -> None:
        for k, v in data.items():
            if k not in self.settings:
                continue
            if k.endswith("_source") and v not in ("sim", "manual"):
                continue
            if k == "motion" and v not in ("balance", "sway", "still"):
                continue
            if k == "manual_offsets_pct":
                v = [float(x) for x in v][:4]
                if len(v) != 4:
                    continue
            elif isinstance(self.settings[k], (int, float)) and not isinstance(self.settings[k], bool):
                v = float(v)
            self.settings[k] = v

    def action(self, data: dict) -> None:
        act = data.get("action")
        if act == "wifi_drop":
            self.wifi_drop(float(data.get("seconds", 8)))
        elif act == "drop_conn":
            self.log("*** dropping TCP connection")
            self.abort_tcp()
        elif act == "reboot":
            self.reboot()
        elif act == "fault":
            self.set_fault(int(data.get("code", 1)))
        elif act == "clear_fault":
            self.fault_code = 0
            self.set_op_state(self.resting_op_state())
        else:
            raise ValueError(f"unknown action {act!r}")

    async def ui_server(self) -> None:
        if not self.a.ui_port:
            return
        server = await asyncio.start_server(self.handle_http, self.a.ui_host, self.a.ui_port)
        self.log(f"UI on http://{self.a.ui_host}:{self.a.ui_port}")
        async with server:
            await server.serve_forever()

    async def handle_http(self, reader, writer) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            lines = head.decode("latin-1").split("\r\n")
            method, target, _ = lines[0].split(" ", 2)
            headers = {k.strip().lower(): v.strip() for k, v in (l.split(":", 1) for l in lines[1:] if ":" in l)}
            body = await reader.readexactly(int(headers.get("content-length", "0") or 0))
            path, _, query = target.partition("?")
            status, ctype, out = 200, "application/json", b""
            if method == "GET" and path == "/":
                ctype, out = "text/html; charset=utf-8", UI_FILE.read_bytes()
            elif method == "GET" and path == "/api/state":
                since = int(dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("since", 0))
                out = json.dumps(self.snapshot(since)).encode()
            elif method == "POST" and path in ("/api/settings", "/api/action"):
                try:
                    data = json.loads(body or b"{}")
                    (self.apply_settings if path == "/api/settings" else self.action)(data)
                    out = b'{"ok":true}'
                except (ValueError, TypeError) as e:
                    status, out = 400, json.dumps({"ok": False, "error": str(e)}).encode()
            else:
                status, out = 404, b'{"error":"not found"}'
            writer.write(f"HTTP/1.1 {status} OK\r\nContent-Type: {ctype}\r\nContent-Length: {len(out)}\r\n"
                         f"Cache-Control: no-store\r\nConnection: close\r\n\r\n".encode() + out)
            await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError,
                ConnectionError, ValueError):
            pass
        finally:
            writer.close()

    async def run(self) -> None:
        mode = "BENCH (plain TCP, HMAC UDP)" if self.a.bench else (
            f"SECURE (TLS as {self.a.server_name}, AES-GCM UDP)"
            + (" -- CERT CHECK OFF" if self.a.insecure_skip_verify else ""))
        self.log(f"boot {self.boot_id:#010x}, device {self.device_id}, {mode} -> {self.a.host} "
                 f"tcp {self.a.tcp_port} udp {self.a.udp_port}")
        await asyncio.gather(self.sampler(), self.tcp_loop(), self.wifi_chaos(), self.status(), self.ui_server())


def env(name: str, default):
    v = os.environ.get(name)
    if v is None:
        return default
    return type(default)(v) if default is not None and not isinstance(default, bool) else v


def main() -> None:
    p = argparse.ArgumentParser(description="ESP32 balance board simulator (wire format v2)",
                                formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--device-id", type=int, default=env("SIM_DEVICE_ID", 1))
    p.add_argument("--token", default=env("SIM_TOKEN", "demo-token-1"), help="device token (HMAC key)")
    p.add_argument("--host", default=env("SIM_HOST", "127.0.0.1"), help="server address to connect to")
    p.add_argument("--server-name", default=env("SIM_SERVER_NAME", "pivot.donatotvos.com"),
                   help="TLS name (SNI) the certificate must match")
    p.add_argument("--udp-port", type=int, default=env("SIM_UDP_PORT", 9000))
    p.add_argument("--tcp-port", type=int, default=env("SIM_TCP_PORT", 9001))
    p.add_argument("--bench", action="store_true", default=os.environ.get("SIM_BENCH") == "1",
                   help="bench build: plain TCP, HMAC on UDP. Fixed for the whole run")
    p.add_argument("--ca-file", default=env("SIM_CA_FILE", None), help="CA bundle to trust instead of the system roots")
    p.add_argument("--insecure-skip-verify", action="store_true",
                   default=os.environ.get("SIM_INSECURE_SKIP_VERIFY") == "1",
                   help="DEV ONLY: TLS without certificate check")
    p.add_argument("--ui-host", default=env("SIM_UI_HOST", "127.0.0.1"))
    p.add_argument("--ui-port", type=int, default=env("SIM_UI_PORT", 8088), help="0 = no UI")
    p.add_argument("--motion", choices=["balance", "sway", "still"], default="balance",
                   help="balance: a person balancing on the board (realistic); sway: fixed sine waves; still: no movement")
    p.add_argument("--sway-mm", type=float, default=30.0,
                   help="sway: amplitude; balance: how restless the person is")
    p.add_argument("--reaction-ms", type=float, default=300.0,
                   help="balance: how late the person reacts to the board tipping")
    p.add_argument("--tilt-speed", type=float, default=2.0,
                   help="sway, still or a manual CoP: how fast the board turns, deg/s for every 100 mm the weight is off centre")
    p.add_argument("--tilt-lag-ms", type=float, default=500.0,
                   help="sway, still or a manual CoP: the board's inertia, about how long it takes to get going or stop")
    p.add_argument("--weight-kg", type=float, default=75.0)
    p.add_argument("--loss", type=float, default=0.0, help="fraction of UDP packets to drop")
    p.add_argument("--ack-loss", type=float, default=0.0, help="fraction of ACKs to ignore")
    p.add_argument("--live-per-packet", type=int, default=5, help="samples per UDP LIVE packet")
    p.add_argument("--wifi-drop-at", type=float, help="seconds after start to drop Wi-Fi")
    p.add_argument("--wifi-drop-for", type=float, default=8.0)
    p.add_argument("--wifi-drop-repeat", type=float, default=0.0, help="repeat drops every N s (0 = once)")
    p.add_argument("--clock-offset-ms", type=float, default=0.0)
    p.add_argument("--ring-samples", type=int, default=2000, help="ring buffer size (2000 = 20 s at 100 Hz)")
    p.add_argument("--max-batch", type=int, default=500, help="max samples per BATCH frame")
    p.add_argument("--calib-deg", type=float, default=3.0, help="calibration tilt amplitude")
    p.add_argument("--powersave", action="store_true", help="report Wi-Fi modem sleep as ON in HELLO")
    a = p.parse_args()
    if a.bench and (a.ca_file or a.insecure_skip_verify):
        p.error("--ca-file / --insecure-skip-verify only apply to secure mode")
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    try:
        asyncio.run(Board(a).run(), loop_factory=loop_factory)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
