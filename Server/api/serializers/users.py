"""Users and their profiles: registering, the user's own profile (GET and
PATCH /api/me/) and how a trainer is shown."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts.models import Consent, SpeakerProfile
from accounts.services.accounts import register_speaker, update_profile


# Base serializers: each field is defined once here, and the input and output
# serializers below extend them. Change a field here and every serializer that
# uses it follows.


class UserEditableSerializer(serializers.Serializer):
    """Fields of the User that users can change themselves (PATCH /api/me/)."""

    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    phone_number = serializers.CharField()


class UserBaseSerializer(UserEditableSerializer):
    """Fields of the User that are both sent in and returned."""

    email = serializers.EmailField()


class SpeakerProfileBaseSerializer(serializers.Serializer):
    """Fields of the SpeakerProfile."""

    birth_date = serializers.DateField()
    height_cm = serializers.IntegerField()
    improvement_goals = serializers.CharField(required=False, allow_blank=True, default="")


class SpeakerFixedSerializer(serializers.Serializer):
    """Fields of the SpeakerProfile set when registering and never changed,
    so they are not in the PATCH /api/me/ input."""

    sex = serializers.ChoiceField(choices=SpeakerProfile.Sex.choices)


# Input


class SpeakerRegistrationSerializer(UserBaseSerializer, SpeakerProfileBaseSerializer, SpeakerFixedSerializer):
    """Input for POST /api/auth/register/.

    Only parses types and checks fields are present. The real rules (age,
    height, Danish phone, password strength, unique email, consents) live in
    accounts and run inside register_speaker().
    """

    password = serializers.CharField(write_only=True, trim_whitespace=False)
    consents = serializers.MultipleChoiceField(choices=Consent.Purpose.choices)

    def create(self, validated_data):
        try:
            return register_speaker(**validated_data)
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.message_dict)

    def to_representation(self, user):
        """What the endpoint returns after registering."""
        return RegisteredUserSerializer(user).data


class MeUpdateBaseSerializer(UserBaseSerializer):
    """Shared part of the PATCH /api/me/ input: the user's own details.

    Send only the fields to change. A new email also needs current_password;
    it becomes pending_email and is switched only after the code sent to it
    is entered (PUT /api/auth/verify-email/). Role can't be changed here;
    fields a serializer doesn't declare are ignored. The rules (Danish
    phone, age, height, password, email taken) run inside update_profile().
    """

    current_password = serializers.CharField(
        write_only=True, required=False, trim_whitespace=False)

    def update(self, user, validated_data):
        try:
            return update_profile(user, **validated_data)
        except DjangoValidationError as e:
            # Put profile field errors under "profile", like the request.
            errors = dict(e.message_dict)
            profile_errors = {
                name: errors.pop(name)
                for name in list(errors)
                if name in SpeakerProfileBaseSerializer._declared_fields
            }
            if profile_errors:
                errors["profile"] = profile_errors
            raise serializers.ValidationError(errors)


class AdminMeUpdateSerializer(MeUpdateBaseSerializer):
    """Input for PATCH /api/me/ for an admin: own details only.

    AdminProfile has nothing to edit, so there is no "profile" field;
    one sent anyway is ignored.
    """


class SpeakerMeUpdateSerializer(MeUpdateBaseSerializer):
    """Input for PATCH /api/me/ for a speaker: own details plus profile."""

    profile = SpeakerProfileBaseSerializer(required=False)


ME_UPDATE_SERIALIZERS = {"speaker": SpeakerMeUpdateSerializer, "admin": AdminMeUpdateSerializer}


# Output


class RegisteredUserSerializer(UserBaseSerializer):
    """Response of POST /api/auth/register/."""

    id = serializers.UUIDField()
    role = serializers.CharField()


class ProfileSerializer(serializers.Serializer):
    """A person as others see them: their user id and name, read from their
    AdminProfile or SpeakerProfile. E.g. a session's trainer and speaker."""

    id = serializers.UUIDField(source="user_id")
    first_name = serializers.CharField(source="user.first_name")
    last_name = serializers.CharField(source="user.last_name")


class InviteTrainerSerializer(ProfileSerializer):
    """A trainer (an AdminProfile): their user id and name. Who an invitation is
    from, the trainer an accepted one replaced, or a speaker's current
    trainer in /api/me/. Its own class so the API docs keep this name."""


class SpeakerProfileSerializer(SpeakerProfileBaseSerializer, SpeakerFixedSerializer):
    """The "profile" part of GET /api/me/ for a speaker, with their current
    trainer (null when they have none)."""

    trainer = InviteTrainerSerializer(source="admin", allow_null=True)


class AdminProfileSerializer(serializers.Serializer):
    """The "profile" part of GET /api/me/ for an admin: nothing yet."""


class MeBaseSerializer(RegisteredUserSerializer):
    """Shared part of GET /api/me/: the user, plus a new email waiting for
    its code ("" when there is none)."""

    pending_email = serializers.CharField()


class SpeakerMeSerializer(MeBaseSerializer):
    """GET /api/me/ for a speaker: the user plus their speaker profile."""

    profile = SpeakerProfileSerializer(source="speaker_profile", allow_null=True)


class AdminMeSerializer(MeBaseSerializer):
    """GET /api/me/ for an admin: the user plus their admin profile."""

    profile = AdminProfileSerializer(source="admin_profile", allow_null=True)


ME_SERIALIZERS = {"speaker": SpeakerMeSerializer, "admin": AdminMeSerializer}


def me_data(user):
    """The GET /api/me/ body for `user`, shaped by their role."""
    return ME_SERIALIZERS[user.role](user).data
