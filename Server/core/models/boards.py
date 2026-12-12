from cryptography.fernet import Fernet
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Board(models.Model):
    """A Pivot balance board. Added and set up in the mobile app; the board
    gateway (TCP + UDP) looks it up by its number when it connects.

    No stored online/in-session status: whether a board is connected only the
    gateway knows (in memory), and whether it is in use follows from a LIVE
    session on it."""

    # The board's number: device_id in HELLO and in every packet header (u32
    # on the wire). A random number from 1 to 2^32 - 1, picked by the server
    # when the board is added (BoardsService.create_board), together with the
    # token, and put on the board by the mobile app; never changes. Not
    # secret, the token protects the board. A bigint, because Postgres
    # integer is signed and can't hold the whole u32 range.
    id = models.PositiveBigIntegerField(
        primary_key=True, validators=[MinValueValidator(1), MaxValueValidator(2**32 - 1)]
    )
    # The board's token, encrypted (Fernet, with settings.BOARD_TOKEN_KEY).
    # Never read or set this directly: use the `token` property below, which
    # encrypts and decrypts. Not hashed: the gateway needs the token itself to
    # check the board's signatures. A 64-character token is about 185
    # characters encrypted.
    token_encrypted = models.CharField(max_length=255)
    # Where it is, e.g. "Studio A".
    studio = models.CharField(max_length=100)
    # The Wi-Fi network the mobile app set it up for (a network name is at
    # most 32 bytes). The board never reports it, only the app sets it.
    wifi = models.CharField(max_length=32, blank=True)
    # From HELLO, updated on every connect (u16, 0x0200 = 2.0); null until
    # the board has connected once.
    firmware_version = models.PositiveIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(2**16 - 1)]
    )
    # Set by the gateway on connect and disconnect (UTC); null if it has
    # never been online.
    last_online_at = models.DateTimeField(null=True, blank=True)
    # When the last calibration succeeded (UTC, from CALIBRATION_RESULT);
    # null until the first one. The board corrects its own roll and pitch
    # with the result, so the offsets it reports aren't kept.
    calibrated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    # The HMAC key the board signs HELLO, BATCH and bench LIVE packets with:
    # 64 hex characters (32 random bytes), made by BoardsService.create_board
    # and put on the board by the mobile app with the number. The gateway uses
    # it as its text (token.encode()), like the simulator. Stored only
    # encrypted (token_encrypted); reading it decrypts, setting it encrypts,
    # so Board(token=...) and Board.objects.create(token=...) work too.
    # Can't be used in filters. Reading raises cryptography's InvalidToken if
    # BOARD_TOKEN_KEY has changed since it was stored.
    @property
    def token(self) -> str:
        return Fernet(settings.BOARD_TOKEN_KEY).decrypt(self.token_encrypted.encode()).decode()

    @token.setter
    def token(self, value: str):
        self.token_encrypted = Fernet(settings.BOARD_TOKEN_KEY).encrypt(value.encode()).decode()

    def __str__(self):
        return f"Board {self.id}"
