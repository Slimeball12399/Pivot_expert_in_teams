"""Fill a development database with a trainer and a male and a female speaker
under them, each with 20 finished sessions over the last 8 weeks whose scores
follow a trend, to try the speaker page's progress, cards and tables.

    python manage.py seed

Reads from .env (see .env.example):
    SEED_ADMIN_EMAIL            the trainer (an admin), e.g. you
    SEED_MALE_SPEAKER_EMAIL     a male speaker ("Male Speaker"), linked to the trainer
    SEED_FEMALE_SPEAKER_EMAIL   a female speaker ("Female Speaker"), linked to the trainer
    SEED_PASSWORD               the password of all three

All three are marked verified, so they can log in straight away and no
verification codes are emailed. One speaker of each sex, so both voice
scoring bands can be tried.

Each speaker gets SESSIONS finished sessions on different days over the last
WEEKS weeks, with 2 to 4 completed talks each. Every talk has a full voice
and a full stability result, and voice windows (30 s, every 5 s) and
stability windows (5 s) for the session page's graphs. The trends (TRENDS):

    male     speech improves, stability goes up and down in cycles
    female   speech declines, stability goes up and down in cycles

A talk's measures are placed by a quality level from the trend at the
session's date, give or take a little per talk and per measure: each measure
gets a value that scores about 100 times that level. The scores are then
worked out from those measures by the scoring service, so graph, cards and
tables agree. The values are made up but the
same on every run.

Running it again changes nothing that is already there: existing accounts
keep their password, and a speaker who already has sessions gets no new ones
(empty the database first for fresh data). A speaker linked to another
trainer is linked back to this one. Only runs with DJANGO_DEBUG=True, unless
--force is given.
"""

import math
import os
import random
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Consent, User
from accounts.services.accounts import register_speaker
from core.models import (
    FullStabilityResult,
    FullVoiceResult,
    PartialStabilityResult,
    PartialVoiceResult,
    Session,
    Talk,
)
from core.services.ScoresService import RANGES, RANGES_GROUP, SPREAD, score_result, signed_score

ENV_VARS = ["SEED_ADMIN_EMAIL", "SEED_MALE_SPEAKER_EMAIL", "SEED_FEMALE_SPEAKER_EMAIL", "SEED_PASSWORD"]

# Placeholders for the fields a speaker must have; change them in the app.
SPEAKER_DETAILS = {
    "first_name": "Test",
    "last_name": "Speaker",
    "phone_number": "20 12 34 56",
    "birth_date": "2000-01-01",
    "height_cm": 180,
    "sex": "male",
}

# Finished sessions per speaker, on different days over the last WEEKS weeks.
SESSIONS = 20
WEEKS = 8
# Each speaker's trend, by sex: (speech, stability).
TRENDS = {"male": ("improving", "cycle"), "female": ("declining", "cycle")}
# How many full ups and downs a "cycle" trend has over the WEEKS weeks.
CYCLES = 2

# The live analysis windows (Design decisions, 4B): voice 30 s long, one
# every 5 s; stability one every 5 s.
WINDOW_SECONDS = 30
STEP_SECONDS = 5
STABILITY_WINDOW_SECONDS = 5

# The scored measures each kind of result has.
FULL_VOICE = [key for key in RANGES if hasattr(FullVoiceResult, key)]
PARTIAL_VOICE = [key for key in RANGES if hasattr(PartialVoiceResult, key)]
FULL_STABILITY = [key for key in RANGES if hasattr(FullStabilityResult, key)]
PARTIAL_STABILITY = [key for key in RANGES if hasattr(PartialStabilityResult, key)]


