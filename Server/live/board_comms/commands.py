"""What the server can ask a board to do and what a board reports, as the
rest of `live` talks about it: the values, nothing about bytes. How they
travel (frames, packets, signatures) is in live/board_comms/protocol.py; the flow is in
live/board_comms/BoardComms.md. The values are agreed with the embedded team."""

from enum import IntEnum


class Command(IntEnum):
    """What the server can ask the board to do (CMD). Every CMD gets exactly
    one CMD_RESULT event back."""
    CALIBRATE = 2  # tilt left/right, then front/back; ends with CALIBRATION_RESULT
    CLEAR_FAULT = 7


class Event(IntEnum):
    """What the board reports on its own (EVENT)."""
    STATE_CHANGED = 1  # from OpState, to OpState
    CMD_RESULT = 2  # cmd_id, ok, Reason
    CALIBRATION_RESULT = 3  # ok, Reason, roll and pitch offset
    FAULT = 4  # fault code


class Reason(IntEnum):
    """Why a command did or didn't work (CMD_RESULT, CALIBRATION_RESULT)."""
    OK = 0
    INVALID_STATE = 1
    BAD_ARGS = 2
    UNKNOWN_CMD = 3
    BUSY = 4
    NOT_IMPLEMENTED = 5
    FAILED = 6


class OpState(IntEnum):
    """What the board is doing, in every sample and in STATUS."""
    BOOT = 0
    SELF_TEST = 1
    IDLE = 2  # connected, not streaming
    CALIBRATING = 3
    READY = 4
    PASSIVE = 5  # streaming, no disturbance
    ACTIVE = 6  # streaming, the board disturbs the balance
    PAUSED = 7
    FAULT = 8
    MAINTENANCE = 9
    OTA_UPDATING = 10


class Mode(IntEnum):
    """Sent in STATE: whether the board tries to unbalance the speaker."""
    PASSIVE = 0
    ACTIVE = 1
