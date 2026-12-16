"""Sessions and their talks, with the voice results.

The serializers only check the shape of the input. The rules (one of your own
speakers, a schedule not in the past, changes only before the session starts)
run in core.services.SessionsService, which the views call.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.models import Session, Talk
from core.services.GraphsService import get_talk_graphs

from .boards import BoardSummarySerializer
from .users import ProfileSerializer

# Base serializer: the fields a trainer sets on a session, defined once here.


class SessionBaseSerializer(serializers.Serializer):
    """What the trainer chooses: where the live feedback is shown, and when the
    session is planned (null: started on the spot, without a schedule)."""

    display = serializers.ChoiceField(choices=Session.Display.choices, required=False)
    scheduled_at = serializers.DateTimeField(required=False, allow_null=True)


# Input


class SessionCreateSerializer(SessionBaseSerializer):
    """Input for POST /api/sessions/: who the session is with, plus the base
    fields. display defaults to WEB. The speaker can't be changed later."""

    # The speaker's user id.
    speaker_id = serializers.UUIDField()


class SessionListQuerySerializer(serializers.Serializer):
    """Query parameters of GET /api/sessions/, all optional. status can be
    given more than once (?status=LIVE&status=FINISHED)."""

    status = serializers.ListField(
        child=serializers.ChoiceField(choices=Session.Status.choices), required=False)
    speaker_id = serializers.UUIDField(required=False)
    limit = serializers.IntegerField(required=False, default=20)
    offset = serializers.IntegerField(required=False, default=0)


class SessionUpdateSerializer(SessionBaseSerializer):
    """Input for PATCH /api/sessions/<id>/, only while the session hasn't
    started. Send only the fields to change; scheduled_at null removes the
    schedule. speaker_id isn't declared, so one sent anyway is ignored."""


# Joining a session from the phone: the live process makes the offer, the
# phone answers it. Base serializer: the SDP both have, defined once here.


class SessionJoinBaseSerializer(serializers.Serializer):
    """The session description of one side of the WebRTC handshake. Kept
    exactly as sent: an SDP ends with a line break."""

    sdp = serializers.CharField(trim_whitespace=False)


class SessionJoinAnswerSerializer(SessionJoinBaseSerializer):
    """Input for POST /api/sessions/<id>/join/answer/: the phone's answer."""


class SessionJoinOfferSerializer(SessionJoinBaseSerializer):
    """Output of POST /api/sessions/<id>/join/: the offer, and the ICE servers
    and policy the phone's RTCPeerConnection is made with."""

    # [{"urls", "username", "credential"}], as RTCPeerConnection takes them;
    # the TURN login is made for this user and short-lived.
    ice_servers = serializers.ListField(child=serializers.DictField())
    ice_transport_policy = serializers.ChoiceField(choices=["all", "relay"])


# Output


class TalkSummarySerializer(serializers.Serializer):
    """A talk in short form, as in a session's talk list: the talk and its
    overall scores. The full talk, with its graphs, comes from get_talk."""

    id = serializers.UUIDField()
    # Its place in the session, 1 to n, as on the web and on the live
    # channel: discarded talks count, so a talk keeps its number when an
    # earlier one is discarded.
    number = serializers.SerializerMethodField()
    status = serializers.CharField()
    started_at = serializers.DateTimeField()
    # Recorded time without the pauses; null while the talk is going on.
    duration = serializers.DurationField(allow_null=True)
    # The overall voice score, 0 to 100; null until the talk is processed.
    voice_score = serializers.FloatField(source="full_voice_result.voice_score", allow_null=True)
    # The overall stability score, 0 to 100; null until the talk is processed.
    stability_score = serializers.FloatField(source="full_stability_result.stability_score", allow_null=True)
    # What the session's board was set to when the talk started, fixed for the
    # talk: "passive" or "active", and the difficulty, 1 to 5 (both modes).
    board_mode = serializers.CharField()
    difficulty = serializers.IntegerField()

    @extend_schema_field(serializers.IntegerField())
    def get_number(self, talk):
        return Talk.objects.filter(session_id=talk.session_id, started_at__lte=talk.started_at).count()


class TalkDetailSerializer(TalkSummarySerializer):
    """A talk in full (get_talk), as the talk screen shows it: the short form
    plus `graphs`, the same data the web page draws (GraphsService.get_talk_graphs):

    - voice_config and stability_config: the score (0 to 100) over time, as
      points [seconds from the talk's start, score] with a gap [seconds, null]
      at each pause, and the usual range;
    - speech_score and stability_score: the overall scores, rounded;
    - voice_tiles and stability_tiles: the four measures next to each score,
      each with its value, its score and its level (good, medium or bad).

    The stability parts stay empty or null until the talk has board data (the
    stability result can come a little after the talk is COMPLETED, or never
    without enough board samples). The live voice and stability windows go
    over the live channel, not here."""

    graphs = serializers.SerializerMethodField()

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_graphs(self, talk):
        return get_talk_graphs(talk)


class SessionSerializer(SessionBaseSerializer):
    """A session in GET /api/sessions/ (the list), without its talks."""

    id = serializers.UUIDField()
    status = serializers.CharField()
    speaker = ProfileSerializer()
    # Null when the trainer's account was deleted.
    trainer = ProfileSerializer(allow_null=True)
    # The board the session runs on: null until the session has started on one
    # (and for sessions that never did, or whose board was deleted).
    board = BoardSummarySerializer(allow_null=True)
    started_at = serializers.DateTimeField(allow_null=True)
    ended_at = serializers.DateTimeField(allow_null=True)
    # The average overall voice and stability scores (0 to 100) of the
    # session's talks, discarded ones left out; null when none has one yet.
    voice_score = serializers.FloatField(source="speech", allow_null=True)
    stability_score = serializers.FloatField(source="stability", allow_null=True)


class SessionDetailSerializer(SessionSerializer):
    """GET /api/sessions/<id>/: the session with its talks in short form,
    oldest first, discarded ones left out (as get_session loads them)."""

    talks = TalkSummarySerializer(many=True)
