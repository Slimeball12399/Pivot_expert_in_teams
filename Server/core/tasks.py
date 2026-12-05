"""Background tasks (Django's Tasks framework, django.tasks), run by the
worker: python manage.py db_worker (django-tasks-db, the queue lives in the
database). Enqueue one with task.enqueue(...); its arguments must be JSON
(ids as strings).

Queues (settings.TASKS):
- analysis: the analysis of a finished talk (analyse_talk), enqueued by
  finish_talk after the commit.
"""
import traceback

from django.db.models import F
from django.tasks import task

from core.models import Talk
from core.services.AnalysisService import analyse_talk as run_analysis
from core.services.ScoresService import score_result

# The bands every speaker is scored with (core/voice_ranges.json: "men" or
# "women"), until the speaker's sex is stored and used instead.
SPEAKER_SEX = "men"


@task(queue_name="analysis")
def analyse_talk(talk_id: str) -> None:
    """The analysis of a finished talk (AnalysisService.analyse_talk): the whole
    talk analysed, scored, saved, the talk COMPLETED; then printed. Every
    speaker is scored as a man (SPEAKER_SEX) until the speaker's sex is
    stored. Each run counts in Talk.analysis_attempts.

    A failure (the tool's error or timeout, audio that doesn't decode,
    anything else) sets the talk FAILED, only while it is still PROCESSING
    (a talk discarded meanwhile stays discarded); the error and its
    traceback are printed and it is raised, so the task's result says FAILED
    too. No retries yet.

    Printed, in the worker's terminal, until the logging branch is merged;
    then these become log lines."""
    Talk.objects.filter(pk=talk_id, status=Talk.Status.PROCESSING).update(
        analysis_attempts=F("analysis_attempts") + 1)
    try:
        result = run_analysis(talk_id, sex=SPEAKER_SEX)
    except Exception as error:
        print(f"Analysis of talk {talk_id} failed: {error}", flush=True)
        traceback.print_exc()
        Talk.objects.filter(pk=talk_id, status=Talk.Status.PROCESSING).update(status=Talk.Status.FAILED)
        raise
    if result is None:
        print(f"Talk {talk_id} isn't processing any more (discarded?): nothing saved", flush=True)
        return
    measures = {field.name: getattr(result, field.name) for field in result._meta.concrete_fields
                if field.name not in ("id", "talk", "created_at", "voice_score")}
    scores = score_result(result, sex=SPEAKER_SEX)
    voice_score = "-" if scores["voice_score"] is None else round(scores["voice_score"])
    lines = "\n".join(f"  {name}: {value}" + (
        f" (score {round(scores['measures'][name])})" if scores["measures"].get(name) is not None else "")
        for name, value in measures.items())
    print(f"Analysis of talk {talk_id}, voice score {voice_score}:\n{lines}", flush=True)
