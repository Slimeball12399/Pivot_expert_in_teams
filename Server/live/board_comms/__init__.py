"""Everything about talking to the boards, kept apart from the WebRTC side:
the protocol (how board and server talk, in bytes), the commands (what the
server can tell a board and what it reports) and the design document.
The connections themselves are live.models.BoardConnection, run by
live.Services.BoardService."""
