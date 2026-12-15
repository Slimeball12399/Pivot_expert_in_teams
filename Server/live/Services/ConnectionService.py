"""The live process's WebRTC connections, kept in memory only.

Django checks who is asking (request.user has a live session) and passes the
session id, user id and kind to the live process's internal API; a
ConnectionService then creates, answers and closes the peer connections
(live.models.Connection). There is no database row for a connection: a live
restart forgets them all, and the browsers connect again (they have to, the
peers are gone).

One ConnectionService per live process, made by run_live and handed to the
internal API: it owns the current connections. One connection per session
and kind: a new offer for the same session and kind replaces the old peer (a
reload or a reconnect), so a second tab can't open a second mic. Only the user
the offer was made for can answer it, and only once.

The speaker's phone connects the same way (kind SPEAKER_FEEDBACK, offered
after Django checked the session is live and shown on the phone): its channels
only carry what the live process sends. It gets the trainer's feedback
(voice, stability, board_status, talk_updated), the board's live samples, the
talk events (start, pause, resume, end) and, when the session closes, a
session_ended. Its commands are refused, and its dropping never pauses the
talk or starts the reconnect timer.

A trainer whose connection drops has reconnect_timeout seconds (10 minutes)
to connect again; if no connection of theirs comes up by then, the session
is finished: its open talk failed (Talk FAILED, its recording closed), the
connections closed. The timer lives in this process only: a live restart
forgets it.

All of it runs on the live process's one event loop, so no locks: but every
await is a point where another request can replace the same connection, so
the methods check after awaiting that theirs is still the current one.
"""

import asyncio
import json
import logging
import uuid

from asgiref.sync import sync_to_async
from aiortc import (
    RTCConfiguration,
    RTCIceServer,
    RTCIceTransportPolicy,
    RTCPeerConnection,
    RTCSessionDescription,
)
from django.core.exceptions import ValidationError
from django.utils import timezone

from accounts.models import User
from core.models import Session, Talk
from core.services.SessionsService import end_session
from live.models import Connection
from live.Services.AudioService import AudioService
from live.Services.CommandsService import Command, CommandsService
from live.turn import LIVE_TTL_SECONDS, turn_credentials

logger = logging.getLogger(__name__)

# Error codes (ValidationError.code) the internal API turns into responses.
CONNECTION_NOT_FOUND = "connection_not_found"
NOT_WAITING_FOR_ANSWER = "not_waiting_for_answer"
CONNECTION_REPLACED = "connection_replaced"


