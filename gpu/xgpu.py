#!/usr/bin/env python3
"""Look inside Xbox 360 GPU (Xenos) data from a recomp port's dumps. Python 3.8+, standard library only.

    py -I xgpu.py fetch D0 D1 D2 D3 D4 D5
    py -I xgpu.py texture DUMP --fetch D0 D1 D2 D3 D4 D5 [--dump-base ADDR] [--out texture.bmp]
    py -I xgpu.py untile DUMP --width W --height H --bpp N [--pitch P] --out linear.bin
    py -I xgpu.py pm4 DUMP [--little-endian] [--start DWORD] [--count N]
    py -I xgpu.py chain LOG [--frame G] [--problems] [--draw N] [--html OUT.html [--images DIR]]

fetch    decode a texture fetch constant (the six dwords at registers 0x4800 + slot * 6, as a port's logs print
         them): format, size, address, tiling, endian, swizzle, mips.
texture  turn raw guest memory into a picture: DUMP holds memory starting at the texture's base address (or at
         --dump-base, then the texture is found inside it). Decodes k_8, k_8_8_8_8, DXT1, DXT2_3, DXT4_5.
untile   reorder a tiled surface's elements into plain rows, for any format.
chain    link render-to-texture steps in a per-draw trace log ([rtrace] lines): every resolve (EDRAM copied
         out to a texture), the draws that filled it, the draws that read it, and what looks broken: a fetch the
         port did not tie to the copy, wrong format or size, a copy nobody reads or that is overwritten first.
         This is how water, reflections, shadows and post effects are built. --draw N follows one draw back
         through the copies it reads. --html writes a page with each copy's picture (--images: a folder of
         per-resolve pictures, e.g. Blacklist 360's SCDA_DUMP_RESOLVES output).
pm4      list the command packets in a ring or indirect buffer dump: register writes (named for shader
         constants), draws, shader loads, indirect buffers. Guest memory is big-endian unless --little-endian.
"""
import argparse
import os
import pathlib
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xgpu import rtrace, xenos  # noqa: E402


def hexint(s):
    return int(s, 16) if not s.lower().startswith("0x") else int(s, 0)


def write_bmp(path, w, h, rgba):
    rows = []
    for y in range(h - 1, -1, -1):
        row = bytearray(rgba[y * w * 4:(y + 1) * w * 4])
        row[0::4], row[2::4] = row[2::4], row[0::4]   # RGBA -> BGRA
        rows.append(bytes(row))
    pixels = b"".join(rows)
    with open(path, "wb") as f:
        f.write(struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54))
        f.write(struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, len(pixels), 2835, 2835, 0, 0))
        f.write(pixels)


def cmd_fetch(a):
    print(xenos.fetch_text(xenos.decode_fetch([hexint(x) for x in a.dwords])))


def cmd_texture(a):
    t = xenos.decode_fetch([hexint(x) for x in a.fetch])
    with open(a.dump, "rb") as f:
        data = f.read()
    if a.dump_base is not None:
        off = t["base"] - (hexint(a.dump_base) & 0x1FFFFFFF)
        if off < 0 or off >= len(data):
            sys.exit(f"texture base 0x{t['base']:08X} is not inside the dump")
        data = data[off:]
    rgba = xenos.decode(data, t)
    out = a.out or os.path.splitext(a.dump)[0] + f"_{t['width']}x{t['height']}.bmp"
    write_bmp(out, t["width"], t["height"], rgba)
    print(f"{t['format_name']} {t['width']}x{t['height']} {'tiled' if t['tiled'] else 'linear'} -> {out}")


def cmd_untile(a):
    with open(a.dump, "rb") as f:
        data = f.read()
    pitch = a.pitch or a.width
    need = (max(xenos.tiled_index(x, y, pitch, xenos._log2(a.bpp)) for y in range(a.height)
                for x in (0, a.width - 1)) + 1) * a.bpp
    if len(data) < need:
        sys.exit(f"the dump has {len(data)} bytes; a {a.width}x{a.height} tiled surface needs at least {need}")
    with open(a.out, "wb") as f:
        f.write(xenos.untile(data, a.width, a.height, a.bpp, pitch))
    print(f"{a.width}x{a.height} x {a.bpp} bytes -> {a.out}")


def cmd_pm4(a):
    with open(a.dump, "rb") as f:
        data = f.read()
    n = len(data) // 4
    dwords = list(struct.unpack(f"{'<' if a.little_endian else '>'}{n}I", data[:n * 4]))
    end = n if a.count is None else min(n, a.start + a.count)
    packets = xenos.walk(dwords, a.start, end)
    draws = 0
    for i, h, _p, text in packets:
        print(f"{i:6}: {h:08X}  {text}")
        draws += text.startswith("type 3: DRAW_INDX")
    print(f"{len(packets)} packets, {draws} draws")


def cmd_chain(a):
    with open(a.log, encoding="utf-8", errors="replace") as f:
        frames = rtrace.parse(f)
    if not frames:
        raise ValueError("no [rtrace] present lines in the log (Blacklist 360: run with SCDA_TRACE_RESOLVE=<present>)")
    frame = rtrace.pick(frames, a.frame)
    if frame is None:
        raise ValueError(f"guest frame {a.frame} is not in the log; it has " +
                         ", ".join(str(f.guest) for f in frames[:20]) + (" ..." if len(frames) > 20 else ""))
    i = frames.index(frame)
    following = frames[i + 1] if i + 1 < len(frames) else None
    if a.draw is not None:
        print("\n".join(rtrace.trace_draw(frame, a.draw)))
    else:
        print("\n".join(rtrace.report(frame, a.problems, following)))
    if a.html:
        rel = ""
        if a.images:
            try:
                rel = os.path.relpath(a.images, os.path.dirname(os.path.abspath(a.html))).replace("\\", "/") + "/"
            except ValueError:   # another drive: link by absolute file URL
                rel = pathlib.Path(os.path.abspath(a.images)).as_uri() + "/"
        with open(a.html, "w", encoding="utf-8") as f:
            f.write(rtrace.html(frame, following, a.images, rel))
        print(f"wrote {a.html}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("fetch")
    p.add_argument("dwords", nargs=6)
    p.set_defaults(fn=cmd_fetch)
    p = sp.add_parser("texture")
    p.add_argument("dump")
    p.add_argument("--fetch", nargs=6, required=True)
    p.add_argument("--dump-base")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_texture)
    p = sp.add_parser("untile")
    p.add_argument("dump")
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)
    p.add_argument("--bpp", type=int, required=True, choices=(1, 2, 4, 8, 16))
    p.add_argument("--pitch", type=int)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_untile)
    p = sp.add_parser("pm4")
    p.add_argument("dump")
    p.add_argument("--little-endian", action="store_true")
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--count", type=int)
    p.set_defaults(fn=cmd_pm4)
    p = sp.add_parser("chain")
    p.add_argument("log")
    p.add_argument("--frame", type=int, help="guest frame number (default: the first traced)")
    p.add_argument("--problems", action="store_true", help="only resolves with something flagged")
    p.add_argument("--draw", type=int, help="follow this draw back through the copies it reads")
    p.add_argument("--html")
    p.add_argument("--images", help="folder of per-resolve pictures for --html")
    p.set_defaults(fn=cmd_chain)
    a = ap.parse_args()
    try:
        a.fn(a)
    except ValueError as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
