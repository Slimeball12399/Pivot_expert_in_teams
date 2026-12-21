#!/usr/bin/env python3
"""Log the PIVOT board's raw load-cell counts to a CSV file, read from the board's web API.

No firmware change needed: it polls http://<board>/api/b, the same endpoint the page
uses, and writes one row per poll:

  pc_time         PC clock when the reply arrived (ISO 8601, ms)
  board_ms        board clock (ms since boot) of that status snapshot
  raw_FL..raw_BR  raw NAU7802 counts per cell (sign-corrected, before tare and scale)

The raw counts are only in the status snapshot, so there is one row per poll (default
every 0.5 s). Faster polling gives more rows but every poll is a new connection, and
with the TLS server link up the board has little memory to spare: close the web page
while logging if requests start failing.

Cell -> mux channel on the board (include/build_config.h, from 2026-12-15; logs taken
before then used FL ch2, FR ch3, BL ch0, BR ch1):
  FL = ch3, FR = ch1, BL = ch2, BR = ch0 (BR counts down natively: sign -1 on the board)

Usage:
  python tools/log_loadcells.py                      # until Ctrl+C, file named by date
  python tools/log_loadcells.py -d 120 -o run1.csv   # 2 minutes into run1.csv
  python tools/log_loadcells.py -i 0.25              # 4 rows per second

Only the Python standard library is used.
"""
import argparse
import csv
import datetime as dt
import http.client
import json
import sys
import time
import urllib.error
import urllib.request

CELLS = ("FL", "FR", "BL", "BR")   # F = front, B = back
HEADER = ["pc_time", "board_ms"] + [f"raw_{c}" for c in CELLS]


def fetch(host, timeout):
    # s=<huge>: no graph samples in the reply, only the status snapshot (smaller, kinder to the board)
    with urllib.request.urlopen(f"http://{host}/api/b?s=4000000000", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser(description="Log PIVOT raw load-cell counts to CSV over HTTP.")
    ap.add_argument("--host", default="10.205.155.14", help="board IP or name (default 10.205.155.14)")
    ap.add_argument("-o", "--out", help="CSV file (default loadcells_YYYYmmdd_HHMMSS.csv)")
    ap.add_argument("-d", "--duration", type=float, default=0.0, help="seconds to log (0 = until Ctrl+C)")
    ap.add_argument("-i", "--interval", type=float, default=0.5, help="seconds between polls (default 0.5)")
    ap.add_argument("-t", "--timeout", type=float, default=2.0, help="per-request timeout, s (default 2)")
    args = ap.parse_args()

    out = args.out or dt.datetime.now().strftime("loadcells_%Y%m%d_%H%M%S.csv")
    rows = errors = reboots = 0
    last_board_ms = None
    t0 = time.monotonic()
    last_print = t0

    print(f"logging raw counts from http://{args.host}/api/b -> {out}  (Ctrl+C to stop)")
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        try:
            while (args.duration <= 0) or (time.monotonic() - t0 < args.duration):
                started = time.monotonic()
                try:
                    d = fetch(args.host, args.timeout)
                except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
                    errors += 1
                    if errors == 1 or errors % 20 == 0:
                        print(f"  request failed ({errors}): {e}", file=sys.stderr)
                    time.sleep(max(0.0, args.interval - (time.monotonic() - started)))
                    continue

                board_ms = int(d.get("t", 0))
                if (last_board_ms is not None) and (board_ms < last_board_ms):
                    reboots += 1
                    print(f"  board restarted (uptime {last_board_ms} -> {board_ms} ms)", file=sys.stderr)
                last_board_ms = board_ms
                raw = [c.get("raw", "") for c in d.get("lc", {}).get("cells", [{}] * 4)]
                w.writerow([dt.datetime.now().isoformat(timespec="milliseconds"), board_ms] + raw)
                f.flush()
                rows += 1

                if time.monotonic() - last_print >= 2.0:
                    last_print = time.monotonic()
                    print(f"  {time.monotonic() - t0:6.1f} s  rows {rows}  raw " + "  ".join(
                        f"{c} {v:>9}" for c, v in zip(CELLS, raw)))
                time.sleep(max(0.0, args.interval - (time.monotonic() - started)))
        except KeyboardInterrupt:
            pass

    print(f"done: {rows} rows in {time.monotonic() - t0:.1f} s, failed requests {errors}, "
          f"board restarts {reboots} -> {out}")


if __name__ == "__main__":
    main()
