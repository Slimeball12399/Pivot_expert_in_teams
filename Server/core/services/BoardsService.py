"""Pivot boards: adding, reading, changing and removing them. The mobile app
uses these to set boards up; the board gateway in `live` only reads boards
and sets what the board reports (firmware_version, last_online_at,
calibrated_at), never through these functions.

Boards are shared: a board belongs to a studio, not to one trainer, so every
admin sees and manages every board. Only admins may use any of these;
speakers get NOT_ADMIN. A board is identified by its number (Board.id, the
device_id it sends on the wire), a random number the server picks when the
board is added, like its token.
"""
import secrets
from collections.abc import Iterable

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import CharField, Prefetch, Q
from django.db.models.functions import Cast

from accounts.models import User
from core.models import Board, Session

# Error codes (ValidationError.code) the API reacts to.
NOT_ADMIN = "not_admin"
BOARD_NOT_FOUND = "board_not_found"
BOARD_IN_USE = "board_in_use"
NO_FREE_BOARD_ID = "no_free_board_id"
INVALID_STATUS = "invalid_status"
BOARD_NOT_OFFLINE = "board_not_offline"


# --- Create ---

@transaction.atomic
def create_board(user: User, name: str, studio: str, wifi: str = "") -> Board:
    """Adds a board and returns it with the number and token the server made
    for it (board.token; stored encrypted). The mobile app puts both on the
    board; the API shows the token only in this response."""
    if user.role != User.Role.ADMIN:
        raise ValidationError("Only admins can manage boards.", code=NOT_ADMIN)

    # A random number from 1 to 2^32 - 1 (the u32 device_id; 0 is left out),
    # drawn again if it is taken. With about 4.3 billion numbers a single
    # draw is already almost never taken, so 10 tries only fail if something
    # is badly wrong (e.g. a broken random source), never by bad luck.
    for _ in range(10):
        board_id = secrets.randbelow(2**32 - 1) + 1
        if not Board.objects.filter(id=board_id).exists():
            break
    else:
        raise ValidationError("No free board number was found; try again.", code=NO_FREE_BOARD_ID)

    # The token: 32 random bytes as 64 hex characters, encrypted by the model.
    board = Board(id=board_id, token=secrets.token_hex(32), name=name, studio=studio, wifi=wifi)
    # The model's validators: the number is in range, the name is set and no
    # other board has it, studio is set, the Wi-Fi name is at most 32
    # characters. One ValidationError with every field error found.
    board.full_clean()
    board.save(force_insert=True)
    return board


# --- Read ---

def get_board(user: User, board_id: int) -> Board:
    """The board with number `board_id`."""
    if user.role != User.Role.ADMIN:
        raise ValidationError("Only admins can manage boards.", code=NOT_ADMIN)
    board = Board.objects.filter(id=board_id).first()
    if board is None:
        raise ValidationError(f"There is no board {board_id}.", code=BOARD_NOT_FOUND)
    return board


def list_boards(user: User, statuses: Iterable[str] = (), query: str = "") -> list[Board]:
    """Every board, by number, or only those with one of `statuses`
    (Board.Status values: online, in_session, offline; none given: all) and
    matching `query`: part of the name or the studio (any case), or of the
    board number (as typed; blank: no search). The one filter for every
    board list: the API's GET /api/boards/?status=&q= and the web's GET
    /boards/?status=&q= (the start dialog asks for the online ones). Not
    paged: a handful of boards per studio. Each comes with its live session,
    if it is in one, in board.live_sessions (a list of at most one, with its
    trainer), so a list needs no query per board. An unknown status:
    INVALID_STATUS."""
    if user.role != User.Role.ADMIN:
        raise ValidationError("Only admins can manage boards.", code=NOT_ADMIN)
    statuses = set(statuses)
    unknown = statuses - set(Board.Status.values)
    if unknown:
        raise ValidationError(
            f"Unknown board status {', '.join(sorted(unknown))}; use {', '.join(Board.Status.values)}.",
            code=INVALID_STATUS)
    boards = Board.objects.order_by("id").prefetch_related(Prefetch(
        "sessions", to_attr="live_sessions",
        queryset=Session.objects.filter(status=Session.Status.LIVE).select_related("trainer__user")))
    if statuses:
        boards = boards.filter(status__in=statuses)
    query = query.strip()
    if query:
        # The number as text, so part of it matches too ("0142" finds 30142...).
        boards = boards.annotate(number=Cast("id", CharField())).filter(
            Q(name__icontains=query) | Q(studio__icontains=query) | Q(number__contains=query))
    return list(boards)


# --- Update ---

@transaction.atomic
def update_board(user: User, board_id: int, name: str | None = None, studio: str | None = None,
                 wifi: str | None = None) -> Board:
    """Changes a board's name, studio and/or Wi-Fi network and returns it.
    None leaves a field as it is; wifi="" clears the network. A name another
    board has is a field error ("name"). The number never
    changes (a different number is a different board), and the fields the
    board reports are set by the gateway only."""
    board = get_board(user=user, board_id=board_id)

    changes = {}
    if name is not None:
        changes["name"] = name
    if studio is not None:
        changes["studio"] = studio
    if wifi is not None:
        changes["wifi"] = wifi
    if not changes:
        return board

    for field, value in changes.items():
        setattr(board, field, value)
    board.full_clean()
    board.save(update_fields=list(changes))
    return board


@transaction.atomic
def reset_token(user: User, board_id: int) -> Board:
    """Gives the board a new token and returns it (board.token; stored
    encrypted), for when the board lost its token (flash wiped, firmware put
    on again) or it may have leaked. The number, name and history stay; the
    old token stops working, and the mobile app puts the new one on the board
    as when it was added. Only while the board is offline (no connection
    still running on the old token): else BOARD_NOT_OFFLINE."""
    board = get_board(user=user, board_id=board_id)
    if board.status != Board.Status.OFFLINE:
        raise ValidationError(
            f"Board {board.name} is {board.get_status_display().lower()}; turn it off first.",
            code=BOARD_NOT_OFFLINE)
    # Like create_board: 32 random bytes as 64 hex characters, encrypted by the model.
    board.token = secrets.token_hex(32)
    board.save(update_fields=["token_encrypted"])
    return board


# --- Delete ---

@transaction.atomic
def delete_board(user: User, board_id: int) -> None:
    """Removes a board. Refused while it is in a LIVE session; past sessions
    keep their history without it (Session.board is SET_NULL). The board
    can't connect any more afterwards: its number is unknown to the gateway."""
    board = get_board(user=user, board_id=board_id)
    if Session.objects.filter(board=board, status=Session.Status.LIVE).exists():
        raise ValidationError(
            f"Board {board_id} is in a live session; finish the session first.",
            code=BOARD_IN_USE)
    board.delete()
