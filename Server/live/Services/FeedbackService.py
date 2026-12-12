"""The live voice feedback while a talk is recorded: each talk has its own
clock, from when its recording started or last resumed. Every interval
seconds of it (5), from min_seconds on (10), what is in the recording's
memory (its rolling window, up to 30 s, AudioService) is analysed, scored,
saved as a PartialVoiceResult and sent to the trainer's browser on the
"control" channel, for the live voice graph:

  {"type": "voice", "talk_id", "start_at", "end_at",   (UTC, ISO 8601: when the
                                                         window was recorded)
   "t",                                                 (seconds from the talk's
                                                         start to the window's end,
                                                         pauses included: the
                                                         graph's x)
   "voice_score",                                       (0 to 100)
   "pace", "pitch",                                     (-10 to +10: pace_score,
                                                         pitch_variation_score)
   "speaking_rate", "f0_range"}                         (the raw values: syllables/s, Hz)

The clock is checked after every frame AudioService writes (audio_written,
about every 20 ms), so nothing runs while no talk records: no talk, a paused
one (a pause empties the memory, and resuming starts the clock again) or one
that ended. At 10 s the memory holds about 10 s, at 15 s about 15 s, from
30 s on the last 30 s (window_length is what it really holds). At most one
analysis per talk at a time: a mark that comes while the last one still
runs is skipped. The voice analysis tool waits on a
process of its own, so it runs in a thread (asyncio.to_thread), never on the
event loop the audio and the connections run on; the database work goes
through sync_to_async.

A window that fails (the tool, a short or silent window) is logged and
skipped: the next one comes at the next mark. Nothing is retried.

Talks that ended wait for their final result (the worker's analysis): watch()
starts a check every interval seconds that runs only while one is waiting
(check_results); once a result is in, the trainer's screen gets {"type":
"talk_updated", "talk_id", "status"} and reloads it.
"""
import asyncio
import json
import logging
import tempfile
import time
import uuid
import wave
from datetime import datetime
from pathlib import Path

from asgiref.sync import sync_to_async
from django.db import IntegrityError, transaction

from core.models import PartialVoiceResult, Talk
from core.services.ScoresService import score_result, signed_score
from core.services.VoiceAnalysis import VoiceAnalysis
from live.models import Connection, Recording
from live.Services.AudioService import BYTES_PER_SAMPLE, SAMPLE_RATE, AudioService

logger = logging.getLogger(__name__)


