// Control core and web page, shared by env:bench and env:release.
//   bench_io   core 1, 100 Hz: sensors, actuators, homing, Follow load, session
//   bench_net  core 0, bench build only: Wi-Fi + BLE, then the web server
//   bench_web  the page and its JSON API
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace bench {
void start(bool forget_wifi);
}

namespace bench_io {
// Jog targets: raw channels, tilt axes (mapped), or Follow load (v = speed cap).
enum JogTarget : uint8_t { kJogAct1 = 0, kJogAct2 = 1, kJogRoll = 2, kJogPitch = 3, kJogFollow = 4 };

enum Cmd : uint8_t {
    kCmdStop = 0,
    kCmdHome,
    kCmdZero,
    kCmdClearFault,
    kCmdTare,
    kCmdScaleCell,
    kCmdScaleTotal,
    kCmdLevel,
    kCmdSave,
    kCmdScanI2c,
    kCmdReinit,
    kCmdStallCheck,
    kCmdHomeCustom,
};

void start();
// v in [-1, 1], repeated within ACT_JOG_DEADMAN_MS. press: button-press id; late
// keep-alives of a released press are ignored.
void jog(JogTarget t, float v, uint32_t press);
void setFollowGain(float deg_per_mm);
enum SessCtl : uint8_t { kSessServer = 0, kSessOff, kSessPassive, kSessActive };
void setSession(SessCtl ctl, uint8_t level);
bool command(Cmd c, int arg_i = 0, float arg_f = 0.0F);
size_t json(char* buf, size_t cap, uint32_t since_seq);
}

namespace bench_web {
void begin();
}
