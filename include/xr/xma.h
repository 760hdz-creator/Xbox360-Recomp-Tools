// XAudio voice-set hooks for titles whose XAudio drives XMA contexts directly (src/xma.cpp).
// XAudio is linked into the title, not imported, so the game hooks its own XAudio functions and calls these.
// A voice set is {u32 count, u32 flags, entries (96 bytes: +0 48-byte context image, +64 hardware context,
// +80 u16 context index)}. Examples: examples/xma_blacklist.cpp (Blacklist), examples/xma_scda_xaudio.cpp
// (Double Agent).
#pragma once
#include <cstdint>

// Before XAudio first touches the XMA context array: allocates it.
void XmaEnsureArray();
// After XAudio's kick loop: enables every context of the set (opens a decoder for its channels and rate).
void XmaKickVoiceSet(uint32_t set);
// After XAudio's lock loop: disables them.
void XmaLockVoiceSet(uint32_t set);
