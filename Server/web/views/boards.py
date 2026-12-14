"""Boards for the web pages, as JSON. The list comes from list_boards(), the
same filter as the API's GET /api/boards/?status=, so every board list
(the start dialog now, a devices screen later) filters the same way."""

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from accounts.models import User
from api.serializers.boards import BoardSerializer
from core.services.BoardsService import list_boards

from ..decorators import role_required


@require_GET
@role_required(User.Role.ADMIN)
def board_list(request):
    """GET: {"boards": [...]}, by number, each as the API shows it
    (BoardSerializer: id, name, studio, wifi, status, firmware_version,
    last_online_at, calibrated_at, created_at, live_session: {"trainer",
    "started_at"} or null; never the token). ?status=
    (repeatable: ?status=online&status=in_session) keeps only those statuses;
    none: every board. ?q= searches: part of the name or the studio (any
    case), or of the board number. The session dialog asks for ?status=online, the free ones
    to start on. An unknown status: 400 {"errors": {"status": [...]}}."""
    try:
        boards = list_boards(user=request.user, statuses=request.GET.getlist("status"),
                             query=request.GET.get("q", ""))
    except ValidationError as error:
        return JsonResponse({"errors": {"status": error.messages}}, status=400)
    return JsonResponse({"boards": BoardSerializer(boards, many=True).data})
