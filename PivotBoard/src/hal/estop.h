// E-stop input: the ISR latches a flag, the control task polls it (highest-priority fault).
#pragma once

namespace estop {
void begin();
bool active();
void clearLatch();
bool configured();
}
