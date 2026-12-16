"""Boards (Pivot balance boards), set up from the mobile app.

The serializers only check the shape of the input. The rules (admins only,
not while the board is in a live session) run in
core.services.BoardsService, which the views call.
"""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.models import Board, Session

# Base serializer: the fields an admin sets on a board, defined once here.


class BoardIdentitySerializer(serializers.Serializer):
    """The two fields that say which board it is and where: defined once here,
    for the admin's board and for the short form in a session."""

    # What people call it, e.g. "PV-0142"; no other board may have it
    # (checked by BoardsService: a "name" field error).
    name = serializers.CharField(max_length=50)
    # Where the board is, e.g. "Studio A".
    studio = serializers.CharField(max_length=100)


class BoardBaseSerializer(BoardIdentitySerializer):
    """What the admin chooses: the board's name, where it is, and the Wi-Fi
    network the mobile app set it up for (blank: not set up yet)."""

    # The network name (SSID). A network name is at most 32 bytes, which can
    # be fewer than 32 characters (e.g. with "æøå"), so the bytes are checked too.
    wifi = serializers.CharField(max_length=32, allow_blank=True, required=False)

    def validate_wifi(self, value):
        if len(value.encode()) > 32:
            raise serializers.ValidationError("A Wi-Fi network name is at most 32 bytes.")
        return value


# Input


class BoardCreateSerializer(BoardBaseSerializer):
    """Input for POST /api/boards/: name, studio, and wifi if already known. The
    number and the token are made by the server, never sent in."""


class BoardUpdateSerializer(BoardBaseSerializer):
    """Input for PATCH /api/boards/<id>/: send only what changes. wifi ""
    clears the network. The number, the token and what the board reports
    can't be changed, so those fields sent anyway are ignored."""


# Output


class BoardSummarySerializer(BoardIdentitySerializer):
    """A board in short form, as a session shows it to its trainer and its
    speaker: the number, the name and the studio. Nothing about the Wi-Fi,
    the firmware or the board's state: those are the admin's (BoardSerializer)."""

    id = serializers.IntegerField()


class BoardLiveSessionSerializer(serializers.Serializer):
    """The live session a board is in: its trainer's name (their email if
    they have none; blank if the trainer was deleted) and when it started (UTC)."""

    trainer = serializers.CharField()
    started_at = serializers.DateTimeField(allow_null=True)


class BoardSerializer(BoardBaseSerializer):
    """A board, as in the list and on its own. Never the token."""

    # The board's number, also its device_id on the wire.
    id = serializers.IntegerField()
    # online, in_session or offline (Board.Status), set by the board gateway.
    status = serializers.ChoiceField(choices=Board.Status.choices)
    # What the board reported last; null until it has connected / been calibrated.
    firmware_version = serializers.IntegerField(allow_null=True)
    last_online_at = serializers.DateTimeField(allow_null=True)
    calibrated_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()
    live_session = serializers.SerializerMethodField()

    @extend_schema_field(BoardLiveSessionSerializer(allow_null=True))
    def get_live_session(self, board):
        """The board's live session, or None. From the list's prefetch
        (live_sessions) when there is one, else one query."""
        sessions = getattr(board, "live_sessions", None)
        if sessions is None:
            sessions = list(board.sessions.filter(status=Session.Status.LIVE).select_related("trainer__user")[:1])
        if not sessions:
            return None
        trainer = sessions[0].trainer.user if sessions[0].trainer else None
        return BoardLiveSessionSerializer({"trainer": (trainer.get_full_name() or trainer.email) if trainer else "",
                                           "started_at": sessions[0].started_at}).data


class BoardCreatedSerializer(BoardSerializer):
    """The response of POST /api/boards/: the board plus its token. The only
    response with the token: the mobile app puts the number and the token on
    the board straight away."""

    # 64 hex characters; the board uses it as its text for the HMAC key.
    token = serializers.CharField()
