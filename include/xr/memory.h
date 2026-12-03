// Guest address space setup and the runtime log file.
#pragma once
#include <cstdint>
#include <string>

// Reserves the 4 GB guest space at g_base (physical memory mirrored at 0xA0000000 and 0xC0000000), traps the
// null page and fills the function table from PPCFuncMappings (unmapped slots log and exit). Call once, first.
bool XrInitGuestMemory();

// RuntimeLog also writes to this file (nullptr: stderr only).
void RuntimeLogOpen(const char* path);

// The 3 allocation tags with the most live bytes: " tag live/allocated/freed MB" (for a periodic [mem] line).
std::string GuestAllocTagReport();

// Title relaunch: every title heap back to empty (low, main, physical; the service heap stays), stack guard pages
// back to read/write, allocation records dropped. Call with all guest threads stopped, before reloading the image.
void XrResetGuestHeaps();
