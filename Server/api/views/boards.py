"""Board endpoints (tag "boards"). Admins only: speakers get 403."""

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from core.models import Board
from core.services import BoardsService as board_services
from core.services.BoardsService import (
    BOARD_IN_USE,
    BOARD_NOT_FOUND,
    BOARD_NOT_OFFLINE,
    NO_FREE_BOARD_ID,
    NOT_ADMIN,
)

from ..decorators import role_required
from ..exceptions import CodedError
from ..serializers.boards import (
    BoardCreatedSerializer,
    BoardCreateSerializer,
    BoardSerializer,
    BoardUpdateSerializer,
)
from ..serializers.common import CodedErrorSerializer

TAGS = ["boards"]
# HTTP status for each error code from BoardsService; any other code is a 400.
ERROR_STATUS = {NOT_ADMIN: 403, BOARD_NOT_FOUND: 404, BOARD_IN_USE: 409, BOARD_NOT_OFFLINE: 409,
                NO_FREE_BOARD_ID: 503}


def api_error(error):
    if hasattr(error, "error_dict"):
        return ValidationError(error.message_dict)
    return CodedError(error.messages[0], error.code,
                      status_code=ERROR_STATUS.get(error.code, 400))


@extend_schema_view(
    get=extend_schema(
        tags=TAGS,
        parameters=[
            OpenApiParameter(
                "status", str, many=True, enum=Board.Status.values,
                description="Only boards with one of these statuses; repeat it for more "
                            "(?status=online&status=in_session). None: every board."),
            OpenApiParameter(
                "q", str, description="Search: part of the name or the studio (any case), or of the board number."),
        ],
        responses={200: BoardSerializer(many=True), 400: CodedErrorSerializer}),
    post=extend_schema(
        tags=TAGS, request=BoardCreateSerializer,
        responses={201: BoardCreatedSerializer, 400: CodedErrorSerializer,
                   503: CodedErrorSerializer}),
)
class BoardListView(APIView):
    permission_classes = [IsAuthenticated]

    @role_required(User.Role.ADMIN)
    def get(self, request):
        try:
            boards = board_services.list_boards(user=request.user, statuses=request.query_params.getlist("status"),
                                                query=request.query_params.get("q", ""))
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(BoardSerializer(boards, many=True).data)

    @role_required(User.Role.ADMIN)
    def post(self, request):
        data = BoardCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            board = board_services.create_board(user=request.user, **data.validated_data)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(BoardCreatedSerializer(board).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(tags=TAGS, responses={200: BoardSerializer, 404: CodedErrorSerializer}),
    patch=extend_schema(
        tags=TAGS, request=BoardUpdateSerializer,
        responses={200: BoardSerializer, 400: CodedErrorSerializer, 404: CodedErrorSerializer}),
    delete=extend_schema(
        tags=TAGS, request=None,
        responses={204: None, 404: CodedErrorSerializer, 409: CodedErrorSerializer}),
)
class BoardDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @role_required(User.Role.ADMIN)
    def get(self, request, board_id):
        try:
            board = board_services.get_board(user=request.user, board_id=board_id)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(BoardSerializer(board).data)

    @role_required(User.Role.ADMIN)
    def patch(self, request, board_id):
        data = BoardUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        try:
            board = board_services.update_board(
                user=request.user, board_id=board_id, **data.validated_data)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(BoardSerializer(board).data)

    @role_required(User.Role.ADMIN)
    def delete(self, request, board_id):
        try:
            board_services.delete_board(user=request.user, board_id=board_id)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    tags=TAGS, request=None,
    responses={200: BoardCreatedSerializer, 404: CodedErrorSerializer, 409: CodedErrorSerializer})
class BoardTokenView(APIView):
    """POST /api/boards/<id>/token/: a new token for the board, for when it
    lost its own (flash wiped) or it may have leaked. The response is the
    board with the new token, the only time it is shown (like adding a
    board); the mobile app puts it on the board. The number, name and history
    stay; the old token stops working. Only while the board is offline: else
    409 board_not_offline."""
    permission_classes = [IsAuthenticated]

    @role_required(User.Role.ADMIN)
    def post(self, request, board_id):
        try:
            board = board_services.reset_token(user=request.user, board_id=board_id)
        except DjangoValidationError as e:
            raise api_error(e)
        return Response(BoardCreatedSerializer(board).data)
