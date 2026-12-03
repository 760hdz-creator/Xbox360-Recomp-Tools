"""Stands in for a recompiled game in the tests: logs like one, dumps frames when asked, never exits by itself."""
import os
import struct
import sys
import time


def bmp(path, w, h, rgb):
    stride = (w * 3 + 3) & ~3
    row = bytes([rgb[2], rgb[1], rgb[0]]) * w + b"\0" * (stride - w * 3)
    pixels = row * h
    with open(path, "wb") as f:
        f.write(struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54))
        f.write(struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(pixels), 0, 0, 0, 0))
        f.write(pixels)


print("[boot] calling _xstart", flush=True)
profile = os.environ.get("LOCALAPPDATA", "")
if os.path.isfile(os.path.join(profile, "Game", "save.dat")):
    print("[content] save found", flush=True)
if os.environ.get("XR_AUTOPRESS"):
    print("[route] loaded " + os.environ["XR_AUTOPRESS"], flush=True)
if os.environ.get("FAKE_CRASH"):
    print("[fatal] exception 0xC0000005 at 0x82001234", flush=True)
color = tuple(int(c) for c in os.environ.get("FAKE_COLOR", "10,20,30").split(","))
for f in filter(None, os.environ.get("XR_DUMP_FRAME", "").split(",")):
    time.sleep(0.2)
    bmp(f"frame_{f}.bmp", 32, 16, color)
    print(f"[dump] frame {f}", flush=True)
if os.environ.get("FAKE_EXIT"):
    sys.exit(int(os.environ["FAKE_EXIT"]))
while True:
    time.sleep(1)
