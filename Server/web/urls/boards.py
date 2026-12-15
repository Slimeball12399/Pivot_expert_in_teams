"""Boards, under boards/."""

from django.urls import path

from ..views import boards

urlpatterns = [
    # GET: the boards as JSON, ?status= to filter (the session dialog asks for the online ones).
    path("", boards.board_list, name="boards"),
]
