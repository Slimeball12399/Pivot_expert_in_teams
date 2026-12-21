// Web server (bench and release): the page (LittleFS /bench.html.gz) and
//   GET  /api/b?s=<seq>                     status + graph samples newer than seq
//   POST /api/jog  t=0..4 v=-1..1 [p=] [g=]  hold-to-move, t=4 Follow load
//   POST /api/cmd  c=<name> [cell=] [kg=]    (also c=session, and c=secure in release)
#include <ESPAsyncWebServer.h>
#include <LittleFS.h>
#include <stdlib.h>
#include <string.h>

#include "bench/bench.h"
#include "build_config.h"
#include "storage/config_store.h"
#include "util/log.h"

namespace bench_web {
namespace {
constexpr const char* TAG = "bench_web";
constexpr size_t kJsonCap = 8192U;
AsyncWebServer* g_server = nullptr;
char* g_json = nullptr;

struct NamedCmd {
    const char* name;
    bench_io::Cmd cmd;
};
constexpr NamedCmd kCmds[] = {
    {"stop", bench_io::kCmdStop},           {"home", bench_io::kCmdHome},
    {"zero", bench_io::kCmdZero},           {"clear", bench_io::kCmdClearFault},
    {"tare", bench_io::kCmdTare},           {"scale_cell", bench_io::kCmdScaleCell},
    {"scale_total", bench_io::kCmdScaleTotal}, {"level", bench_io::kCmdLevel},
    {"save", bench_io::kCmdSave},           {"scan", bench_io::kCmdScanI2c},
    {"reinit", bench_io::kCmdReinit},       {"stall", bench_io::kCmdStallCheck},
    {"home_custom", bench_io::kCmdHomeCustom},
};

const char kNoPage[] =
    "<!doctype html><meta charset=utf-8><title>PIVOT</title>"
    "<h2>PIVOT firmware is running</h2><p>The page is not on the board yet: run "
    "<code>python tools/gzip_web.py</code> then <code>pio run -e release -t uploadfs</code> "
    "(or <code>-e bench</code>).</p>"
    "<p>Raw data: <a href=/api/b>/api/b</a></p>";

void onData(AsyncWebServerRequest* r) {
    uint32_t since = 0U;
    if (r->hasParam("s")) { since = static_cast<uint32_t>(strtoul(r->getParam("s")->value().c_str(), nullptr, 10)); }
    const size_t n = bench_io::json(g_json, kJsonCap, since);
    if (n == 0U) {
        r->send(500, "text/plain", "status too large");
        return;
    }
    // Sent straight from g_json (no String copy: TLS needs that heap). The page polls one
    // request at a time, so g_json is not rewritten while it is being sent.
    AsyncWebServerResponse* res = r->beginResponse(200, "application/json", reinterpret_cast<const uint8_t*>(g_json), n);
    res->addHeader("Cache-Control", "no-store");
    r->send(res);
}

void onJog(AsyncWebServerRequest* r) {
    if (r->hasParam("g", true)) { bench_io::setFollowGain(r->getParam("g", true)->value().toFloat()); }
    if (r->hasParam("g", true) && !r->hasParam("t", true)) {
        r->send(200, "text/plain", "ok");
        return;
    }
    if (!r->hasParam("t", true) || !r->hasParam("v", true)) {
        r->send(400, "text/plain", "need t and v");
        return;
    }
    const long t = r->getParam("t", true)->value().toInt();
    if ((t < 0) || (t > 4)) {
        r->send(400, "text/plain", "t must be 0..4");
        return;
    }
    const uint32_t press =
        r->hasParam("p", true) ? static_cast<uint32_t>(strtoul(r->getParam("p", true)->value().c_str(), nullptr, 10)) : 0U;
    bench_io::jog(static_cast<bench_io::JogTarget>(t), r->getParam("v", true)->value().toFloat(), press);
    r->send(200, "text/plain", "ok");
}

void onCmd(AsyncWebServerRequest* r) {
    if (!r->hasParam("c", true)) {
        r->send(400, "text/plain", "missing c");
        return;
    }
    const String name = r->getParam("c", true)->value();
    if (name == "session") {
        const String m = r->hasParam("m", true) ? r->getParam("m", true)->value() : String("server");
        const long l = r->hasParam("l", true) ? r->getParam("l", true)->value().toInt() : 0;
        bench_io::SessCtl ctl = bench_io::kSessServer;
        if (m == "off") {
            ctl = bench_io::kSessOff;
        } else if (m == "passive") {
            ctl = bench_io::kSessPassive;
        } else if (m == "active") {
            ctl = bench_io::kSessActive;
        } else if (m != "server") {
            r->send(400, "text/plain", "m: server | off | passive | active");
            return;
        }
        bench_io::setSession(ctl, static_cast<uint8_t>((l >= 1) && (l <= 5) ? l : 0));
        r->send(200, "text/plain", "ok");
        return;
    }
#if !PIVOT_BENCH
    if (name == "secure") {
        const bool on = r->hasParam("on", true) && (r->getParam("on", true)->value().toInt() != 0);
        config_store::saveNetSecure(on);
        r->send(200, "text/plain", "ok");
        return;
    }
#endif
    const int cell = r->hasParam("cell", true) ? static_cast<int>(r->getParam("cell", true)->value().toInt()) : 0;
    const float kg = r->hasParam("kg", true) ? r->getParam("kg", true)->value().toFloat() : 0.0F;
    for (const NamedCmd& c : kCmds) {
        if (name == c.name) {
            const bool ok = bench_io::command(c.cmd, cell, kg);
            r->send(ok ? 200 : 503, "text/plain", ok ? "ok" : "busy");
            return;
        }
    }
    r->send(400, "text/plain", "unknown command");
}
}

void begin() {
    if (g_server != nullptr) { return; }
    const bool fs = LittleFS.begin(false);
    if (!fs) { LOGW(TAG, "LittleFS mount failed: run `pio run -e bench -t uploadfs`"); }
    g_json = static_cast<char*>(malloc(kJsonCap));
    g_server = new AsyncWebServer(80);
    g_server->on("/", HTTP_GET, [](AsyncWebServerRequest* r) {
        if (LittleFS.exists("/bench.html.gz") || LittleFS.exists("/bench.html")) {
            r->send(LittleFS, "/bench.html", "text/html");
        } else {
            r->send(200, "text/html", kNoPage);
        }
    });
    g_server->on("/api/b", HTTP_GET, onData);
    g_server->on("/api/jog", HTTP_POST, onJog);
    g_server->on("/api/cmd", HTTP_POST, onCmd);
    g_server->onNotFound([](AsyncWebServerRequest* r) { r->redirect("/"); });
    g_server->begin();
    LOGI(TAG, "bench page on :80 (page %s)", fs ? "from LittleFS" : "MISSING");
}
}
