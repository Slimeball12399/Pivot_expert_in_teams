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

from django.core.exceptions import ValidationError
from django.db import transaction

from accounts.models import User
from core.models import Board, Session

# Error codes (ValidationError.code) the API reacts to.
NOT_ADMIN = "not_admin"
BOARD_NOT_FOUND = "board_not_found"
BOARD_IN_USE = "board_in_use"
NO_FREE_BOARD_ID = "no_free_board_id"


# --- Create ---

@transaction.atomic
def create_board(user: User, studio: str, wifi: str = "") -> Board:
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
    board = Board(id=board_id, token=secrets.token_hex(32), studio=studio, wifi=wifi)
    # The model's validators: the number is in range, studio is set, the
    # Wi-Fi name is at most 32 characters. One ValidationError with every
    # field error found.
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


def list_boards(user: User) -> list[Board]:
    """Every board, by number. Not paged: a handful of boards per studio."""
    if user.role != User.Role.ADMIN:
        raise ValidationError("Only admins can manage boards.", code=NOT_ADMIN)
    return list(Board.objects.order_by("id"))


# --- Update ---

@transaction.atomic
def update_board(user: User, board_id: int, studio: str | None = None,
                 wifi: str | None = None) -> Board:
    """Changes a board's studio and/or Wi-Fi network and returns it. None
    leaves a field as it is; wifi="" clears the network. The number never
    changes (a different number is a different board), and the fields the
    board reports are set by the gateway only."""
    board = get_board(user=user, board_id=board_id)

    changes = {}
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
