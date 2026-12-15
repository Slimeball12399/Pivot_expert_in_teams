"""The query of a speaker's own progress (GET /api/me/progress/)."""

from rest_framework import serializers

from core.services.ProgressService import DEFAULT_PER, DEFAULT_PERIOD, PER, PERIODS


class ProgressQuerySerializer(serializers.Serializer):
    """Query parameters, all optional: per week or session, and a period back
    from today or a start and end (YYYY-MM-DD; a start or end given wins over
    the period)."""

    per = serializers.ChoiceField(choices=PER, default=DEFAULT_PER)
    period = serializers.ChoiceField(choices=list(PERIODS), default=DEFAULT_PERIOD)
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
