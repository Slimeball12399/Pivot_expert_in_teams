"""Boards, under boards/ (web/urls/__init__.py)."""

from django.urls import path

from ..views import boards

urlpatterns = [
    # GET: the boards as JSON, ?status= to filter (the session dialog asks for the online ones).
    path("", boards.board_list, name="boards"),
]
