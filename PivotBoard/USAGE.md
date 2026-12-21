# PIVOT board: usage guide

This guide covers getting a PIVOT board running from scratch: getting the app, flashing the
firmware, connecting the board to Wi-Fi, and opening its web page. For how the system works inside,
see [docs/](docs/README.md).

**Contents**

1. [What you need](#1-what-you-need)
2. [Get the files](#2-get-the-files)
3. [Flash the board](#3-flash-the-board)
4. [Install the Android app](#4-install-the-android-app)
5. [Connect the board to Wi-Fi (bench)](#5-connect-the-board-to-wi-fi-bench)
6. [Open the board's web page](#6-open-the-boards-web-page)
7. [Reset the board for new Wi-Fi](#7-reset-the-board-for-new-wi-fi)
8. [Release build (full firmware)](#8-release-build-full-firmware)
9. [Troubleshooting](#9-troubleshooting)
10. [Quick reference](#10-quick-reference)

---

## 1. What you need

- The PIVOT board (ESP32 DevKit, `esp32dev`) and a **USB data cable** (not a charge-only one).
- An **Android phone** with Bluetooth. The app is Android only, and BLE doesn't work in an emulator.
- A **2.4 GHz Wi-Fi network** with a normal password (WPA2-Personal). For the bench, use the
  phone's hotspot.
  - **eduroam and other enterprise networks (username + password) do not work.** The board can't
    join WPA2-Enterprise networks.
  - 5 GHz-only networks don't work either. The ESP32 supports 2.4 GHz only.
- To flash from source: [VS Code](https://code.visualstudio.com/) with the
  [PlatformIO](https://platformio.org/install/ide?install=vscode) extension. Python is needed only
  to rebuild the web pages.
- On Windows you may need the USB-serial driver for your DevKit (CP210x or CH340) before the
  board shows up as a COM port.

## 2. Get the files

### Android app

The ready-to-install app is **[Mobile/PivotSetup-0.1.0.apk](Mobile/PivotSetup-0.1.0.apk)**
(Pivot Setup 0.1.0). It is also attached to the GitHub releases.

### Releases

Prebuilt files are attached to the GitHub releases:
**https://github.com/kikosolovic/pivot-board-firmware/releases**

Each release should include:

| File | What it is |
|---|---|
| `PivotSetup-0.1.0.apk` | The Android setup app ("Pivot Setup") |
| Firmware `.bin` files (bench and/or release) | If you'd rather not build the firmware yourself, see [3b](#3b-flash-prebuilt-bin-files-without-platformio) |

### From the source

```bash
git clone https://github.com/kikosolovic/pivot-board-firmware.git
```

- **APK:** a prebuilt one is in [Mobile/PivotSetup-0.1.0.apk](Mobile/PivotSetup-0.1.0.apk). A fresh
  release build of the app lands in
  `Mobile/android/app/build/outputs/apk/release/app-release.apk`. To build it yourself, see
  [Mobile/README.md](Mobile/README.md): `npx expo prebuild -p android`, then
  `cd android && ./gradlew assembleRelease`.
- **Firmware:** open the repository folder in VS Code with PlatformIO, then continue below.

## 3. Flash the board

The firmware comes in several builds, which PlatformIO calls environments:

| Environment | Use it for |
|---|---|
| **`bench`** | **Bench testing.** The release control core without the game server: one web page at `http://pivot.local` with actuator jog, homing, Follow load, sensor readings, graphs, load cell calibration and the session buttons. Nothing moves unless the page asks for it. |
| `release` | The full product: the same control core and page, plus the game-server link (sessions, disturbances, telemetry). |
| `debug` | `release` with more logging. |
| `sim` | `release` with simulated sensors and actuators. **Never on real hardware.** |

### 3a. With PlatformIO (recommended)

Plug the board in over USB, then in VS Code: open the PlatformIO sidebar, then
**PROJECT TASKS → env:bench**:

1. **Upload**: flashes the firmware.
2. **Upload Filesystem Image**: flashes the web page into the board's flash (LittleFS).
   **Don't skip this.** Without it the board shows a "page missing" notice instead of the page.
3. **Monitor** (optional): opens the serial log at 115200 baud, which helps when something goes wrong.

Or from a terminal in the project folder:

```bash
pio run -e bench -t upload
pio run -e bench -t uploadfs
pio device monitor
```

If the upload hangs at `Connecting....`, hold the board's **BOOT** button until it starts writing.

You only need **Upload Filesystem Image** again after you change a page in `web_src/`. Run
`python tools/gzip_web.py` first to regenerate `data/*.gz`. The bench and release builds share the
same `data/`, so switching between them only needs **Upload**.

### 3b. Flash prebuilt `.bin` files (without PlatformIO)

Use [esptool](https://docs.espressif.com/projects/esptool/) (`pip install esptool`) or Espressif's
web flasher. The partition table is `huge_app.csv`, so the offsets are:

| Offset | File |
|---|---|
| `0x1000` | `bootloader.bin` |
| `0x8000` | `partitions.bin` |
| `0xe000` | `boot_app0.bin` |
| `0x10000` | `firmware.bin` |
| `0x310000` | `littlefs.bin` (web pages) |

```bash
esptool.py --chip esp32 --port COM5 --baud 921600 write_flash \
  0x1000 bootloader.bin 0x8000 partitions.bin 0xe000 boot_app0.bin \
  0x10000 firmware.bin 0x310000 littlefs.bin
```

Replace `COM5` with your board's port. PlatformIO writes these files to `.pio/build/<env>/` when it
builds.

## 4. Install the Android app

1. Copy [Mobile/PivotSetup-0.1.0.apk](Mobile/PivotSetup-0.1.0.apk) to the phone, or download it from the
   release page on the phone.
2. Open it. Android will ask you to allow installing apps from that source (browser or file
   manager). Allow it, then install.
3. Open **Pivot Setup** and allow the Bluetooth (and on older Android, location) permissions.
   The app can't find the board without them.

## 5. Connect the board to Wi-Fi (bench)

### Set up the phone hotspot first

- Turn on the phone's **hotspot**. Set the band to **2.4 GHz**, which many phones call
  "2.4 GHz" or "extend compatibility" and turn off by default. Use WPA2 with a password.
- Note the hotspot name and password exactly, including capitals.
- The board doesn't need internet access, only the hotspot's local network.

### Provision with the app

A freshly flashed board has no Wi-Fi credentials, so it starts Bluetooth setup and advertises itself
as **`PIVOT_XXYYZZ`**, where the last six characters come from its MAC address.

1. **Board**: the app scans and lists `PIVOT_…` boards. Pick yours.
   If none shows up, see [Troubleshooting](#9-troubleshooting).
2. **Connect**: the setup code is **`pivot-pop`**, which is already filled in.
3. **Server**: the app requires these fields, but **the bench build ignores them**. Enter any
   valid placeholders, for example:

   | Field | Bench value |
   |---|---|
   | Device ID | `1` |
   | Device token | `bench` |
   | Server address | `192.168.1.1` |
   | Ports | leave `9000` / `9001` |

   For the release build, use the real values from the server; see [section 8](#8-release-build-full-firmware).
4. **Wi-Fi**: pick the phone's hotspot from the list (or type its name) and enter the password.
5. **Done**: the board has joined the hotspot. Bluetooth turns off and the web page starts a few
   seconds later.

The board remembers the network and reconnects by itself after every power-up.

## 6. Open the board's web page

The board's page is at **http://pivot.local**. Open it on any device connected to the **same
network** as the board. With a hotspot, that's the phone itself or a laptop connected to the
hotspot.

- `pivot.local` uses mDNS. Windows 10+, macOS, Linux and recent Android Chrome resolve it, but
  some phones don't. If it doesn't load, use the board's **IP address** instead:
  - In the phone's hotspot settings, look under **Connected devices**. The board appears as `pivot`
    or `esp32`.
  - Or read it from the serial monitor (`pio device monitor`). The board logs its IP when it joins.
- Use `http://`, not `https://`.
- Only one board per network can own the name `pivot.local`. With two boards, use IP addresses.

For what each card on the bench page does and the order to test things in (I2C scan, IMU signs,
load cell tare/scale, actuator identification, homing), see **[docs/bench_build.md](docs/bench_build.md)**.
Wiring is in [docs/hardware_bringup.md](docs/hardware_bringup.md).

> **Safety:** start with actuator power **off** and do the sensor checks first. When you power the
> actuators, use speed 20–30 %. Jogs and Follow load stop when you release / toggle off, leave the
> tab or press **Esc**.

## 7. Reset the board for new Wi-Fi

The board has no reset button for this. When you move it to a different network (a new hotspot,
different password, another phone), clear the stored Wi-Fi so the app can find it again:

### Three quick power cycles (release build only)

1. Unplug the board's power (USB or supply).
2. Power it on, then **within 10 seconds** power it off again.
3. Repeat. On the **3rd** power-on in a row, each within 10 s of the previous boot, the board
   erases its Wi-Fi credentials.
4. Leave it on. It starts Bluetooth setup as `PIVOT_XXYYZZ`. Provision it again as in
   [section 5](#5-connect-the-board-to-wi-fi-bench).

This works only in the **release** (and debug / sim) build: the bench build skips it, because every
flash or serial-monitor open is a power-on there. On a bench board, erase the flash or let it fall back
to Bluetooth (below). Pressing the **EN/RST** button or resetting it through the serial monitor
doesn't count. The serial log shows `3 quick power cycles: forgetting Wi-Fi` when it worked.

### The old network is gone

If the board can't reach its saved network for **3 minutes**, it reopens Bluetooth setup by itself
and keeps the old credentials. Give it 3 minutes after power-on, then scan in the app.
It reboots into Bluetooth setup for that; if nobody provisions it within 5 minutes, it reboots
normally and tries the old network again.

### Erase everything (last resort)

`pio run -e bench -t erase` wipes the whole flash: Wi-Fi, server settings, load cell and IMU
calibration. Afterwards, do **Upload** and **Upload Filesystem Image** again.

Only Wi-Fi is erased by the power-cycle reset. Server settings and calibration
(tare, scale, IMU level) stay on the board.

## 8. Release build (full firmware)

1. Flash with **env:release**: `pio run -e release -t upload`. Also run `-t uploadfs` if the board
   has never had the filesystem image.
2. Provision with the app as in section 5. On the **Server** screen, enter the board's real
   **device ID**, **device token** and the realtime **server address** (host or IP, no `http://`,
   no port), plus the UDP/TCP ports (default 9000/9001) from the server's device page.
   The server must be reachable from the board's Wi-Fi network.
3. The same page is at `http://pivot.local`, with a **Game server** panel (link state, TLS / plain
   TCP switch). The session buttons there override the server (**Server** gives control back).

Calibration saved from the bench page (**Save to board**) is read by the release build, so do the
bench calibration first.

Notes:
- OTA updates are **turned off** for now (`huge_app.csv`). Update the board over USB.
- Bluetooth is off while the board has working Wi-Fi, and never on while it is calibrating or in a
  session.

## 9. Troubleshooting

| Problem | Try this |
|---|---|
| Board doesn't appear in the app | Check that Bluetooth and the app's permissions are on. If the board already has Wi-Fi, it isn't advertising: do the [3-power-cycle reset](#7-reset-the-board-for-new-wi-fi). Move the phone close. Check the serial log. |
| "Wrong setup code" / connect fails | The code is `pivot-pop`. Close and reopen the app, power-cycle the board once, and try again. |
| Wi-Fi join fails | The network must be 2.4 GHz WPA2-Personal (not eduroam, not 5 GHz only). Check the password. Some hotspots isolate clients: turn that off if the option exists. |
| `pivot.local` doesn't load | Use the IP from the hotspot's connected devices or the serial log. Make sure your phone or laptop is on the same network. |
| Page says "page missing" | The filesystem image wasn't flashed: run **Upload Filesystem Image** (`-t uploadfs`). |
| Upload fails, no COM port | Use a data cable, install the CP210x/CH340 driver, close any open serial monitor, hold **BOOT** during upload. |
| Board keeps rebooting into Bluetooth | It can't reach its saved Wi-Fi. Turn the hotspot back on, or provision it with the new network. |
| I2C devices missing on the page | Check wiring against [docs/hardware_bringup.md](docs/hardware_bringup.md), then **Re-initialise sensors**. Expected scan: `bus: 70`, `ch0: 2A`, `ch1: 2A`, `ch2: 2A`, `ch3: 2A`, `ch4: 4A`. |

## 10. Quick reference

| | |
|---|---|
| Bluetooth name | `PIVOT_XXYYZZ` |
| Setup code (PoP) | `pivot-pop` |
| Web page | `http://pivot.local` (or the board's IP) |
| Wi-Fi | 2.4 GHz, WPA2-Personal; no eduroam |
| Wi-Fi reset | 3 power-ons, each within 10 s of the last |
| Bluetooth reopens by itself | after 3 min of failed Wi-Fi |
| Serial monitor | 115200 baud |
| Default server ports | UDP 9000, TCP 9001 |
| App | [Mobile/PivotSetup-0.1.0.apk](Mobile/PivotSetup-0.1.0.apk), or the GitHub release |
| Releases | https://github.com/kikosolovic/pivot-board-firmware/releases |
