// One logging macro with levels. Never log the device token.
#pragma once

#include "build_config.h"

#define PIVOT_LVL_ERROR 1
#define PIVOT_LVL_WARN  2
#define PIVOT_LVL_INFO  3
#define PIVOT_LVL_DEBUG 4

#if defined(PIVOT_NATIVE)
#include <stdio.h>
#define PIVOT_LOG_IMPL(lvl, ch, tag, fmt, ...) \
    printf("[%c][%s] " fmt "\n", ch, tag, ##__VA_ARGS__)
#else
#include <esp32-hal-log.h>
#define PIVOT_LOG_IMPL(lvl, ch, tag, fmt, ...) \
    log_printf("[%6u][%c][%s] " fmt "\r\n", (unsigned)(esp_log_timestamp()), ch, tag, ##__VA_ARGS__)
#endif

#define PIVOT_LOG(lvl, ch, tag, fmt, ...)                          \
    do {                                                           \
        if ((lvl) <= PIVOT_LOG_LEVEL) {                            \
            PIVOT_LOG_IMPL(lvl, ch, tag, fmt, ##__VA_ARGS__);      \
        }                                                          \
    } while (0)

#define LOGE(tag, fmt, ...) PIVOT_LOG(PIVOT_LVL_ERROR, 'E', tag, fmt, ##__VA_ARGS__)
#define LOGW(tag, fmt, ...) PIVOT_LOG(PIVOT_LVL_WARN,  'W', tag, fmt, ##__VA_ARGS__)
#define LOGI(tag, fmt, ...) PIVOT_LOG(PIVOT_LVL_INFO,  'I', tag, fmt, ##__VA_ARGS__)
#define LOGD(tag, fmt, ...) PIVOT_LOG(PIVOT_LVL_DEBUG, 'D', tag, fmt, ##__VA_ARGS__)
