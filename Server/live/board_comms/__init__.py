"""Everything about talking to the boards, kept apart from the WebRTC side:
protocol.py (how board and server talk, in bytes), commands.py (what the
server can tell a board and what it reports) and BoardComms.md (the design).
The connections themselves are live.models.BoardConnection, run by
live.Services.BoardService."""
