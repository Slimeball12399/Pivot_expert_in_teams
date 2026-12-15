import uuid
from types import SimpleNamespace

from asgiref.sync import async_to_sync

from core.models import Session, Talk
from live.models import Connection, Recording
from live.Services.CommandsService import Command
from live.Services.ConnectionService import ConnectionService

from .test_commands import CommandsServiceTestCase, FakeChannel


class FakePeer:
    """Stands in for the aiortc peer connection: it can only be closed."""

    def __init__(self):
        self.closed = False

    async def close(self):
        self.closed = True

# ConnectionService.connection_dropped: what a lost connection does, and the
# reconnect timeout (time_out). No WebRTC: the connection has no peer, a fake
# channel stands in for the data channel. Offers and answers need aiortc and a
# browser; they are tried by hand.


class ConnectionDroppedTests(CommandsServiceTestCase):
    def setUp(self):
        super().setUp()
        self.connections = ConnectionService(ice_servers=[], commands=self.service, audio=self.audio)

    def drop(self, connection=None):
        async_to_sync(self.connections.connection_dropped)(connection or self.connection)

    def test_pauses_a_recording_talk(self):
        self.command(Command.START_TALK)
        self.drop()
        talk = Talk.objects.get(session=self.session)

        with self.subTest("the connection: disconnected, with the time"):
            self.assertEqual(self.connection.state, Connection.State.DISCONNECTED)
            self.assertIsNotNone(self.connection.disconnected_at)
        with self.subTest("the talk: paused, through the pause command"):
            self.assertEqual(talk.status, Talk.Status.PAUSED)
            self.assertEqual(talk.pauses.count(), 1)
        with self.subTest("the recording: paused with it"):
            self.assertEqual(self.audio.recordings[self.session.id].state, Recording.State.PAUSED)
        with self.subTest("dropping again: still one pause"):
            self.drop()
            self.assertEqual(talk.pauses.count(), 1)

    def test_without_a_talk_nothing_happens(self):
        self.drop()
        self.assertEqual(self.connection.state, Connection.State.DISCONNECTED)
        self.assertFalse(Talk.objects.exists())

    def test_the_speakers_connection_leaves_the_talk(self):
        self.command(Command.START_TALK)
        phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        self.drop(phone)
        self.assertEqual(phone.state, Connection.State.DISCONNECTED)
        self.assertEqual(Talk.objects.get(session=self.session).status, Talk.Status.RECORDING)


class BoardSampleTests(CommandsServiceTestCase):
    """send_board_sample: a board's live sample to the session's trainer, on
    the "board" channel (a fake one here)."""

    def setUp(self):
        super().setUp()
        self.connections = ConnectionService(ice_servers=[], commands=self.service, audio=self.audio)
        self.connections.connections[self.connection.key] = self.connection
        self.sample = SimpleNamespace(t_us=1_765_600_000_123_456, roll=1.234, pitch=-0.567, cop_x=12.34, cop_y=-5.67)

    def test_sends_the_sample(self):
        self.connection.board_channel = FakeChannel()
        self.assertIs(self.connections.send_board_sample(self.session.id, self.sample), True)
        self.assertEqual(self.connection.board_channel.sent, [
            {"t": 1_765_600_000_123, "roll": 1.23, "pitch": -0.57, "cop_x": 12.3, "cop_y": -5.7}])
        # Nothing on the control channel: the board has its own.
        self.assertEqual(self.connection.channel.sent, [])

    def test_the_phone_gets_it_too(self):
        self.connection.board_channel = FakeChannel()
        phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        phone.board_channel = FakeChannel()
        self.connections.connections[phone.key] = phone

        self.assertIs(self.connections.send_board_sample(self.session.id, self.sample), True)
        self.assertEqual(phone.board_channel.sent, self.connection.board_channel.sent)
        self.assertEqual(len(phone.board_channel.sent), 1)

        with self.subTest("the trainer's channel closed: only the phone gets it"):
            self.connection.board_channel.readyState = "closed"
            self.assertIs(self.connections.send_board_sample(self.session.id, self.sample), True)
            self.assertEqual(len(phone.board_channel.sent), 2)
            self.assertEqual(len(self.connection.board_channel.sent), 1)

    def test_nothing_without_an_open_channel(self):
        cases = [
            ("no board channel", None),
            ("not open yet, or closed", FakeChannel("connecting")),
        ]
        for label, channel in cases:
            with self.subTest(label):
                self.connection.board_channel = channel
                self.assertIs(self.connections.send_board_sample(self.session.id, self.sample), False)
        with self.subTest("no connection for the session"):
            self.assertIs(self.connections.send_board_sample(uuid.uuid4(), self.sample), False)


