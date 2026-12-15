"""The boards' stability samples: storing, reading and deleting them, in the
time-series database (the router sends every query on StabilitySample there).

No update: samples are raw measurements and never change once stored.

Samples come from the board gateway (live.Services.BoardService) as objects
with the fields of live.board_comms.protocol.Sample (t_us, seq, cop_x, cop_y,
roll, pitch, dist_x, dist_y, op_state, difficulty, flags), in mm and degrees.
This module doesn't import live: anything with those fields works, which
keeps it easy to test.

The functions are plain (sync), like the other services; the gateway, which
runs on the live process's event loop, calls them through sync_to_async.
"""
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from django.utils import timezone

from telemetry.models import StabilitySample

# The board's clock counts microseconds since the Unix epoch (UTC).
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


# --- Create ---

def store_samples(session_id: uuid.UUID, board_id: int, samples: Iterable) -> int:
    """Stores one BATCH of a board's samples for a session, in one insert,
    and returns how many were given. A sample already stored (the board
    resends what wasn't ACKed after a reconnect) is skipped by the key
    (session_id, time), not stored twice. The gateway ACKs only after this
    returns: an ACK tells the board it may forget the samples."""
    received_at = timezone.now()
    rows = [
        StabilitySample(
            session_id=session_id,
            # Exact to the microsecond (a float division would round).
            time=EPOCH + timedelta(microseconds=sample.t_us),
            received_at=received_at,
            board_id=board_id,
            seq=sample.seq,
            cop_x=sample.cop_x,
            cop_y=sample.cop_y,
            roll=sample.roll,
            pitch=sample.pitch,
            dist_x=sample.dist_x,
            dist_y=sample.dist_y,
            op_state=sample.op_state,
            difficulty=sample.difficulty,
            flags=int(sample.flags),
        )
        for sample in samples
    ]
    # One statement, so no transaction needed; ON CONFLICT DO NOTHING for resends.
    StabilitySample.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


# --- Read ---

def get_samples(session_id: uuid.UUID, start: datetime | None = None,
                end: datetime | None = None) -> list[StabilitySample]:
    """A session's samples, oldest first. start and end (UTC, end not
    included) narrow it to a stretch, e.g. one talk."""
    samples = StabilitySample.objects.filter(session_id=session_id)
    if start is not None:
        samples = samples.filter(time__gte=start)
    if end is not None:
        samples = samples.filter(time__lt=end)
    return list(samples.order_by("time"))


# --- Delete ---

def delete_samples(session_ids: Iterable[uuid.UUID]) -> int:
    """Deletes every sample of these sessions (e.g. a speaker's, when their
    account is deleted: collect the session ids before the sessions go) and
    returns how many rows went."""
    deleted, _ = StabilitySample.objects.filter(
        session_id__in=list(session_ids)).delete()
    return deleted
