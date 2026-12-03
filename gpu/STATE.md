# gpu: state

Tool #7 (2026-12-03): xgpu.py fetch/texture/untile/pm4. 9 tests (tiling checked against Xenia formula).
2026-12-03: `chain` (xgpu/rtrace.py): resolve chains from [rtrace] logs + HTML page with resolve pictures; for
water/reflections. 10 tests on made-up logs. Real check: Blacklist 360 boot182 (231 frames) = 0 PROBLEMs after
handling partial-present draw numbering, MRT copies, column tiles, mip chains, pitch widths.

## Ideas
- Reflection pass finder: mirrored view matrix / flipped cull / clip planes per draw (needs those in the trace).
- Water constant diff: per-draw shader constants frame to frame (frozen time / scroll values).
- Mip levels, cube faces, 3D, packed mip tails in `texture`.
- More formats (5_6_5, 4_4_4_4, DXN, float).
- Register names beyond shader constants.
- Shader microcode disassembly.
