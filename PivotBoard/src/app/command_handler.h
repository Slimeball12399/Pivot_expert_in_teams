// CMD parsing and dedupe by cmd_id: a resent id is answered from the table, not run twice.
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "app/events.h"
#include "build_config.h"

enum class CmdParse : uint8_t {
    kNew,
    kDuplicatePending,
    kDuplicateDone,
    kMalformed,
};

class CommandHandler {
public:
    CmdParse onFrame(const uint8_t* payload, size_t len, Command* cmd, bool* ok, uint8_t* reason);
    void recordResult(uint32_t cmd_id, bool ok, uint8_t reason);

private:
    struct Entry {
        uint32_t cmd_id;
        bool used;
        bool done;
        bool ok;
        uint8_t reason;
    };
    Entry* find(uint32_t cmd_id);

    Entry seen_[CMD_DEDUP_ENTRIES] = {};
    size_t next_ = 0U;
};
