"""Background tasks (Django's Tasks framework, django.tasks), run by the
worker: python manage.py ox_worker (django-ox, the queue lives in the
database). Enqueue one with task.enqueue(...); its arguments must be JSON
(ids as strings). A task that raises is tried again by the backend, up to
settings.TASK_MAX_ATTEMPTS attempts in all with a growing wait, and a task
whose worker died goes back to the queue (settings.TASKS).

Queues (settings.TASKS):
- analysis: the jobs of a finished talk: its voice (analyse_talk: its
  recording stored, then analysed; enqueued by finish_talk after the commit)
  and its stability (analyse_talk_stability: its board samples measured).
"""
import traceback

from django.conf import settings
from django.db.models import F
from django.tasks import task

from core.models import Talk
from core.services.AnalysisService import analyse_talk as run_analysis
from core.services.AnalysisService import StabilitySamplesLate
from core.services.AnalysisService import analyse_talk_stability as run_stability_analysis
from core.services.AnalysisService import store_talk_audio
from core.services.StabilityAnalysis import StabilityAnalysisError
from core.services.ScoresService import score_result


@task(queue_name="analysis", takes_context=True)
def analyse_talk(context, talk_id: str, use_pcm: bool = True) -> None:
    """The job of a finished talk: its recording stored from the files End talk
    left on disk (AnalysisService.store_talk_audio; `use_pcm`: the live
    process confirmed it closed the PCM), then the whole talk analysed,
    scored, saved, the talk COMPLETED (AnalysisService.analyse_talk); then
    printed. A retry starts again from the first step that isn't done. The
    speaker's sex (SpeakerProfile.sex) goes to the tool and picks the scoring
    bands. Each run counts in Talk.analysis_attempts.

    A failure (the file storage down, no recording to store, the tool's
    error or timeout, audio that doesn't decode, anything else) is printed with its traceback and raised. With attempts
    left (context.attempt under settings.TASK_MAX_ATTEMPTS) the backend tries
    again later and the talk stays PROCESSING; on the last attempt the talk
    is set FAILED first, only while it is still PROCESSING (a talk discarded
    meanwhile stays discarded).

    Printed, in the worker's terminal, until the logging branch is merged;
    then these become log lines."""
    Talk.objects.filter(pk=talk_id, status=Talk.Status.PROCESSING).update(
        analysis_attempts=F("analysis_attempts") + 1)
    try:
        store_talk_audio(talk_id, use_pcm)
        sex = Talk.objects.values_list("session__speaker__sex", flat=True).get(pk=talk_id)
        result = run_analysis(talk_id, sex=sex)
    except Exception as error:
        print(f"Analysis of talk {talk_id} failed (attempt {context.attempt} of "
              f"{settings.TASK_MAX_ATTEMPTS}): {error}", flush=True)
        traceback.print_exc()
        if context.attempt < settings.TASK_MAX_ATTEMPTS:
            print(f"Analysis of talk {talk_id} is tried again later", flush=True)
        else:
            Talk.objects.filter(pk=talk_id, status=Talk.Status.PROCESSING).update(status=Talk.Status.FAILED)
        raise
    if result is None:
        print(f"Talk {talk_id} isn't processing any more (discarded?): nothing saved", flush=True)
        return
    measures = {field.name: getattr(result, field.name) for field in result._meta.concrete_fields
                if field.name not in ("id", "talk", "created_at", "voice_score")}
    scores = score_result(result, sex=sex)
    voice_score = "-" if scores["score"] is None else round(scores["score"])
    lines = "\n".join(f"  {name}: {value}" + (
        f" (score {round(scores['measures'][name])})" if scores["measures"].get(name) is not None else "")
        for name, value in measures.items())
    print(f"Analysis of talk {talk_id}, voice score {voice_score}:\n{lines}", flush=True)


@task(queue_name="analysis", takes_context=True)
def analyse_talk_stability(context, talk_id: str) -> None:
    """The stability of a finished talk (AnalysisService.analyse_talk_stability):
    its board's samples read from the time-series database, measured, scored
    and saved as its FullStabilityResult; then printed. Next to the voice job,
    not part of it: a voice failure doesn't touch it, and it never changes the
    talk's status.

    Samples that don't reach the talk's end yet (the board dropped and hasn't
    sent them again) are printed and raised while attempts are left
    (context.attempt under settings.TASK_MAX_ATTEMPTS), so the backend tries
    again later; the last attempt measures what is there. Too few samples to
    measure, or none on the last attempt: printed, not retried, it wouldn't
    change. Anything else: printed with its traceback and raised, as
    the voice job does."""
    last_attempt = context.attempt >= settings.TASK_MAX_ATTEMPTS
    try:
        result = run_stability_analysis(talk_id, wait_for_all=not last_attempt)
    except StabilitySamplesLate as error:
        print(f"Stability of talk {talk_id} (attempt {context.attempt} of {settings.TASK_MAX_ATTEMPTS}): "
              f"{error} Tried again later.", flush=True)
        raise
    except StabilityAnalysisError as error:
        print(f"Stability of talk {talk_id} not measured: {error}", flush=True)
        return
    except Exception as error:
        print(f"Stability of talk {talk_id} failed (attempt {context.attempt} of "
              f"{settings.TASK_MAX_ATTEMPTS}): {error}", flush=True)
        traceback.print_exc()
        raise
    if result is None:
        print(f"Talk {talk_id} has no stability data (no samples, or discarded): nothing saved",
              flush=True)
        return
    scores = score_result(result)
    measures = {field.name: getattr(result, field.name) for field in result._meta.concrete_fields
                if field.name not in ("id", "talk", "created_at", "stability_score")}
    stability_score = "-" if scores["score"] is None else round(scores["score"])
    lines = "\n".join(f"  {name}: {value}" + (
        f" (score {round(scores['measures'][name])})" if scores["measures"].get(name) is not None else "")
        for name, value in measures.items())
    print(f"Stability of talk {talk_id}, stability score {stability_score}:\n{lines}", flush=True)
