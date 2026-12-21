#include "app/command_handler.h"

#include "protocol/wire_format.h"
#include "telemetry/packet_codec.h"

CommandHandler::Entry* CommandHandler::find(uint32_t cmd_id) {
    for (Entry& e : seen_) {
        if (e.used && (e.cmd_id == cmd_id)) { return &e; }
    }
    return nullptr;
}

CmdParse CommandHandler::onFrame(const uint8_t* p, size_t len, Command* cmd, bool* ok, uint8_t* reason) {
    if (len < wire::kCmdHeadLen) { return CmdParse::kMalformed; }
    const uint32_t id = codec::getU32(p);
    if (const Entry* e = find(id)) {
        if (!e->done) { return CmdParse::kDuplicatePending; }
        *ok = e->ok;
        *reason = e->reason;
        return CmdParse::kDuplicateDone;
    }
    Entry& e = seen_[next_];
    next_ = (next_ + 1U) % CMD_DEDUP_ENTRIES;
    e = Entry{id, true, false, false, 0U};
    cmd->cmd_id = id;
    cmd->cmd = p[4];
    return CmdParse::kNew;
}

void CommandHandler::recordResult(uint32_t cmd_id, bool ok, uint8_t reason) {
    if (Entry* e = find(cmd_id)) {
        e->done = true;
        e->ok = ok;
        e->reason = reason;
    }
}
