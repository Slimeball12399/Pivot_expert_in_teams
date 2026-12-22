"""A speaker's own progress (tag "progress")."""

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from core.services.GraphsService import get_progress_graph
from core.services.ProgressService import get_progress

from ..decorators import role_required
from ..serializers.common import CodedErrorSerializer
from ..serializers.progress import ProgressQuerySerializer


class MyProgressView(APIView):
    """GET /api/me/progress/ - the logged-in speaker's progress over all
    their sessions, the same as the progress graph on their trainer's page:
    {"progress": {"per", "period", "start", "end", "points", "first",
    "latest", "measures"}, "graph": {"labels", "speech", "stability",
    "per", "y"}}. Speakers only."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["progress"], parameters=[ProgressQuerySerializer],
        responses={200: OpenApiResponse(
            OpenApiTypes.OBJECT,
            description="progress: the range and its points per week or session, the first and "
                        "latest point, and the detailed measures with their change; graph: the "
                        "chart config (labels and scores)."),
            400: CodedErrorSerializer})
    @role_required(User.Role.SPEAKER)
    def get(self, request):
        query = ProgressQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        try:
            progress = get_progress(request.user.id, **query.validated_data)
        except DjangoValidationError as e:
            raise ValidationError(e.message_dict)
        return Response({"progress": progress, "graph": get_progress_graph(progress)})
