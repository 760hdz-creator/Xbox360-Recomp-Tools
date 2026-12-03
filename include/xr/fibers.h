// Guest XAPI fibers on host fibers (src/fibers.cpp explains why recompiled code needs this).
// XAPI's SwitchToFiber is linked into the title, not imported, so the game routes its own copy here. With
// XenonRecomp, mark that function as replaced and define it in the game:
//   PPC_FUNC(sub_XXXXXXXX) { XrSwitchToFiber(ctx, base); }   // the title's SwitchToFiber
// The fiber struct layout used is XAPI's (lr +28, r1 +48, r14-r31 +152, cr +296, f14-f31 +424).
#pragma once
#include <cstdint>

struct PPCContext;
void XrSwitchToFiber(PPCContext& __restrict ctx, uint8_t* base);