class ConnectionService:
    """The live process's current connections, and what can be done with them."""

    def __init__(self, ice_servers: list[str], commands: CommandsService, audio: AudioService,
                 turn_secret: str = "", relay_only: bool = False, offer_timeout: float = 30,
                 reconnect_timeout: float = 600, farewell_delay: float = 0.5):
        # STUN/TURN server URLs every peer is made with (settings.RTC_ICE_SERVERS).
        self.ice_servers = ice_servers
        # Signs the peers' own TURN credentials (settings.TURN_SECRET).
        self.turn_secret = turn_secret
        # Only relayed paths, through the TURN server (settings.RTC_RELAY_ONLY):
        # on the VPS, where the live process isn't reachable from outside and
        # coturn is the only way in. Off locally, where it connects directly.
        self.relay_only = relay_only
        # Runs what arrives on the connections' control channels, and pauses
        # the talk when a trainer's connection drops.
        self.commands = commands
        # Reads the trainer's audio track into the session's recording.
        self.audio = audio
        # Seconds an offer may wait to be answered and connected before it is thrown away.
        self.offer_timeout = offer_timeout
        # Seconds a dropped trainer has to connect again before the session is finished.
        self.reconnect_timeout = reconnect_timeout
        # Seconds the speaker's phone gets, after its session_ended is sent,
        # before the connection is closed: a message sent just before closing
        # can be lost.
        self.farewell_delay = farewell_delay
        # The current connections, by (session_id, kind) (Connection.key).
        self.connections: dict[tuple[uuid.UUID, Connection.Kind], Connection] = {}
        # The running reconnect timers (time_out), by the dropped connection's key.
        self.timeouts: dict[tuple[uuid.UUID, Connection.Kind], asyncio.Task] = {}
        # Awaited when a session is closed: on_session_closed(session_id).
        # None: nothing.
        self.on_session_closed = None
        # Whether a session's board is connected now: board_state(session_id) ->
        # True, False, or None without a board. Told to the trainer's screen when its channel opens.
        self.board_state = None

    async def create_offer(self, session_id: uuid.UUID, user_id: uuid.UUID,
                           kind: Connection.Kind) -> str:
        """Creates the peer connection for this session and kind and returns
        its offer (an SDP). An existing one for the same session and kind is
        closed first: the newest request wins. Django has already checked that
        `user_id` may connect to `session_id` as `kind`.

        The offer has a "control" data channel, a "board" data channel
        (unordered, no retransmits) for the board's live samples and, for
        TRAINER_AUDIO, an audio track the server only receives. It holds every ICE candidate
        (aiortc gathers them all before setLocalDescription returns), so no
        trickle ICE. Not connected within offer_timeout seconds: closed and removed.
        """
        # TURN needs credentials, made fresh for each peer; STUN doesn't.
        ice_servers = []
        for url in self.ice_servers:
            if url.startswith(("turn:", "turns:")) and self.turn_secret:
                username, credential = turn_credentials(self.turn_secret, "live", LIVE_TTL_SECONDS)
                ice_servers.append(RTCIceServer(urls=url, username=username, credential=credential))
            else:
                ice_servers.append(RTCIceServer(urls=url))
        peer = RTCPeerConnection(RTCConfiguration(
            iceServers=ice_servers,
            iceTransportPolicy=RTCIceTransportPolicy.RELAY if self.relay_only else RTCIceTransportPolicy.ALL))
        if kind == Connection.Kind.TRAINER_AUDIO:
            peer.addTransceiver("audio", direction="recvonly")
        connection = Connection(
            session_id=session_id, user_id=user_id, kind=kind, peer=peer,
            channel=peer.createDataChannel("control"), now=timezone.now())
        connection.board_channel = peer.createDataChannel("board", ordered=False, maxRetransmits=0)

        # In first, so a request arriving during the awaits below replaces this one.
        old = self.connections.get(connection.key)
        self.connections[connection.key] = connection
        if old is not None:
            await old.close()

        @peer.on("connectionstatechange")
        async def on_state_change():
            # A replaced peer's last events (closing) say nothing about the current one.
            if self.connections.get(connection.key) is not connection:
                return
            if peer.connectionState == "connected":
                connection.mark_connected(timezone.now())
                # Back in time: the session goes on.
                timeout = self.timeouts.pop(connection.key, None)
                if timeout is not None:
                    timeout.cancel()
            elif (peer.connectionState in ("disconnected", "failed")
                    and connection.state != Connection.State.DISCONNECTED):
                await self.connection_dropped(connection)

        @peer.on("track")
        def on_track(track):
            # The trainer's mic. The reading task lives as long as the track;
            # kept on the connection, so it isn't garbage collected meanwhile.
            if (track.kind == "audio" and connection.kind == Connection.Kind.TRAINER_AUDIO
                    and self.connections.get(connection.key) is connection):
                connection.audio_task = asyncio.create_task(self.audio.read(connection, track))

        @connection.channel.on("open")
        def on_open():
            # The board's state from the start, so a screen (re)loaded while the
            # board is away shows it too.
            state = self.board_state(session_id) if self.board_state is not None else None
            if state is not None:
                self.send_board_status(connection, state)

        if kind == Connection.Kind.SPEAKER_FEEDBACK:
            @connection.channel.on("open")
            async def on_speaker_open():
                # Where the talks stand now, so a phone that joins in the middle
                # of a talk, or reconnects, doesn't wait for the next event:
                # {"type": "snapshot", "talk": {"id", "number", "status"}, or null
                # when no talk is going on}.
                open_talk = await (Talk.objects.filter(
                    session_id=session_id, status__in=[Talk.Status.RECORDING, Talk.Status.PAUSED])
                    .values("id", "status", "started_at").afirst())
                talk = None
                if open_talk is not None:
                    # Its place in the session, 1 to n, as the commands count it:
                    # discarded talks don't count.
                    number = await (Talk.objects.filter(session_id=session_id, started_at__lte=open_talk["started_at"])
                                    .exclude(status=Talk.Status.DISCARDED).acount())
                    talk = {"id": str(open_talk["id"]), "number": number, "status": open_talk["status"]}
                if self.connections.get(connection.key) is connection and connection.channel.readyState == "open":
                    connection.channel.send(json.dumps({"type": "snapshot", "talk": talk}))

        @connection.channel.on("message")
        async def on_message(message):
            if self.connections.get(connection.key) is connection:
                await self.commands.handle(connection, message)

        async def expire():
            await asyncio.sleep(self.offer_timeout)
            if (self.connections.get(connection.key) is connection
                    and connection.state != Connection.State.CONNECTED):
                del self.connections[connection.key]
                await peer.close()

        offer = await peer.createOffer()
        await peer.setLocalDescription(offer)
        if self.connections.get(connection.key) is not connection:
            # Replaced while the offer was being made: this peer is closed already.
            raise ValidationError("A newer connection request replaced this one.",
                                  code=CONNECTION_REPLACED)
        connection.expiry = asyncio.create_task(expire())
        return peer.localDescription.sdp

    async def connection_dropped(self, connection: Connection):
        """The connection was lost: marks it disconnected and, for the
        trainer's, runs the pause_talk command, the same as the trainer
        pausing, so the dropped stretch doesn't count as recorded, and starts
        the reconnect timer (time_out): the trainer resumes after
        reconnecting, or after reconnect_timeout the session is finished. No
        reply: the channel is gone. No talk going on, or a paused one, is
        fine: then there is nothing to pause.

        The pause starts now, a few seconds after the last audio arrived (ICE
        takes that long to notice); with the audio side it becomes the time
        of the last frame."""
        connection.mark_disconnected(timezone.now())
        if connection.kind != Connection.Kind.TRAINER_AUDIO:
            return
        # One timer per drop: a connection that drops again before coming back keeps it.
        if connection.key not in self.timeouts:
            self.timeouts[connection.key] = asyncio.create_task(
                self.time_out(connection.session_id, connection.user_id))
        try:
            await self.commands.run_command(connection, Command.PAUSE_TALK)
        except ValidationError:
            # no_open_talk, or invalid_transition for a talk already paused.
            pass
        except Exception:
            logger.exception("Pausing the talk of dropped %s failed", connection)

    async def accept_answer(self, session_id: uuid.UUID, user_id: uuid.UUID,
                            kind: Connection.Kind, sdp: str) -> Connection:
        """Sets the browser's answer on the connection the offer was made for,
        and returns it. Only the same user, and only once: a connection that
        doesn't exist and someone else's give the same error, so the internal
        API doesn't reveal which sessions are connected. ICE and DTLS then run
        by themselves; the state change handler in create_offer marks it connected."""
        connection = self.connections.get((session_id, kind))
        if connection is None or connection.user_id != user_id:
            raise ValidationError("There is no connection waiting for you.",
                                  code=CONNECTION_NOT_FOUND)
        if connection.state != Connection.State.WAITING_FOR_ANSWER:
            raise ValidationError("This offer has been answered already.",
                                  code=NOT_WAITING_FOR_ANSWER)

        # Before the await, so a second answer arriving meanwhile is refused.
        connection.mark_answered()
        await connection.peer.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="answer"))
        return connection

    async def time_out(self, session_id: uuid.UUID, user_id: uuid.UUID):
        """The reconnect timer of a dropped trainer: after reconnect_timeout
        seconds without a connection of theirs coming up (that cancels it),
        the session is finished, in the same order as Finish session: the
        open talk's recording is closed (its file stays, complete), the
        session's connections closed, then end_session() with that talk
        FAILED instead of processed (end_session is where a recording will
        be uploaded). A session that isn't live any more (the trainer ended
        it meanwhile) is left as it is."""
        await asyncio.sleep(self.reconnect_timeout)
        self.timeouts.pop((session_id, Connection.Kind.TRAINER_AUDIO), None)

        # The talk going on, if the session is still live (Django's async ORM).
        open_talks = [talk_id async for talk_id in Talk.objects.filter(
            session_id=session_id, session__status=Session.Status.LIVE,
            status__in=[Talk.Status.RECORDING, Talk.Status.PAUSED]).values_list("id", flat=True)]
        for talk_id in open_talks:
            self.audio.finish_recording(talk_id)
        await self.close_session(session_id, reason="trainer_lost")
        try:
            trainer = await User.objects.aget(pk=user_id)
            await sync_to_async(end_session)(trainer, session_id, open_talk_status=Talk.Status.FAILED)
        except ValidationError:
            # Not live any more: nothing to finish.
            return
        except Exception:
            logger.exception("Finishing session %s after the reconnect timeout failed", session_id)
            return
        logger.info("Session %s finished: the trainer didn't reconnect within %s s",
                    session_id, self.reconnect_timeout)

    async def board_changed(self, session_id: uuid.UUID, connected: bool):
        """The session's board dropped (connected False: its TCP connection
        closed or went silent) or is back (True), from the board gateway.
        Dropped: the open talk is paused with the pause_talk command, as when
        the trainer's own connection drops, so no stretch is recorded without
        stability data; resuming is the trainer's (Resume), and it is refused
        until the board is back (CommandsService). Either way the trainer's
        screen is told (send_board_status). No trainer's connection: nothing
        to pause (a talk only records while it is there)."""
        trainer = self.connections.get((session_id, Connection.Kind.TRAINER_AUDIO))
        if trainer is not None and not connected:
            try:
                await self.commands.run_command(trainer, Command.PAUSE_TALK)
            except ValidationError:
                # no_open_talk, or invalid_transition for a talk already paused.
                pass
            except Exception:
                logger.exception("Pausing the talk of %s after its board dropped failed", trainer)
        for kind in Connection.Kind:
            connection = self.connections.get((session_id, kind))
            if connection is not None:
                self.send_board_status(connection, connected)

    def send_board_status(self, connection: Connection, connected: bool):
        """{"type": "board_status", "state": "online" or "offline"} on the
        connection's control channel, if it is open: the live screen and the
        phone show a bar while the board is away."""
        if connection.channel.readyState == "open":
            connection.channel.send(json.dumps({"type": "board_status",
                                                "state": "online" if connected else "offline"}))

    def send_board_sample(self, session_id: uuid.UUID, sample) -> bool:
        """The board's newest live sample (anything with roll, pitch, cop_x,
        cop_y and t_us, as live.board_comms.protocol.Sample) to the session's
        trainer and speaker's phone, on their "board" channels:

          {"t": board time in ms since the epoch (UTC), "roll", "pitch" (deg),
           "cop_x", "cop_y" (mm from the board centre)}

        False, and nothing sent, while none of their channels is open (no
        connection, not connected yet, or dropped): a live sample is only worth
        anything now. Called by the board gateway for every LIVE packet."""
        payload = json.dumps({
            "t": sample.t_us // 1000,
            "roll": round(sample.roll, 2),
            "pitch": round(sample.pitch, 2),
            "cop_x": round(sample.cop_x, 1),
            "cop_y": round(sample.cop_y, 1),
        })
        sent = False
        for kind in Connection.Kind:
            connection = self.connections.get((session_id, kind))
            if connection is not None and connection.board_channel is not None and connection.board_channel.readyState == "open":
                connection.board_channel.send(payload)
                sent = True
        return sent

    async def close_session(self, session_id: uuid.UUID, reason: str = "finished") -> bool:
        """Closes and removes every connection of the session (ending or
        aborting it), stops its reconnect timer, and returns whether there
        was a connection. The speaker's phone, if connected, is told first:
        {"type": "session_ended", "reason": "finished", or "trainer_lost" when
        the trainer didn't come back in time}, then given farewell_delay
        seconds to receive it."""
        for key in [key for key in self.timeouts if key[0] == session_id]:
            timeout = self.timeouts.pop(key)
            if timeout is not asyncio.current_task():
                timeout.cancel()
        phone = self.connections.get((session_id, Connection.Kind.SPEAKER_FEEDBACK))
        if phone is not None and phone.channel.readyState == "open":
            phone.channel.send(json.dumps({"type": "session_ended", "reason": reason}))
            await asyncio.sleep(self.farewell_delay)
        connections = [connection for connection in self.connections.values()
                       if connection.session_id == session_id]
        for connection in connections:
            del self.connections[connection.key]
            await connection.close()
        if self.on_session_closed is not None:
            await self.on_session_closed(session_id)
        return bool(connections)
