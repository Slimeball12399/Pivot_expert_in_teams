"""The live voice feedback while a talk is recorded: each talk has its own
clock, from when its recording started or last resumed. Every interval
seconds of it (5) a chunk is analysed and, from min_seconds on (10), the live
window (the last 30 s, AudioService.window) is scored, saved as a
PartialVoiceResult and sent to the trainer's browser on the "control"
channel, for the live voice graph:

  {"type": "voice", "talk_id", "start_at", "end_at",   (UTC, ISO 8601: when the
                                                         window was recorded;
                                                         end_at is the end of its
                                                         newest chunk, the last
                                                         audio analysed)
   "t",                                                 (seconds from the talk's
                                                         start to the window's end,
                                                         pauses included: the
                                                         graph's x)
   "voice_score",                                       (0 to 100)
   "pace", "pitch",                                     (-10 to +10: pace_score,
                                                         pitch_variation_score)
   "speaking_rate", "f0_range"}                         (the raw values: syllables/s, Hz)

The window is made of chunks, so the tool doesn't analyse the whole 30 s
again at every mark (it needs about 0.35 s per second of audio): at each
mark, the 5 s one too, only the audio since the last one (the next chunk,
about 5 s, Recording.take_chunk) goes through the tool, its result joins the
recording's chunks (Recording.add_chunk keeps about the last 30 s of them),
and combine_chunks (core/services/VoiceAnalysis.py) makes the window from
them: speaking rate as syllables over the whole time, the other measures as
length-weighted means (the F0 range an estimate). At 10 s the window is
about 10 s, at 15 s about 15 s, from 30 s on about the last 30 s
(window_length is what it really covers).

The clock is checked after every frame AudioService writes (audio_written,
about every 20 ms), so nothing runs while no talk records: no talk, a paused
one (a pause empties the audio and the chunks, and resuming starts the clock
again) or one that ended. At most one analysis per talk at a time: a mark
that comes while the last one still runs is skipped, and its audio goes into
the next chunk, so nothing is left out. The voice analysis tool waits on a
process of its own, so it runs in a thread (asyncio.to_thread), never on the
event loop the audio and the connections run on; the database work goes
through sync_to_async. Each session keeps the tool loaded in a process of its
own (VoiceRunner), started with the session's first frame, so the tool has
loaded by the first chunk, and closed when the session finishes
(close_session): a chunk doesn't start the tool's Python and imports again.

A chunk the tool can't analyse (a silent one, or the tool fails) is logged
and kept without measures: time without syllables for the speaking rate, left
out of the other means. A window with no analysed chunk is skipped. Nothing
is retried.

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
from datetime import datetime, timedelta
from pathlib import Path

from asgiref.sync import sync_to_async
from django.db import IntegrityError, transaction

from core.models import PartialVoiceResult, Talk
from core.services.VoiceScoresService import score_result, signed_score
from core.services.VoiceAnalysis import VoiceAnalysis, VoiceAnalysisError, VoiceRunner, combine_chunks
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
        # Each live session's tool, kept loaded: made with its first window,
        # closed when the session finishes (close_session).
        self.runners: dict[uuid.UUID, VoiceRunner] = {}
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
        """Stops the results check, the analyses running and the sessions'
        runners (the live process stops)."""
        tasks = [task for task in [self.check_task, *self.running.values()] if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.running.clear()
        await asyncio.gather(*(asyncio.to_thread(runner.close) for runner in self.runners.values()))
        self.runners.clear()

    async def close_session(self, session_id: uuid.UUID):
        """The session finished (ConnectionService.close_session): its runner
        ends. In a thread: it waits up to 5 s for a window still running."""
        runner = self.runners.pop(session_id, None)
        if runner is not None:
            await asyncio.to_thread(runner.close)

    def audio_written(self, session_id: uuid.UUID, recording: Recording, now: datetime):
        """After each frame AudioService writes into a recording (`now`: when
        it arrived): the talk's clock. Each time it passes another interval
        since the recording started or last resumed (5, 10, 15 s ...), the
        audio since the last chunk is analysed as the next chunk, unless the
        last analysis of this session still runs (that mark is skipped; its
        audio goes into the next chunk). From min_seconds on, the window is
        sent too. The session's first frame starts its runner."""
        if session_id not in self.runners:
            runner = self.runners[session_id] = VoiceRunner()
            # The tool loads meanwhile, with the speaker's sex (start_runner).
            asyncio.create_task(self.start_runner(runner, recording.talk_id))
        mark = int((now - recording.resumed_at).total_seconds() // self.interval)
        if mark <= recording.marks_taken:
            return
        recording.marks_taken = mark
        if session_id in self.running:
            return
        chunk = recording.take_chunk()
        if chunk is None:
            return
        start_at, pcm = chunk
        send = mark * self.interval >= self.min_seconds
        print(f"[feedback] {mark * self.interval:g} s mark: talk {recording.talk_id}, analysing the next "
              f"{len(pcm) / (SAMPLE_RATE * BYTES_PER_SAMPLE):.2f} s from {start_at.isoformat()}"
              f"{'' if send else ' (kept, nothing sent before the minimum)'}", flush=True)
        task = asyncio.create_task(self.analyse(session_id, recording.talk_id, start_at, pcm, send=send))
        self.running[session_id] = task
        task.add_done_callback(lambda _, session_id=session_id: self.running.pop(session_id, None))

    async def start_runner(self, runner: VoiceRunner, talk_id: uuid.UUID):
        """Starts a session's runner with its first frame, so the tool has
        loaded by the first chunk: first the talk's start and speaker's sex
        (read once per talk, like analyse does), then the process, with the
        sex in VOICE_SEX. If it fails, the first chunk starts it again (run),
        so here it is only logged."""
        try:
            if talk_id not in self.started_at:
                self.started_at[talk_id], self.sex[talk_id] = await Talk.objects.values_list(
                    "started_at", "session__speaker__sex").aget(pk=talk_id)
            runner.sex = self.sex[talk_id]
            await asyncio.to_thread(runner.start)
        except Exception as error:
            logger.warning("Starting the voice analysis runner early failed (the first chunk tries again): %s",
                           error)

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

    async def analyse(self, session_id: uuid.UUID, talk_id: uuid.UUID, start_at: datetime, pcm: bytes,
                      send: bool = True):
        """One chunk, analysed in a thread and added to the recording's
        chunks; with `send`, the window made from them is scored, saved and
        sent (without: before min_seconds, the chunk is only kept). A chunk
        whose talk stopped recording meanwhile (paused, finished, or another
        talk started) is dropped: it belongs to a stretch that is over."""
        began = time.monotonic()
        runner = self.runners.get(session_id)
        if runner is None:
            # The session finished meanwhile.
            return
        try:
            if talk_id not in self.started_at:
                self.started_at[talk_id], self.sex[talk_id] = await Talk.objects.values_list(
                    "started_at", "session__speaker__sex").aget(pk=talk_id)
            sex = self.sex[talk_id]
            # The runner starts with the speaker's sex, if it hasn't started yet.
            runner.sex = sex
            chunk = await asyncio.to_thread(self.analyse_chunk, runner, talk_id, start_at, pcm, sex)
            recording = self.audio.recordings.get(session_id)
            if (recording is None or recording.talk_id != talk_id
                    or recording.state != Recording.State.RECORDING or start_at < recording.resumed_at):
                return
            recording.add_chunk(chunk, self.audio.window)
            if not send:
                return
            result = combine_chunks(list(recording.chunks))
            if result is None:
                # No chunk of the window could be analysed.
                return
            result.voice_score = score_result(result, sex=sex)["voice_score"]
            result.pace_score = signed_score("mean_speaking_rate", result.mean_speaking_rate, sex, partial=True)
            result.pitch_variation_score = signed_score("f0_range_q90_q10", result.f0_range_q90_q10, sex,
                                                        partial=True)

            def save():
                # Its own savepoint: a duplicate window fails alone, not a
                # transaction around it.
                with transaction.atomic():
                    result.save()

            await sync_to_async(save)()
        except IntegrityError:
            # The same window again.
            return
        except Exception as error:
            logger.warning("Live voice window of talk %s at %s skipped: %s", talk_id, start_at, error)
            return

        connection = self.connections.get((session_id, Connection.Kind.TRAINER_AUDIO))
        if connection is None or connection.channel.readyState != "open":
            print(f"[feedback] talk {talk_id}: window saved, not sent (no open channel)", flush=True)
            return
        # The end of the newest chunk: the last audio this window analysed.
        end_at = chunk.start_at + chunk.window_length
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
        print(f"[feedback] talk {talk_id}: window of {result.window_length.total_seconds():.1f} s sent after "
              f"{time.monotonic() - began:.1f} s, score {score}, pace {pace}, pitch {pitch} "
              f"(speaking rate {result.mean_speaking_rate}, F0 range {result.f0_range_q90_q10})", flush=True)

    def analyse_chunk(self, runner: VoiceRunner, talk_id: uuid.UUID, start_at: datetime,
                      pcm: bytes, sex: str | None) -> PartialVoiceResult:
        """The chunk's PCM as a WAV in a temporary folder (deleted after),
        through the session's tool (`runner`, started with the speaker's
        `sex`): an unsaved, unscored PartialVoiceResult. One the tool can't
        analyse (VoiceAnalysisError: silent, or the tool failed) is logged
        and comes back without measures, only its start and length. Runs in a
        thread: it waits on the tool's process."""
        with tempfile.TemporaryDirectory() as work:
            wav_path = Path(work) / f"{talk_id}.wav"
            with wave.open(str(wav_path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(BYTES_PER_SAMPLE)
                wav.setframerate(SAMPLE_RATE)
                wav.writeframes(pcm)
            # Talk(pk=...): the chunk only needs the talk's id.
            try:
                return VoiceAnalysis(runner=runner).get_short_analysis(wav_path, Talk(pk=talk_id), start_at, sex)
            except VoiceAnalysisError as error:
                logger.warning("Live voice chunk of talk %s at %s not analysed: %s", talk_id, start_at, error)
                return PartialVoiceResult(
                    talk=Talk(pk=talk_id), start_at=start_at,
                    window_length=timedelta(seconds=len(pcm) / (SAMPLE_RATE * BYTES_PER_SAMPLE)))
