"""What the live services share to get their results to the trainer's screen,
and the watching of ended talks' final results.

The two live services (the voice windows, from the trainer's mic; the
stability windows, from the board) each make their own windows and score them; this is what they then
both do with them:

- send(): a message on the session's "control" channels (the trainer's
  browser and the speaker's phone), whichever are open;
- talk_info(): the talk's start (for a window's t) and the speaker's sex (for
  the voice tool and bands), read once per talk and kept until forget();
- save_window(): a window saved in a savepoint of its own; the same window
  again (the database's unique window) is skipped, not an error.

Talks that ended wait for their final results (the worker's two jobs): the
voice one (the talk COMPLETED or FAILED) and the stability one (its
FullStabilityResult). watch() starts a check every interval seconds that runs
only while one is waiting (check_results); each time one of the two comes in,
the trainer's screen gets {"type": "talk_updated", "talk_id", "status"} and
reloads it. The stability result is waited for up to STABILITY_WATCH_SECONDS
(a talk with too few samples never gets one).
"""
import asyncio
import json
import logging
import time
import uuid
from datetime import datetime

from asgiref.sync import sync_to_async
from django.db import IntegrityError, transaction

from core.models import FullStabilityResult, Talk
from live.models import Connection

logger = logging.getLogger(__name__)

# How long after a talk ended its stability result is waited for: its job runs
# 5 s after End talk and tries late samples again (30 s, then 60 s later).
STABILITY_WATCH_SECONDS = 180


class FeedbackService:
    """The live services' shared part, and the ended talks' final results."""

    def __init__(self, connections: dict, interval: float = 5):
        # ConnectionService.connections: where the trainer's channel is, by (session id, kind).
        self.connections = connections
        # How often the ended talks' results are checked, seconds.
        self.interval = interval
        # Each talk's start (UTC) and speaker's sex (SpeakerProfile.sex), read
        # once per talk (talk_info), until forget().
        self.talks: dict[uuid.UUID, tuple[datetime, str | None]] = {}
        # Talks that have ended and wait for their final results (the worker's
        # jobs), each with which are in ("voice", "stability") and when it
        # began waiting ("since", monotonic): a talk's recording stopping
        # adds each; check_results tells the trainer's screen as each comes in.
        self.watching: dict[uuid.UUID, dict] = {}
        # The results check (check_loop), while a talk is waiting.
        self.check_task: asyncio.Task | None = None

    async def close(self):
        """Stops the results check (the live process stops)."""
        if self.check_task is not None:
            self.check_task.cancel()
            await asyncio.gather(self.check_task, return_exceptions=True)

    def send(self, session_id: uuid.UUID, message: dict, kinds=tuple(Connection.Kind)) -> bool:
        """`message` as JSON on the "control" channel of each of the session's
        connections of these `kinds` (the trainer's browser and the speaker's
        phone unless told otherwise) that is open. False, with nothing sent,
        when none is (no connection, or dropped)."""
        payload = json.dumps(message)
        sent = False
        for kind in kinds:
            connection = self.connections.get((session_id, kind))
            if connection is not None and connection.channel.readyState == "open":
                connection.channel.send(payload)
                sent = True
        return sent

    async def talk_info(self, talk_id: uuid.UUID) -> tuple[datetime, str | None]:
        """The talk's start (UTC) and its speaker's sex, from the database the
        first time, then kept until forget()."""
        if talk_id not in self.talks:
            self.talks[talk_id] = await Talk.objects.values_list(
                "started_at", "session__speaker__sex").aget(pk=talk_id)
        return self.talks[talk_id]

    async def save_window(self, result) -> bool:
        """Saves a live window (a PartialVoiceResult or PartialStabilityResult)
        in a savepoint of its own, so a duplicate fails alone, not a transaction
        around it. False for the same window again (the database's unique
        window); other errors are raised."""
        def save():
            with transaction.atomic():
                result.save()

        try:
            await sync_to_async(save)()
        except IntegrityError:
            return False
        return True

    def forget(self, talk_id: uuid.UUID):
        """The talk is over: its start and speaker's sex go."""
        self.talks.pop(talk_id, None)

    def watch(self, talk_id: uuid.UUID):
        """A talk ended: wait for its final
        results. Starts the results check if it isn't running."""
        self.watching.setdefault(talk_id, {"voice": False, "stability": False, "since": time.monotonic()})
        if self.check_task is None or self.check_task.done():
            self.check_task = asyncio.create_task(self.check_loop())

    async def check_loop(self):
        """Every interval seconds, while a talk is waiting: check_results. Stops
        once none is."""
        while self.watching:
            await asyncio.sleep(self.interval)
            try:
                await self.check_results()
            except Exception as error:
                # Checked again interval seconds later.
                logger.warning("Checking the ended talks' results failed: %s", error)

    async def check_results(self):
        """Tells the trainer's screen as each final result of a talk that ended
        comes in. The worker's jobs run in another process, so this looks the
        watched talks up in the database:

        - voice: the talk COMPLETED or FAILED now;
        - stability: the talk has its FullStabilityResult now.

        Each that came in sends {"type": "talk_updated", "talk_id", "status"}
        on its session's trainer channel, if open (the screen reloads the
        session: the talk's row, its eye and the graphs). A talk is no longer
        watched once both are in, or once its voice is in and its stability
        hasn't come STABILITY_WATCH_SECONDS after it ended; a discarded or
        deleted one is dropped. Still waiting: checked again next time."""
        if not self.watching:
            return
        watched = list(self.watching)
        rows = [row async for row in Talk.objects.filter(pk__in=watched).values_list("id", "session_id", "status")]
        with_stability = {talk_id async for talk_id in FullStabilityResult.objects.filter(
            talk_id__in=watched).values_list("talk_id", flat=True)}
        for talk_id in set(watched) - {talk_id for talk_id, _, _ in rows}:
            self.watching.pop(talk_id, None)
        for talk_id, session_id, status in rows:
            state = self.watching.get(talk_id)
            if state is None:
                continue
            if status == Talk.Status.DISCARDED:
                del self.watching[talk_id]
                self.forget(talk_id)
                continue
            came_in = []
            if not state["voice"] and status in (Talk.Status.COMPLETED, Talk.Status.FAILED):
                state["voice"] = True
                came_in.append("voice")
                # The talk is over: its start isn't needed for windows any more.
                self.forget(talk_id)
            if not state["stability"] and talk_id in with_stability:
                state["stability"] = True
                came_in.append("stability")
            if state["voice"] and (state["stability"]
                                   or time.monotonic() - state["since"] > STABILITY_WATCH_SECONDS):
                del self.watching[talk_id]
            if not came_in:
                continue
            if not self.send(session_id, {"type": "talk_updated", "talk_id": str(talk_id), "status": status}):
                print(f"[feedback] talk {talk_id} {', '.join(came_in)} in: not sent (no open channel)", flush=True)
                continue
            print(f"[feedback] talk {talk_id} {', '.join(came_in)} in ({status}): told the trainer's screen",
                  flush=True)
