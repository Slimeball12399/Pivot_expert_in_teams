"""Boards for the web pages: the boards as JSON (the session dialog and the
home page's device cards), the Devices page (a paged grid of board cards with
their whole setup) and the cards' two commands, calibrate and clear fault.
The list comes from list_boards(), the same filter as the API's GET
/api/boards/?status=, so every board list filters the same way."""

import logging

from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from api.serializers.boards import BoardSerializer
from core.models import Board
from core.services.BoardsService import list_boards
from live.client import LiveClient, LiveError

from ..decorators import role_required
from ..pagination import paginate

logger = logging.getLogger(__name__)

# The Devices page's status filter: the tags, and the board status each keeps
# ("all": every board).
STATUS_OPTIONS = [
    {"value": "all", "label": "All"},
    {"value": Board.Status.ONLINE, "label": "Online"},
    {"value": Board.Status.IN_SESSION, "label": "In session"},
    {"value": Board.Status.OFFLINE, "label": "Offline"},
]
# Cards per page: three rows of four.
BOARDS_PER_PAGE = 12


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


@require_GET
@role_required(User.Role.ADMIN)
def board_page(request):
    """The Devices page: every board as a card with its whole setup (name,
    studio, number, status, Wi-Fi, firmware, last online, last calibration,
    when it was added and, in a session, whose) and two buttons, Calibrate
    and Clear fault. 12 to a page; ?status= (all, online, in_session,
    offline) and ?q= (part of the name, the studio or the number) narrow it
    like the board JSON does."""
    status = request.GET.get("status", "all")
    if status not in {option["value"] for option in STATUS_OPTIONS}:
        status = "all"
    query = request.GET.get("q", "").strip()
    boards = list_boards(user=request.user, statuses=[] if status == "all" else [status], query=query)
    page, querystring = paginate(request, boards, per_page=BOARDS_PER_PAGE)
    for board in page.object_list:
        # The firmware as the board reports it: u16, 0x0200 is version 2.0.
        board.firmware_label = (f"{board.firmware_version >> 8}.{board.firmware_version & 0xFF}"
                                if board.firmware_version is not None else None)
    return render(request, "web/devices.html", {
        "page": page,
        "querystring": querystring,
        "board_count": len(boards),
        "status": status,
        "query": query,
        "filter_groups": [{"name": "status", "label": "Status", "multiple": False,
                           "options": STATUS_OPTIONS, "selected": [status]}],
    })


@require_POST
@role_required(User.Role.ADMIN)
def board_command(request, board_id, command):
    """POST: asks the board to `command`, "calibrate" or "clear_fault" (the
    URL says which), through the live process. JSON: {"ok": true, "command",
    "accepted": true} once the board has accepted it; a calibration then goes
    on until the person has tilted the board, and Board.calibrated_at is saved
    when it ends well. A board that doesn't exist: 404.

    Errors are {"code", "errors": {"__all__": [...]}}: 409 board_in_session
    (it is in a live session: never during a talk), 409 board_offline (not
    connected), 409 with the board's own reason (busy, invalid_state, ...),
    504 command_timeout, 503 live_unavailable."""
    board = Board.objects.filter(pk=board_id).first()
    if board is None:
        raise Http404
    if board.status == Board.Status.IN_SESSION:
        return JsonResponse({"code": "board_in_session", "errors": {"__all__": [
            "The board is in a live session. Wait until the session has ended."]}}, status=409)
    try:
        result = LiveClient().board_command(board.id, command)
    except LiveError as error:
        # The live process's own answers go on as they are (404, not connected,
        # is a conflict here: the board exists); anything else is ours.
        if error.status in (404, 409, 504):
            return JsonResponse({"code": error.code, "errors": {"__all__": [error.detail]}},
                                status=409 if error.status == 404 else error.status)
        logger.warning("Live process call failed for board %s: %s (%s)", board.id, error.detail, error.code)
        return JsonResponse({"code": "live_unavailable", "errors": {"__all__": [
            "The live connection isn't available right now."]}}, status=503)
    return JsonResponse({"ok": True, **result})
