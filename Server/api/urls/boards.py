"""Boards, under boards/ (api/urls/__init__.py)."""

from django.urls import path

from ..views.boards import BoardDetailView, BoardListView, BoardTokenView

urlpatterns = [
    # GET: list. POST: add a board (the response has its number and token).
    path("", BoardListView.as_view(), name="boards"),
    # GET: one board. PATCH: change studio / wifi. DELETE: remove.
    path("<int:board_id>/", BoardDetailView.as_view(), name="board"),
    # POST: a new token (the response has it, like adding a board); the old one stops working.
    path("<int:board_id>/token/", BoardTokenView.as_view(), name="board_token"),
]
