# Pivot Setup (Android)

A small React Native (Expo) app that provisions a PivotBoard over Bluetooth. It sends the board its
server settings and your Wi-Fi credentials, matching the firmware in `../src/net/ble_prov.cpp`.
Styled with the Pivot design system: navy / rose / paper, Futura-style headings, Heroicons.

## Flow

```mermaid
sequenceDiagram
    participant U as User
    participant A as Pivot Setup
    participant B as PivotBoard (network_prov_mgr, BLE, security 1)
    U->>A: open app
    A->>B: BLE scan for "PIVOT_*"
    U->>A: pick board, enter setup code (default "pivot-pop")
    A->>B: connect: security-1 session (PoP)
    U->>A: device ID, token, server host, ports
    A->>B: sendData("pivot-config", {"device_id",…})
    B-->>A: {"ok":true}
    A->>B: scanWifiList
    U->>A: pick network, password
    A->>B: provision(ssid, password)
    B-->>A: joined Wi-Fi (provisioning service stops)
    A->>U: "Your board is set up"
```

| Screen | Firmware side |
|---|---|
| **Board**: scan, list `PIVOT_XXYYZZ` | Service name = `PIVOT_` + last 3 MAC bytes |
| **Connect**: setup code | `BLE_PROV_POP` (`pivot-pop`), `NETWORK_PROV_SECURITY_1` |
| **Server**: device ID, token, host, UDP/TCP ports (9000/9001) | Custom endpoint `pivot-config`, JSON keys `device_id, device_token, server_host, udp_port, tcp_port`, reply `{"ok":true}` or `{"ok":false,"err":…}`. Saved to NVS |
| **Wi-Fi**: networks the board sees, or type a name | Standard `prov-scan` / `prov-config` endpoints |
| **Done**: summary | Board leaves setup mode, connects to the gateway |

The server settings are sent **before** Wi-Fi on purpose. The board stops its provisioning service
(and the custom endpoint with it) as soon as Wi-Fi provisioning succeeds.

## Run it

You need Node.js 22.13+, JDK 17, and the Android SDK (Android Studio), plus a real Android phone.
BLE does not work in the emulator, and the app can't run in Expo Go because it uses a native module.

```bash
cd Mobile
npm install
npx expo install --fix        # align package versions with Expo SDK 58
npx expo run:android          # generates android/, builds, installs on the USB-connected phone
```

`npm start` starts the dev server for later runs. For a standalone APK:
`npx expo prebuild -p android`, then `cd android && ./gradlew assembleRelease` (set up signing first).

## Structure

```
index.ts                 entry
app.json                 Expo config: Android only, BLE permissions, provisioning plugin (transport ble)
src/App.tsx              step machine: scan → connect → server → wifi → done
src/theme.ts             Pivot tokens (light + dark "Stage"), spacing, radius, type scale
src/components/ui.tsx    Button, Card (default / explain), TextField, Badge, ListItem, Notice, Screen + step pills
src/components/Icon.tsx  Heroicons outline subset (react-native-svg)
src/components/Logo.tsx  Pivot placeholder logo
src/lib/board.ts         firmware contract: prefix, PoP, endpoint, ports, limits, reply parsing
src/lib/validation.ts    form checks mirroring the firmware (token/host ≤ 64 B, ports, Wi-Fi rules)
src/lib/permissions.ts   Android 12+ BLUETOOTH_SCAN/CONNECT, ≤ 11 fine location
src/lib/provisioning.ts  wrapper over @orbital-systems/react-native-esp-idf-provisioning
src/screens/*            the five screens
```

## Notes and open points

- **Not built or run yet.** This PC has no Node.js or Android SDK. Run `npx tsc --noEmit` and the
  steps above on a machine that has them. Package versions follow Expo SDK 58 (RN 0.88);
  `npx expo install --fix` corrects any patch versions.
- **Protocol compatibility:** the firmware uses ESP-IDF `network_provisioning` (Arduino-ESP32 v3).
  Espressif changed its proto files in June 2024 to stay backward compatible with
  `wifi_provisioning`, which the Espressif Android library behind this app speaks. Confirm on real
  hardware.
- **`provision()` result:** the library may report a failed join either by rejecting or by resolving
  with a status string. `sendWifi()` treats both as failure.
- **Setup code** defaults to the firmware's shared `pivot-pop`. When the firmware moves to a
  per-device code (label or QR), only `DEFAULT_POP` and the hint text change.
- **Fonts:** Futura and Garet are licensed and not bundled, so Android falls back to the system
  sans. Add the font files and set `fonts` in `src/theme.ts`.
- **App icon:** none yet (Expo default). Use `pivot-mark.svg` from the design system as
  `assets/icon.png` and an adaptive icon, then reference them in `app.json`.
- **Commands from the phone** go through the server, never over BLE (firmware decision 17). This app
  only provisions.
