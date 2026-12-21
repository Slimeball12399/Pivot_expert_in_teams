# PIVOT firmware: notes

The original spec is `include/PIVOT_FIRMWARE_SPEC.md`. The protocol now follows the networking
simulator (wire v2, [docs/protocol.md](docs/protocol.md)), not the spec. This file lists where the
code departs from the spec and what is still open.

## Departures from the spec

| # | Topic | What the code does | Why |
|---|---|---|---|
| 1 | Control rate | Everything runs at 100 Hz: sensors, AHRS, ADRC, actuators, samples. The AHRS (generated for 5 ms) is stepped with its period set to 10 ms | The BNO08x bus could not keep 200 Hz; the generated filter reads its period every step |
| 2 | Balance law | The platform tilts **toward** the CoP (gain × CoP, capped at the homed tilt), held by the ADRC. ACTIVE adds per-cell offsets × body weight to the loads first | Mechatronics hasn't delivered a load-based law; the ADRC takes a tilt setpoint |
| 3 | Wire format | v2 of the networking simulator: 28 B samples, STATE / NONCE / PING, TLS + AES-GCM LIVE or plain + HMAC | Matches the server that exists |
| 4 | Provisioning API | `network_prov_mgr_*` instead of `wifi_prov_mgr_*` | Arduino-ESP32 v3 / IDF 5.5 ships the successor, same protocol |
| 5 | Ring buffer | 1000 × 28 B (10 s), allocated once in 4 heap blocks after BLE frees its memory | A static array won't fit next to BLE + TLS on the classic ESP32 |
| 6 | Events | Sent once over TCP while registered, never resent | wire v2 has no event ACK |
| 7 | OTA | None. `huge_app.csv` has a single 3 MB app slot | Flash space; update over USB |
| 8 | FORGET_WIFI | Erases Wi-Fi credentials only; device id, token and server stay | They come back through the same BLE session anyway |

## Open items

- **E-stop is not read** (`pins::kEstop = -1`): it is only a switch in the actuator supply.
- **Safety thresholds** in `build_config.h` are placeholders.
- **ADRC tuning**: `ADRC_B0` = 20 is far above the real actuators; tune `b0`, `wc`, `wo` on the rig.
- BLE proof of possession is the constant `pivot-pop`. Make it per device (label or QR code).
- The page has no authentication.
- The host unit tests compile but have not run here (no host gcc). Run `pio test -e native` on a
  machine that has one.
