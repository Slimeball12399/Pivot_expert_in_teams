"""Sessions, under sessions/."""

from django.urls import path

from ..views.sessions import SessionDetailView, SessionJoinAnswerView, SessionJoinView, SessionListView

urlpatterns = [
    # GET: list. POST: create.
    path("", SessionListView.as_view(), name="sessions"),
    # GET: the session with its talks. PATCH: change. DELETE: cancel.
    path("<uuid:session_id>/", SessionDetailView.as_view(), name="session"),
    # POST: a speaker's phone joins the live feedback: the offer.
    path("<uuid:session_id>/join/", SessionJoinView.as_view(), name="session-join"),
    # POST: the phone's answer to that offer.
    path("<uuid:session_id>/join/answer/", SessionJoinAnswerView.as_view(), name="session-join-answer"),
]
