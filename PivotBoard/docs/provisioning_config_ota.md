# Provisioning, configuration and OTA

## BLE provisioning (`src/net/ble_prov.*`)

Espressif's provisioning manager over BLE, security 1 (proof of possession). Arduino-ESP32 v3
(IDF 5.5) ships `network_prov_mgr_*`, the successor of `wifi_prov_mgr_*` with the same API and
protocol.

- **Service name:** `PIVOT_XXYYZZ` (last 3 bytes of the MAC).
- **PoP:** `BLE_PROV_POP` = `pivot-pop`, the same on every board.
- **Custom endpoint `pivot-config`:** JSON
  `{"device_id":1,"device_token":"…","server_host":"…","udp_port":9000,"tcp_port":9001}`, saved to
  NVS. Answers `{"ok":true}` or `{"ok":false,"err":"empty|json|fields"}`. The app must send it
  **before** the Wi-Fi credentials.

```mermaid
sequenceDiagram
    participant App as Mobile app
    participant P as network_prov_mgr (board)
    participant N as NVS
    App->>P: BLE connect, security 1 (PoP)
    App->>P: pivot-config JSON
    P->>N: saveCredentials()
    App->>P: Wi-Fi SSID + password
    P-->>App: Wi-Fi status
    Note over P: on success BLE stays up BLE_PROV_LINGER_MS (15 s) so the app can read the result,<br/>then stop + deinit with FREE_BTDM (BT memory back to the heap)
```

`btInUse()` is overridden to return true. Otherwise `initArduino()` releases the BT controller memory
at boot and BLE could never start.

The **bench build** uses the same provisioning, but only the Wi-Fi credentials count: the server
fields are stored and ignored.

When BLE is on (release): see the [BLE policy](state_machines.md#ble-policy-blepolicywantson).
In short: no credentials, Wi-Fi failing for 3 min (reboot into BLE), or the first 5 min of such a
provisioning boot. Never while CALIBRATING, PASSIVE or ACTIVE.

## Reset to unconfigured

- **Three quick power cycles** (release only): every power-on reset within 10 s of boot
  (`POWER_CYCLE_WINDOW_MS`) increments the NVS `boot_counter`. On the 3rd the Wi-Fi credentials
  are erased at boot, and BLE opens. Software resets and crashes don't count. The bench
  build skips it, because every USB flash or serial-monitor open looks like a power-on reset there.
  `PIVOT_POWER_CYCLE_RESET 0` turns it off in the release build too.
- **Wi-Fi failing for 3 min** reopens BLE and keeps the credentials.
- `pio run -t erase` wipes everything.

Only the Wi-Fi credentials are erased. `device_id`, the token, the server host and the calibration
stay.

## NVS (`src/storage/`, namespace `pivot`)

| Key | Type | Default | Written by |
|---|---|---|---|
| `schema_ver` | u16 | 1 | load / migration |
| `device_id` | u32 | 0 | BLE `pivot-config` |
| `device_token` | string ≤ 64 | "" | BLE `pivot-config`. HMAC key, never logged |
| `server_host` | string ≤ 64 | "" | BLE `pivot-config` |
| `udp_port` / `tcp_port` | u16 | 9000 / 9001 | BLE `pivot-config` |
| `lc_tare`, `lc_scale` | 4 × f32 blob | `DEFAULT_LC_TARE`, `DEFAULT_LC_SCALE` | page **Save to board**, a good server CALIBRATE |
| `lc_cal_v` | u8 | – | saved with tare / scale. A value other than `LC_CAL_VERSION` (4) means the defaults are used |
| `imu_off_roll` / `imu_off_pitch` | f32, deg | 0 | page **Set level here** only |
| `net_secure` | bool | true (`NET_SECURE_DEFAULT`) | page Game server: Use TLS / Use plain TCP |
| `ble_boot_min` / `wifi_fail_min` | u16 | 5 / 3 | nothing (defaults) |
| `web_debug` | bool | `PIVOT_WEB_DEBUG_FORCED` | nothing |
| `boot_counter` | u32 | 0 | power-cycle reset |
| *(Wi-Fi SSID / password)* | – | – | esp_wifi, outside this namespace |

`load()` runs once in `setup()`. Later reads get a mutex-protected copy. On a `schema_ver` mismatch
every non-credential key is removed and the defaults are used. The credentials are never wiped.

## OTA

Removed for now (`PIVOT_OTA 0`, `PIVOT_WEB_OTA 0`, no `ota` sources in any env). The partition table is
`huge_app.csv`: one 3 MB app slot, so there is nothing to update into. Updates go over USB. To bring
OTA back: a two-slot partition table (`min_spiffs.csv`), the OTA code and a flash over USB (a
partition table can't change through OTA).
