"""The boards' stability samples. In the time-series database (TimescaleDB),
not the main one: the router (pivot/db_routers.py) sends every query on these
models there.

No foreign keys to Board or Session: Django can't link tables in two
databases, so they are plain ids, and there are no joins across. Read the
session or talk from the main database first, then its samples by id and
time (Session.samples).
"""

from django.db import models


class StabilitySample(models.Model):
    """One sample from a board, 100 a second while it streams for a session,
    from its BATCH frames (the complete record; the UDP LIVE packets are only
    shown, not stored). Only collected during sessions. Measured values in
    mm and degrees, as the board sends them (live/board_comms/protocol.py).

    A hypertable partitioned on `time` (set up in the migration), so it can
    hold millions of rows and still be read fast by time range."""

    # The session and when the board measured the sample: together they name
    # a sample (a session has one board, sampling at 100 Hz with a clock in
    # microseconds that only moves forward). A board resends what wasn't
    # ACKed after a reconnect, so the same sample can arrive twice; it has the
    # same session and time, so the key makes the second one a no-op (insert
    # with ignore_conflicts). TimescaleDB wants the time column in every
    # unique key, which this has. Its index also serves "a session's samples
    # by time" (Session.samples).
    pk = models.CompositePrimaryKey("session_id", "time")
    # The session the board was streaming for (Session.id).
    session_id = models.UUIDField()
    # When the board measured it (its clock, set from the server's PING), UTC.
    time = models.DateTimeField()
    # When the server got it (UTC), to see how late BATCHes arrive.
    received_at = models.DateTimeField()
    # The board's number (Board.id) and the sample's number on it (+1 per
    # sample, from 0 again after a reboot; a jump means missing samples).
    # u32 on the wire, so bigints.
    board_id = models.PositiveBigIntegerField()
    seq = models.PositiveBigIntegerField()

    # Centre of pressure, mm from the board centre (x right, y front),
    # measured before the disturbance.
    cop_x = models.FloatField()
    cop_y = models.FloatField()
    # Tilt of the board, degrees.
    roll = models.FloatField()
    pitch = models.FloatField()
    # How far the board pushes the balance off, mm (0 when passive).
    dist_x = models.FloatField()
    dist_y = models.FloatField()
    # What the board was doing (live.board_comms.commands.OpState), the
    # difficulty it was set to (1-5, 0 = none) and the sample's flags
    # (live.board_comms.protocol.SampleFlag, u16).
    op_state = models.PositiveSmallIntegerField()
    difficulty = models.PositiveSmallIntegerField()
    flags = models.PositiveIntegerField()

    class Meta:
        indexes = [
            # A board's samples by time.
            models.Index(fields=["board_id", "time"], name="sample_board_time"),
        ]

    def __str__(self):
        return f"Sample {self.seq} of board {self.board_id} at {self.time}"