class BoardChangedTests(CommandsServiceTestCase):
    """board_changed: the session's board dropped or came back (from the
    board gateway). The talk pauses on a drop and stays paused; the screen
    is told either way."""

    def setUp(self):
        super().setUp()
        self.connections = ConnectionService(ice_servers=[], commands=self.service, audio=self.audio)
        self.connections.connections[self.connection.key] = self.connection

    def change(self, connected, session_id=None):
        async_to_sync(self.connections.board_changed)(session_id or self.session.id, connected)

    def test_a_drop_pauses_the_talk_and_tells_the_screen(self):
        self.command(Command.START_TALK)
        self.change(False)
        talk = Talk.objects.get(session=self.session)
        with self.subTest("the talk: paused, through the pause command"):
            self.assertEqual(talk.status, Talk.Status.PAUSED)
            self.assertEqual(self.audio.recordings[self.session.id].state, Recording.State.PAUSED)
        with self.subTest("the screen: told"):
            self.assertEqual(self.connection.channel.sent[-1], {"type": "board_status", "state": "offline"})

        with self.subTest("back: the screen is told, the talk stays paused (the trainer resumes)"):
            self.change(True)
            self.assertEqual(self.connection.channel.sent[-1], {"type": "board_status", "state": "online"})
            talk.refresh_from_db()
            self.assertEqual(talk.status, Talk.Status.PAUSED)

    def test_without_a_talk_only_the_screen_is_told(self):
        self.change(False)
        self.assertFalse(Talk.objects.exists())
        self.assertEqual(self.connection.channel.sent, [{"type": "board_status", "state": "offline"}])

    def test_no_trainer_connection_nothing_happens(self):
        self.change(False, session_id=uuid.uuid4())
        self.assertEqual(self.connection.channel.sent, [])

    def test_the_phone_is_told_too_and_leaves_the_talk(self):
        phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        self.connections.connections[phone.key] = phone
        self.command(Command.START_TALK)

        self.change(False)
        self.assertEqual(phone.channel.sent, [{"type": "board_status", "state": "offline"}])
        # Paused once, by the trainer's connection (the phone commands nothing).
        self.assertEqual(Talk.objects.get(session=self.session).pauses.count(), 1)
        self.change(True)
        self.assertEqual(phone.channel.sent[-1], {"type": "board_status", "state": "online"})

    def test_a_phone_without_a_trainer_connection_is_still_told(self):
        phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        self.connections.connections = {phone.key: phone}
        self.change(False)
        self.assertEqual(phone.channel.sent, [{"type": "board_status", "state": "offline"}])


class ReconnectTimeoutTests(CommandsServiceTestCase):
    """The trainer's connection drops and doesn't come back: after
    reconnect_timeout the session is finished, its open talk failed."""

    def setUp(self):
        super().setUp()
        # Long while dropping, so the timer a drop starts doesn't fire in the test.
        self.connections = ConnectionService(ice_servers=[], commands=self.service, audio=self.audio,
                                             reconnect_timeout=60)

    def time_out(self):
        """Runs the timer itself, without its wait."""
        self.connections.reconnect_timeout = 0
        async_to_sync(self.connections.time_out)(self.session.id, self.trainer.user.id)

    def test_a_drop_starts_the_timer_once(self):
        async_to_sync(self.connections.connection_dropped)(self.connection)
        self.assertIn(self.connection.key, self.connections.timeouts)
        timer = self.connections.timeouts[self.connection.key]
        async_to_sync(self.connections.connection_dropped)(self.connection)
        self.assertIs(self.connections.timeouts[self.connection.key], timer)

    def test_the_speakers_drop_starts_none(self):
        phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        async_to_sync(self.connections.connection_dropped)(phone)
        self.assertEqual(self.connections.timeouts, {})

    def test_no_reconnect_finishes_the_session_and_fails_the_talk(self):
        self.command(Command.START_TALK)
        talk = Talk.objects.get(session=self.session)
        async_to_sync(self.connections.connection_dropped)(self.connection)
        with self.assertLogs("live.Services.ConnectionService", "INFO"):
            self.time_out()

        self.session.refresh_from_db()
        talk.refresh_from_db()
        with self.subTest("the session: finished, with its end"):
            self.assertEqual(self.session.status, Session.Status.FINISHED)
            self.assertIsNotNone(self.session.ended_at)
        with self.subTest("the talk: failed, with what it recorded"):
            self.assertEqual(talk.status, Talk.Status.FAILED)
            self.assertIsNotNone(talk.duration)
        with self.subTest("its recording: closed, the file kept"):
            self.assertNotIn(self.session.id, self.audio.recordings)
            self.assertTrue((self.audio.recordings_dir / f"{talk.id}.pcm").exists())
        with self.subTest("the timer: gone"):
            self.assertNotIn(self.connection.key, self.connections.timeouts)

    def test_a_session_ended_meanwhile_is_left_alone(self):
        Session.objects.filter(pk=self.session.pk).update(status=Session.Status.FINISHED)
        self.time_out()
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, Session.Status.FINISHED)


class SessionEndedTests(CommandsServiceTestCase):
    """close_session tells the speaker's phone before it closes the
    connections, and says why."""

    def setUp(self):
        super().setUp()
        self.connections = ConnectionService(ice_servers=[], commands=self.service, audio=self.audio,
                                             farewell_delay=0)
        self.phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        for connection in (self.connection, self.phone):
            connection.peer = FakePeer()
            self.connections.connections[connection.key] = connection

    def test_the_phone_is_told_then_everything_is_closed(self):
        self.assertTrue(async_to_sync(self.connections.close_session)(self.session.id))

        with self.subTest("the phone: told why"):
            self.assertEqual(self.phone.channel.sent, [{"type": "session_ended", "reason": "finished"}])
        with self.subTest("the trainer's screen: not told, it ended the session itself"):
            self.assertEqual(self.connection.channel.sent, [])
        with self.subTest("both closed and forgotten"):
            self.assertTrue(self.phone.peer.closed)
            self.assertTrue(self.connection.peer.closed)
            self.assertEqual(self.connections.connections, {})

    def test_no_reconnect_says_the_trainer_was_lost(self):
        self.connections.reconnect_timeout = 0
        with self.assertLogs("live.Services.ConnectionService", "INFO"):
            async_to_sync(self.connections.time_out)(self.session.id, self.trainer.user.id)
        self.assertEqual(self.phone.channel.sent, [{"type": "session_ended", "reason": "trainer_lost"}])

    def test_a_phone_that_is_away_is_just_closed(self):
        self.phone.channel.readyState = "closed"
        async_to_sync(self.connections.close_session)(self.session.id)
        self.assertEqual(self.phone.channel.sent, [])
        self.assertTrue(self.phone.peer.closed)