class Command(BaseCommand):
    help = ("Create a trainer and a male and a female speaker under them, each with "
            "20 finished sessions with trending scores, from SEED_* in .env.")

    def add_arguments(self, parser):
        parser.add_argument(
            "--force", action="store_true",
            help="Run even when DJANGO_DEBUG is not True (never on a real server).")

    def handle(self, *args, force, **options):
        if not settings.DEBUG and not force:
            raise CommandError(
                "seed only runs with DJANGO_DEBUG=True (or --force), "
                "so it can't fill a real database by mistake.")
        values = {name: os.environ.get(name, "").strip() for name in ENV_VARS}
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise CommandError(f"Set {', '.join(missing)} in .env (see .env.example).")

        try:
            # No verification codes: the seeded accounts are verified below.
            with transaction.atomic(), mock.patch(
                    "accounts.services.accounts.send_verification_code"):
                trainer = self.trainer(values["SEED_ADMIN_EMAIL"], values["SEED_PASSWORD"], "Test")
                for email, first_name, sex in [
                        (values["SEED_MALE_SPEAKER_EMAIL"], "Male", "male"),
                        (values["SEED_FEMALE_SPEAKER_EMAIL"], "Female", "female")]:
                    speaker = self.speaker(
                        email, values["SEED_PASSWORD"], trainer, first_name, "Speaker", sex)
                    self.sessions(speaker, *TRENDS[sex])
        except ValidationError as error:
            raise CommandError(f"Seeding failed: {error}") from error

        self.stdout.write(self.style.SUCCESS("Seeded. Log in with SEED_PASSWORD."))

    def trainer(self, email, password, first_name):
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User.objects.create_superuser(
                email, password, first_name=first_name, last_name="Trainer")
            self.stdout.write(f"Trainer {email}: created")
        elif user.role != User.Role.ADMIN:
            raise CommandError(f"{email} already exists and is not a trainer.")
        else:
            self.stdout.write(f"Trainer {email}: already there")
        self.verify(user)
        return user.admin_profile

    def speaker(self, email, password, trainer, first_name=None, last_name=None, sex=None):
        """The speaker with `email`, created if needed (with SPEAKER_DETAILS,
        and the names and sex if given), verified and linked to `trainer`.
        The sex of an existing speaker is left as it is."""
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            details = dict(SPEAKER_DETAILS)
            if first_name:
                details.update(first_name=first_name, last_name=last_name)
            if sex:
                details["sex"] = sex
            user = register_speaker(
                email=email, password=password, consents=Consent.Purpose.values,
                **details)
            self.stdout.write(f"Speaker {email}: created")
        elif user.role != User.Role.SPEAKER:
            raise CommandError(f"{email} already exists and is not a speaker.")
        else:
            self.stdout.write(f"Speaker {email}: already there")
        self.verify(user)
        profile = user.speaker_profile
        if profile.admin_id != trainer.pk:
            profile.admin = trainer
            profile.save(update_fields=["admin"])
            self.stdout.write(f"Speaker {email}: linked to {trainer.user.email}")
        return profile

    def sessions(self, speaker, speech_trend, stability_trend):
        """SESSIONS finished sessions of the speaker with their trainer, on
        different days over the last WEEKS weeks, oldest first, each with 2 to
        4 completed talks whose quality follows the trends at its date.
        created_at is set a day before each session, so the newest-first lists
        read in date order. Skipped when the speaker already has sessions."""
        email = speaker.user.email
        if speaker.sessions.exists():
            self.stdout.write(f"Sessions of {email}: already there")
            return
        rng = random.Random(email)  # the same values on every run, different per speaker
        now = timezone.now()
        days = WEEKS * 7
        for days_ago in sorted(rng.sample(range(1, days + 1), SESSIONS), reverse=True):
            started_at = (now - timedelta(days=days_ago)).replace(
                hour=rng.randint(8, 16), minute=rng.choice([0, 15, 30, 45]), second=0, microsecond=0)
            # How far through the WEEKS weeks the session is, 0 to 1.
            place = 1 - days_ago / days
            session = Session.objects.create(
                trainer=speaker.admin, speaker=speaker, status=Session.Status.FINISHED,
                display=rng.choice([Session.Display.WEB, Session.Display.BOTH]),
                started_at=started_at)
            start = started_at + timedelta(minutes=2)
            for _ in range(rng.randint(2, 4)):
                ended = self.talk(rng, session, start, rng.randint(120, 360), speaker.sex,
                                  quality(speech_trend, place), quality(stability_trend, place))
                start = ended + timedelta(minutes=3)
            session.ended_at = ended + timedelta(minutes=2)
            session.save(update_fields=["ended_at"])
            Session.objects.filter(pk=session.pk).update(created_at=started_at - timedelta(days=1))
        self.stdout.write(
            f"Sessions of {email}: {SESSIONS} created (speech {speech_trend}, stability {stability_trend})")

    def talk(self, rng, session, started_at, seconds, sex, speech_quality, stability_quality):
        """A completed talk with `seconds` recorded seconds, starting at
        `started_at`, with its voice and stability windows and full results;
        returns when it ended. The talk's quality is the trend's, give or take
        a little, and each measure varies a little around it."""
        talk = Talk.objects.create(
            session=session, status=Talk.Status.COMPLETED, started_at=started_at,
            duration=timedelta(seconds=seconds))
        speech_quality += rng.gauss(0, 0.06)
        stability_quality += rng.gauss(0, 0.06)

        windows = []
        for second in range(0, seconds - WINDOW_SECONDS + 1, STEP_SECONDS):
            window = PartialVoiceResult(
                talk=talk, start_at=started_at + timedelta(seconds=second),
                window_length=timedelta(seconds=WINDOW_SECONDS),
                voiced_seconds=round(rng.uniform(18, 27), 1),
                **{key: round(measure_value(key, speech_quality + rng.gauss(0, 0.1), sex), 2)
                   for key in PARTIAL_VOICE})
            score = score_result(window, sex)["score"]
            window.voice_score = round(score, 1) if score is not None else None
            window.pace_score = signed_score("mean_speaking_rate", window.mean_speaking_rate, sex, partial=True)
            window.pitch_variation_score = signed_score(
                "f0_range_q90_q10", window.f0_range_q90_q10, sex, partial=True)
            windows.append(window)
        PartialVoiceResult.objects.bulk_create(windows)

        windows = []
        for second in range(STABILITY_WINDOW_SECONDS, seconds + 1, STABILITY_WINDOW_SECONDS):
            window = PartialStabilityResult(
                talk=talk, start_at=started_at + timedelta(seconds=second - STABILITY_WINDOW_SECONDS),
                window_length=timedelta(seconds=STABILITY_WINDOW_SECONDS),
                **{key: round(measure_value(key, stability_quality + rng.gauss(0, 0.1), sex), 2)
                   for key in PARTIAL_STABILITY})
            window.max_deviation = round(window.sway_deviation * rng.uniform(2, 3), 1)
            score = score_result(window, sex)["score"]
            window.stability_score = round(score, 1) if score is not None else None
            windows.append(window)
        PartialStabilityResult.objects.bulk_create(windows)

        voice = FullVoiceResult(
            talk=talk, **{key: round(measure_value(key, speech_quality + rng.gauss(0, 0.05), sex), 2)
                          for key in FULL_VOICE})
        score = score_result(voice, sex)["score"]
        voice.voice_score = round(score, 1) if score is not None else None
        voice.save()

        stability = FullStabilityResult(
            talk=talk, **{key: round(measure_value(key, stability_quality + rng.gauss(0, 0.05), sex), 2)
                          for key in FULL_STABILITY})
        # The breakdown that isn't scored, made to fit the scored measures.
        stability.max_deviation = round(stability.sway_deviation * rng.uniform(2, 3), 1)
        stability.tilt_q25 = round(-stability.tilt_sd * 0.67, 2)
        stability.tilt_q75 = round(stability.tilt_sd * 0.67, 2)
        stability.wobble_count = max(0, round((1 - stability_quality) * 8 + rng.gauss(0, 1)))
        score = score_result(stability, sex)["score"]
        stability.stability_score = round(score, 1) if score is not None else None
        stability.save()
        return started_at + timedelta(seconds=seconds)

    def verify(self, user):
        if user.email_verified_at is None:
            user.email_verified_at = timezone.now()
            user.save(update_fields=["email_verified_at"])


