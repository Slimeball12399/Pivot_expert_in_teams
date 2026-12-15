"""The live stability windows while a talk records, the stability twin of
the live voice windows: every 5 s of a
recorded stretch (from the talk's start or a resume) the board's samples of
those 5 s are measured (StabilityAnalysis.get_short_analysis), scored
(ScoresService, the live bands), saved as a PartialStabilityResult and sent
to the trainer's browser on the "control" channel, for the talk view's
"Stability now" card:

  {"type": "stability", "talk_id",
   "end_at",                                (UTC, ISO 8601: the window's end, for
                                             "updated x s ago")
   "stability_score", "level",              (0 to 100, and its own level: good,
                                             medium or bad, ScoresService.score_level)
   "measures": {                            (the card's tiles, each judged on its
     "time_at_centre": {"value", "level"},   own bands, measure_level: they can all
     "sway_speed": {"value", "level"},       be bad while the score is good. Time at
     "sway_deviation": {"value", "level"}},  centre and sway deviation: the mean of
                                             the talk's windows so far, on the talk's
                                             bands; sway speed: this window, on the
                                             live bands)
   "session_average", "session_best"}       (the window scores of the session's
                                             talks so far, discarded ones left out)

Each window stands alone: back to back (0-5, 5-10, ...), not overlapping,
nothing carried from one to the next; its samples are let go once it is
measured. They come from the board gateway (BoardService.on_samples: the
samples it just stored, per recorded stretch) in BATCHes every 2 s, so a
window is done once a sample past its end arrives, a few seconds after its
end. The last, unfinished window of a stretch (a pause, the talk's end) is
dropped, as the voice does.

The measuring is plain Python, about 2 ms a window, so it runs right here on
the event loop; saving and sending go through the shared feedback, in a task of
their own, so the gateway isn't held up. A window with too few samples (a
board drop inside it) is skipped. Nothing is retried; the worker's job
measures the whole talk afterwards.
"""
import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from django.db.models import Avg, Max, Q

from core.models import PartialStabilityResult, Talk
from core.services.ScoresService import measure_level, score_level, score_result
from core.services.StabilityAnalysis import StabilityAnalysis, StabilityAnalysisError
from live.Services.FeedbackService import FeedbackService

logger = logging.getLogger(__name__)

# The board's clock counts microseconds since the Unix epoch (UTC).
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class StabilityLiveService:
    """The live stability windows of every talk being recorded."""

    def __init__(self, feedback: FeedbackService, window_seconds: float = 5):
        # Saving and sending.
        self.feedback = feedback
        self.window = timedelta(seconds=window_seconds)
        # Each recording talk's current window: {"stretch": when its stretch
        # began, "start": the window's start, "samples": its samples so far,
        # "last": the newest sample's time taken}.
        self.windows: dict[uuid.UUID, dict] = {}
        # The windows being saved and sent, kept so they aren't garbage collected.
        self.tasks: set[asyncio.Task] = set()

    async def close(self):
        """Stops the windows still being saved (the live process stops)."""
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()

    def forget(self, talk_id: uuid.UUID):
        """The talk ended (stop_recording): its unfinished window goes."""
        self.windows.pop(talk_id, None)

    def add_samples(self, session_id: uuid.UUID, talk_id: uuid.UUID, stretch_start: datetime, samples):
        """The samples of a talk's recorded stretch that the gateway just stored
        (oldest first, BoardService.on_samples), `stretch_start` when the
        stretch began (the talk's start or a resume). Each window that a sample
        passes the end of is done (finish_window) and the next starts empty. A
        new stretch drops what was left of the last one."""
        state = self.windows.get(talk_id)
        if state is None or state["stretch"] != stretch_start:
            state = self.windows[talk_id] = {"stretch": stretch_start, "start": stretch_start, "samples": [],
                                             "last": None}
        for sample in samples:
            time = EPOCH + timedelta(microseconds=sample.t_us)
            if time < state["start"] or (state["last"] is not None and time <= state["last"]):
                continue  # taken already (a BATCH sent again after a reconnect)
            state["last"] = time
            while time >= state["start"] + self.window:
                self.finish_window(session_id, talk_id, state["start"], state["samples"])
                state["start"] += self.window
                state["samples"] = []
            state["samples"].append(sample)

    def finish_window(self, session_id: uuid.UUID, talk_id: uuid.UUID, start_at: datetime, samples):
        """One window done: measured and scored here (a few ms), then saved and
        sent in a task. Too few samples (a board drop inside it): logged and
        skipped."""
        try:
            result = StabilityAnalysis().get_short_analysis(samples, Talk(pk=talk_id), start_at, self.window)
        except StabilityAnalysisError as error:
            logger.info("Live stability window of talk %s at %s skipped: %s", talk_id, start_at, error)
            return
        result.stability_score = score_result(result)["score"]
        task = asyncio.create_task(self.save_and_send(session_id, talk_id, result))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def save_and_send(self, session_id: uuid.UUID, talk_id: uuid.UUID, result: PartialStabilityResult):
        """Saves the window (the same window twice is skipped), works out from
        the database, this window included, the session's average and best
        window score so far (discarded talks left out) and the talk's mean time
        at centre and sway deviation over its windows (each 5 s, so the mean of
        the windows is the talk's own; windows not measured left out), and
        sends it."""
        try:
            if not await self.feedback.save_window(result):
                return
            so_far = await (PartialStabilityResult.objects
                            .filter(talk__session_id=session_id)
                            .exclude(talk__status=Talk.Status.DISCARDED)
                            .aaggregate(average=Avg("stability_score"), best=Max("stability_score"),
                                        time_at_centre=Avg("time_at_centre", filter=Q(talk_id=talk_id)),
                                        sway_deviation=Avg("sway_deviation", filter=Q(talk_id=talk_id))))
        except Exception as error:
            logger.warning("Live stability window of talk %s at %s not saved: %s", talk_id, result.start_at, error)
            return
        self.feedback.send(session_id, {
            "type": "stability",
            "talk_id": str(talk_id),
            "end_at": (result.start_at + result.window_length).isoformat(),
            "stability_score": result.stability_score,
            "level": score_level(result.stability_score),
            "measures": {
                "time_at_centre": {"value": so_far["time_at_centre"],
                                   "level": measure_level("time_at_centre", so_far["time_at_centre"])},
                "sway_speed": {"value": result.sway_speed,
                               "level": measure_level("sway_speed", result.sway_speed, partial=True)},
                "sway_deviation": {"value": so_far["sway_deviation"],
                                   "level": measure_level("sway_deviation", so_far["sway_deviation"])},
            },
            "session_average": so_far["average"],
            "session_best": so_far["best"],
        })
