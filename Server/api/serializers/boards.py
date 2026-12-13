"""Boards (Pivot balance boards), set up from the mobile app.

The serializers only check the shape of the input. The rules (admins only,
not while the board is in a live session) run in
core.services.BoardsService, which the views call.
"""

from rest_framework import serializers

from core.models import Board

# Base serializer: the fields an admin sets on a board, defined once here.


class BoardBaseSerializer(serializers.Serializer):
    """What the admin chooses: the board's name, where it is, and the Wi-Fi
    network the mobile app set it up for (blank: not set up yet)."""

    # What people call it, e.g. "PV-0142"; no other board may have it
    # (checked by BoardsService: a "name" field error).
    name = serializers.CharField(max_length=50)
    # Where the board is, e.g. "Studio A".
    studio = serializers.CharField(max_length=100)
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


class BoardCreatedSerializer(BoardSerializer):
    """The response of POST /api/boards/: the board plus its token. The only
    response with the token: the mobile app puts the number and the token on
    the board straight away."""

    # 64 hex characters; the board uses it as its text for the HMAC key.
    token = serializers.CharField()