def quality(trend, place):
    """The quality, 0 to 1, of a trend `place` of the way (0 to 1) through the
    weeks: "improving" from low to high, "declining" from high to low,
    "cycle" up and down CYCLES times around the middle."""
    if trend == "improving":
        return 0.3 + 0.65 * place
    if trend == "declining":
        return 0.95 - 0.65 * place
    return 0.65 + 0.25 * math.sin(2 * math.pi * CYCLES * place)


def measure_value(key, level, sex):
    """A value of the measure that scores about 100 * `level` (kept to 0.05
    to 1), from its bands (the speaker's sex where they differ): the scoring
    curve run backwards from the edge of the good band, on the side it goes
    bad on (the low side where the bands have one, else the high side). A
    level of 1 sits a little inside the good band. A measure that is never
    below 0 (a positive good band) stops at 0."""
    level = min(1.0, max(0.05, level))
    bands = RANGES[key]
    band = bands.get("both") or bands[RANGES_GROUP[sex]]
    good, medium = band["good"], band["medium"]
    if good["low"] is not None and medium["low"] is not None:
        edge, width, outwards = good["low"], good["low"] - medium["low"], -1
    else:
        edge, width, outwards = good["high"], medium["high"] - good["high"], 1
    if level >= 1:
        return edge - outwards * width * 0.2
    value = edge + outwards * width / SPREAD * math.sqrt(-2 * math.log(level))
    return max(value, 0.0) if edge > 0 else value
