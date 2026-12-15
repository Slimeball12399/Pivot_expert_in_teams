"""Session endpoints (tag "sessions")."""

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from core.services import SessionsService as session_services
from core.services.SessionsService import (
    INVALID_TRANSITION,
    SESSION_NOT_LIVE,
    SESSION_NOT_YOURS,
    STREAMING_NOT_ALLOWED,
)
from live.client import LiveClient, LiveError
from live.models import Connection

from ..decorators import role_required
from ..exceptions import CodedError
from ..serializers.common import CodedErrorSerializer
from ..serializers.sessions import (
    SessionCreateSerializer,
    SessionDetailSerializer,
    SessionJoinAnswerSerializer,
    SessionJoinOfferSerializer,
    SessionListQuerySerializer,
    SessionSerializer,
    SessionUpdateSerializer,
)

TAGS = ["sessions"]
# HTTP status for each error code from SessionsService; any other code is a 400.
ERROR_STATUS = {SESSION_NOT_YOURS: 404, INVALID_TRANSITION: 409, SESSION_NOT_LIVE: 409,
                STREAMING_NOT_ALLOWED: 403}


def api_error(error):
    if hasattr(error, "error_dict"):
        return ValidationError(error.message_dict)
    return CodedError(error.messages[0], error.code,
                      status_code=ERROR_STATUS.get(error.code, 400))


@extend_schema_view(
    get=extend_schema(
        tags=TAGS, parameters=[SessionListQuerySerializer],
        responses={200: SessionSerializer(many=True), 400: CodedErrorSerializer}),
    post=extend_schema(
        tags=TAGS, request=SessionCreateSerializer,
        responses={201: SessionSerializer, 400: CodedErrorSerializer}),
)
class SessionListView(APIView):
    permission_classes = [IsAuthenticated]

    @role_required(User.Role.ADMIN, User.Role.SPEAKER)
    def get(self, request):
        query = SessionListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        try:
            sessions = session_services.list_sessions(
                user=request.user, statuses=filters.get("status"),
                speaker_id=filters.get("speaker_id"),
                limit=filters["limit"], offset=filters["offset"])
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(SessionSerializer(sessions, many=True).data)

    @role_required(User.Role.ADMIN)
    def post(self, request):
        data = SessionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            session = session_services.create_session(trainer=request.user, **data.validated_data)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(SessionSerializer(session).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(
        tags=TAGS, responses={200: SessionDetailSerializer, 404: CodedErrorSerializer}),
    patch=extend_schema(
        tags=TAGS, request=SessionUpdateSerializer,
        responses={200: SessionDetailSerializer, 400: CodedErrorSerializer,
                   404: CodedErrorSerializer, 409: CodedErrorSerializer}),
    delete=extend_schema(
        tags=TAGS, request=None,
        responses={200: SessionDetailSerializer, 404: CodedErrorSerializer,
                   409: CodedErrorSerializer}),
)
class SessionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @role_required(User.Role.ADMIN, User.Role.SPEAKER)
    def get(self, request, session_id):
        try:
            session = session_services.get_session(user=request.user, session_id=session_id)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(SessionDetailSerializer(session).data)

    @role_required(User.Role.ADMIN)
    def patch(self, request, session_id):
        data = SessionUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        try:
            session = session_services.update_session(
                trainer=request.user, session_id=session_id, **data.validated_data)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(SessionDetailSerializer(session).data)

    @role_required(User.Role.ADMIN)
    def delete(self, request, session_id):
        try:
            session = session_services.cancel_session(trainer=request.user, session_id=session_id)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(SessionDetailSerializer(session).data)


def live_api_error(error):
    """A LiveError as the API's error: the live process's own "nothing
    waiting" (404) and "wrong state" (409, e.g. the offer was replaced by a
    newer one) go to the phone as they are, so it starts over; anything else
    means the live connection isn't available (503)."""
    if error.status in (404, 409):
        return CodedError(error.detail, error.code, status_code=error.status)
    return CodedError("The live connection isn't available right now.", error.code, status_code=503)


@extend_schema_view(post=extend_schema(
    tags=TAGS, request=None,
    responses={200: SessionJoinOfferSerializer, 403: CodedErrorSerializer, 404: CodedErrorSerializer,
               409: CodedErrorSerializer, 503: CodedErrorSerializer}))
class SessionJoinView(APIView):
    """POST: the speaker's phone joins the live feedback of its session. Only
    while the session is live and its display shows the feedback on the phone
    (MOBILE or BOTH). Returns the offer for the phone's WebRTC connection
    (a new one replaces an older one: a reconnect is just joining again); the
    phone then sends its answer to join/answer/. The connection carries
    the live feedback and talk events, and takes no commands."""

    permission_classes = [IsAuthenticated]

    @role_required(User.Role.SPEAKER)
    def post(self, request, session_id):
        try:
            session = session_services.get_streamable_session(user=request.user, session_id=session_id)
        except DjangoValidationError as e:
            raise api_error(e)
        try:
            offer = LiveClient().offer(session.id, request.user.id, Connection.Kind.SPEAKER_FEEDBACK)
        except LiveError as error:
            raise live_api_error(error)
        return Response(SessionJoinOfferSerializer(offer).data)


@extend_schema_view(post=extend_schema(
    tags=TAGS, request=SessionJoinAnswerSerializer,
    responses={204: None, 400: CodedErrorSerializer, 403: CodedErrorSerializer, 404: CodedErrorSerializer,
               409: CodedErrorSerializer, 503: CodedErrorSerializer}))
class SessionJoinAnswerView(APIView):
    """POST {"sdp"}: the phone's answer to the offer join/ gave. The session
    is checked again (it may have ended since). 204: passed on; the connection
    then comes up by itself (ICE and DTLS)."""

    permission_classes = [IsAuthenticated]

    @role_required(User.Role.SPEAKER)
    def post(self, request, session_id):
        data = SessionJoinAnswerSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            session = session_services.get_streamable_session(user=request.user, session_id=session_id)
        except DjangoValidationError as e:
            raise api_error(e)
        try:
            LiveClient().answer(session.id, request.user.id, Connection.Kind.SPEAKER_FEEDBACK,
                                data.validated_data["sdp"])
        except LiveError as error:
            raise live_api_error(error)
        return Response(status=status.HTTP_204_NO_CONTENT)
