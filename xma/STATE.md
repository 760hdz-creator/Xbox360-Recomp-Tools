# xma: state

Tool #8 (2026-12-03): xma_info.py packets/frames/scan; bench/xma_bench (frame vs packet decode, probe, WAV).
6 Python tests. Real check: 323 streams from one Conviction sound bank all decode, frame walk == FFmpeg parser,
Python and C++ frame counts agree.

Runtime changes made for it: XR_DUMP_XMA file path had no separator ("%s\loop": \l is not an escape in C, so
files landed next to the folder), fixed to "/"; ffmpeg_xma.cmake usable from other folders; scda_xma_quiet().

## Ideas
- XMA1 streams; multi-stream (more than 2 channels) files.
- Compare against a reference WAV (console capture).