class FeedbackService:
    """The live voice windows of every talk being recorded."""

    def __init__(self, audio: AudioService, connections: dict, interval: float = 5,
                 min_seconds: float = 10):
        # The recordings, with their rolling windows.
        self.audio = audio
        # ConnectionService.connections: where the trainer's channel is, by (session id, kind).
        self.connections = connections
        # Seconds of a talk's clock between two windows; also how often the
        # ended talks' results are checked.
        self.interval = interval
        # Seconds a window needs before it is analysed.
        self.min_seconds = min_seconds
        # The analysis running for each session, if one is.
        self.running: dict[uuid.UUID, asyncio.Task] = {}
        # Each talk's start (UTC), for the windows' t; read once per talk.
        self.started_at: dict[uuid.UUID, datetime] = {}
        # Each talk's speaker's sex (SpeakerProfile.sex), for the tool and the
        # scoring bands; read with the start.
        self.sex: dict[uuid.UUID, str] = {}
        # Talks that have ended and wait for their final result (the worker's
        # analysis): stop_recording (live/views.py) adds each; check_results
        # tells the trainer's screen once it is there.
        self.watching: set[uuid.UUID] = set()
        # The results check (check_loop), while a talk is waiting.
        self.check_task: asyncio.Task | None = None

    async def close(self):
        """Stops the results check and the analyses running (the live process stops)."""
        tasks = [task for task in [self.check_task, *self.running.values()] if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.running.clear()

    def audio_written(self, session_id: uuid.UUID, recording: Recording, now: datetime):
        """After each frame AudioService writes into a recording (`now`: when
        it arrived): the talk's clock. Each time it passes another interval
        since the recording started or last resumed, from min_seconds on
        (10, 15, 20 s ...), what is in the memory is analysed, unless the last
        analysis of this session still runs (that mark is skipped)."""
        mark = int((now - recording.resumed_at).total_seconds() // self.interval)
        if mark <= recording.marks_taken:
            return
        recording.marks_taken = mark
        if mark * self.interval < self.min_seconds or session_id in self.running:
            return
        window = recording.current_window()
        if window is None:
            return
        start_at, pcm = window
        print(f"[feedback] {mark * self.interval:g} s mark: talk {recording.talk_id}, analysing "
              f"{len(pcm) / (SAMPLE_RATE * BYTES_PER_SAMPLE):.2f} s from {start_at.isoformat()}", flush=True)
        task = asyncio.create_task(self.analyse(session_id, recording.talk_id, start_at, pcm))
        self.running[session_id] = task
        task.add_done_callback(lambda _, session_id=session_id: self.running.pop(session_id, None))

    def watch(self, talk_id: uuid.UUID):
        """A talk ended (stop_recording, live/views.py): wait for its final
        result. Starts the results check if it isn't running."""
        self.watching.add(talk_id)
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
        """Tells the trainer's screen when a talk that ended has its final
        result. The analysis runs in the worker (core/tasks.py), another
        process, so this looks the watched talks up in the database: one that
        is COMPLETED or FAILED now gets {"type": "talk_updated", "talk_id",
        "status"} on its session's trainer channel, if open (the screen reloads
        the session: the talk's row, its eye and the graphs), and isn't watched
        any more; a discarded or deleted one is dropped. Still processing (or
        not finished in Django yet): checked again next time."""
        if not self.watching:
            return
        watched = list(self.watching)
        rows = [row async for row in Talk.objects.filter(pk__in=watched).values_list("id", "session_id", "status")]
        self.watching.difference_update(set(watched) - {talk_id for talk_id, _, _ in rows})
        for talk_id, session_id, status in rows:
            if status not in (Talk.Status.COMPLETED, Talk.Status.FAILED, Talk.Status.DISCARDED):
                continue
            self.watching.discard(talk_id)
            # The talk is over: its start isn't needed for windows any more.
            self.started_at.pop(talk_id, None)
            self.sex.pop(talk_id, None)
            if status == Talk.Status.DISCARDED:
                continue
            connection = self.connections.get((session_id, Connection.Kind.TRAINER_AUDIO))
            if connection is None or connection.channel.readyState != "open":
                print(f"[feedback] talk {talk_id} {status}: not sent (no open channel)", flush=True)
                continue
            connection.channel.send(json.dumps({"type": "talk_updated", "talk_id": str(talk_id), "status": status}))
            print(f"[feedback] talk {talk_id} {status}: told the trainer's screen", flush=True)

    async def analyse(self, session_id: uuid.UUID, talk_id: uuid.UUID, start_at: datetime, pcm: bytes):
        """One window: analysed and scored in a thread, saved, sent."""
        began = time.monotonic()
        try:
            if talk_id not in self.started_at:
                self.started_at[talk_id], self.sex[talk_id] = await Talk.objects.values_list(
                    "started_at", "session__speaker__sex").aget(pk=talk_id)
            result = await asyncio.to_thread(self.analyse_window, talk_id, start_at, pcm, self.sex[talk_id])

            def save():
                # Its own savepoint: a duplicate window fails alone, not a
                # transaction around it.
                with transaction.atomic():
                    result.save()

            await sync_to_async(save)()
        except IntegrityError:
            # The same window again (no new audio since the last tick).
            return
        except Exception as error:
            logger.warning("Live voice window of talk %s at %s skipped: %s", talk_id, start_at, error)
            return

        connection = self.connections.get((session_id, Connection.Kind.TRAINER_AUDIO))
        if connection is None or connection.channel.readyState != "open":
            print(f"[feedback] talk {talk_id}: window saved, not sent (no open channel)", flush=True)
            return
        end_at = result.start_at + result.window_length
        connection.channel.send(json.dumps({
            "type": "voice",
            "talk_id": str(talk_id),
            "start_at": result.start_at.isoformat(),
            "end_at": end_at.isoformat(),
            "t": round((end_at - self.started_at[talk_id]).total_seconds(), 1),
            "voice_score": result.voice_score,
            "pace": result.pace_score,
            "pitch": result.pitch_variation_score,
            "speaking_rate": result.mean_speaking_rate,
            "f0_range": result.f0_range_q90_q10,
        }))
        score = None if result.voice_score is None else round(result.voice_score)
        pace = None if result.pace_score is None else round(result.pace_score, 1)
        pitch = None if result.pitch_variation_score is None else round(result.pitch_variation_score, 1)
        print(f"[feedback] talk {talk_id}: window sent after {time.monotonic() - began:.1f} s, "
              f"score {score}, pace {pace}, pitch {pitch} (speaking rate {result.mean_speaking_rate}, "
              f"F0 range {result.f0_range_q90_q10})", flush=True)

    def analyse_window(self, talk_id: uuid.UUID, start_at: datetime, pcm: bytes,
                       sex: str | None) -> PartialVoiceResult:
        """The window's PCM as a WAV in a temporary folder (deleted after),
        through the voice analysis tool, scored with the speaker's `sex`: an
        unsaved PartialVoiceResult.
        Runs in a thread: it waits on the tool's process."""
        with tempfile.TemporaryDirectory() as work:
            wav_path = Path(work) / f"{talk_id}.wav"
            with wave.open(str(wav_path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(BYTES_PER_SAMPLE)
                wav.setframerate(SAMPLE_RATE)
                wav.writeframes(pcm)
            # Talk(pk=...): the window only needs the talk's id.
            result = VoiceAnalysis().get_short_analysis(wav_path, Talk(pk=talk_id), start_at, sex)
        result.voice_score = score_result(result, sex=sex)["voice_score"]
        result.pace_score = signed_score("mean_speaking_rate", result.mean_speaking_rate, sex, partial=True)
        result.pitch_variation_score = signed_score("f0_range_q90_q10", result.f0_range_q90_q10, sex,
                                                    partial=True)
        return result
