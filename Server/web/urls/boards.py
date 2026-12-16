"""Boards, under boards/."""

from django.urls import path

from ..views import boards

urlpatterns = [
    # GET: the boards as JSON, ?status= to filter (the session dialog asks for the online ones).
    path("", boards.board_list, name="boards"),
    # POST: the Devices page's two buttons (JSON): the board calibrates or clears its fault.
    path("<int:board_id>/calibrate/", boards.board_command, {"command": "calibrate"}, name="board_calibrate"),
    path("<int:board_id>/clear-fault/", boards.board_command, {"command": "clear_fault"},
         name="board_clear_fault"),
]
