"""One of a trainer's speakers: what the speaker's page (web) and the app
show about them. The trainer's whole list is get_users() in invites."""

from django.core.exceptions import ValidationError

from ..models import SpeakerProfile
from .invites import get_users

# Error code (ValidationError.code) the web views and the API react to.
SPEAKER_NOT_YOURS = "speaker_not_yours"


def get_speaker(trainer, user_id):
    """One of the trainer's speakers: their row of get_users() (first_name,
    last_name, email, phone, birth_date and the age worked out from it,
    since: when they joined the trainer) with `profile`, their
    SpeakerProfile (height_cm, sex, improvement_goals).
    `trainer` is an AdminProfile, `user_id` the speaker's user id. Anyone who
    isn't one of the trainer's speakers (or no longer active) raises
    SPEAKER_NOT_YOURS."""
    speaker = get_users(trainer, "speakers").filter(id=user_id).first()
    if speaker is None:
        raise ValidationError("This speaker is not one of yours.", code=SPEAKER_NOT_YOURS)
    speaker.profile = SpeakerProfile.objects.get(user_id=speaker.id)
    return speaker
