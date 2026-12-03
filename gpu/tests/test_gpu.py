"""GPU tool tests.  py -I -m unittest discover -s gpu/tests"""
import os
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xgpu import xenos  # noqa: E402


def xenia_tiled_offset(x, y, pitch, log2):
    """Byte offset per Xenia's documented row/column split (texture_address TiledOffset2DRow/Column), written
    independently of xenos.tiled_index to cross-check it."""
    pa = (pitch + 31) & ~31
    macro = ((y >> 5) * (pa >> 5)) << (log2 + 7)
    micro = ((y & 6) << 2) << log2
    row = macro + ((micro & ~0xF) << 1) + (micro & 0xF) + ((y & 8) << (3 + log2)) + ((y & 1) << 4)
    macro = (x >> 5) << (log2 + 7)
    micro = (x & 7) << log2
    off = row + macro + ((micro & ~0xF) << 1) + (micro & 0xF)
    return ((off & ~0x1FF) << 3) + ((off & 0x1C0) << 2) + (off & 0x3F) + ((y & 16) << 7) + \
        (((((y & 8) >> 2) + (x >> 3)) & 3) << 6)


def fetch(fmt, w, h, tiled=False, endian=2, pitch=None, swizzle=0b101_010_001_000, base=0x1000000, dim=1):
    d0 = 2 | ((((pitch or w) + 31) // 32) << 22) | (int(tiled) << 31)
    d1 = fmt | (endian << 6) | base
    d2 = (w - 1) | ((h - 1) << 13)
    d3 = swizzle << 1
    d5 = dim << 9
    return [d0, d1, d2, d3, 0, d5]


class TilingTests(unittest.TestCase):
    def test_matches_xenia_and_is_a_permutation(self):
        for log2 in range(5):
            for pitch in (32, 64, 96):
                seen = set()
                for y in range(64):
                    for x in range(pitch):
                        i = xenos.tiled_index(x, y, pitch, log2)
                        self.assertEqual(i << log2, xenia_tiled_offset(x, y, pitch, log2), (x, y, pitch, log2))
                        seen.add(i)
                self.assertEqual(len(seen), pitch * 64)   # no two elements share a slot (small formats may spread past
                # the 32x32 tile, so the highest index can exceed the element count)

    def test_untile_roundtrip(self):
        w, h, bpp = 64, 32, 4
        linear = bytes((i * 7) & 0xFF for i in range(w * h * bpp))
        tiled = bytearray(len(linear))
        for y in range(h):
            for x in range(w):
                i = xenos.tiled_index(x, y, w, 2) * bpp
                tiled[i:i + bpp] = linear[(y * w + x) * bpp:(y * w + x + 1) * bpp]
        self.assertEqual(xenos.untile(bytes(tiled), w, h, bpp), linear)


class FetchTests(unittest.TestCase):
    def test_fields(self):
        t = xenos.decode_fetch(fetch(18, 256, 128, tiled=True, base=0x0ABCD000))
        self.assertEqual((t["format_name"], t["width"], t["height"], t["tiled"]), ("k_DXT1", 256, 128, True))
        self.assertEqual((t["base"], t["endian"], t["pitch"], t["dimension"]), (0x0ABCD000, "8in32", 256, "2D"))
        self.assertEqual(t["swizzle"], "xyz1")
        self.assertNotIn("note", t)
        self.assertIn("not a texture", xenos.decode_fetch([3, 0, 0, 0, 0, 0]).get("note", ""))

    def test_formats_table(self):
        self.assertEqual(len(xenos.FORMATS), 64)
        for i, n in ((2, "k_8"), (6, "k_8_8_8_8"), (18, "k_DXT1"), (20, "k_DXT4_5"), (24, "k_16"), (36, "k_32_FLOAT"),
                     (38, "k_32_32_32_32_FLOAT"), (49, "k_DXN")):
            self.assertEqual(xenos.FORMATS[i], n)


class DecodeTests(unittest.TestCase):
    def test_8888_linear_big_endian(self):
        # One texel per dword, stored big-endian (endian 8in32): bytes A B G R in memory -> channels R G B A.
        t = xenos.decode_fetch(fetch(6, 2, 1, swizzle=0b011_010_001_000))
        data = bytes([0xFF, 0x30, 0x20, 0x10, 0x80, 0x03, 0x02, 0x01])
        self.assertEqual(xenos.decode(data, t), bytes([0x10, 0x20, 0x30, 0xFF, 0x01, 0x02, 0x03, 0x80]))

    def test_dxt1_block(self):
        # c0 = pure red 0xF800, c1 = pure blue 0x001F, all indices 0 -> red; endian none.
        t = xenos.decode_fetch(fetch(18, 4, 4, endian=0, swizzle=0b011_010_001_000))
        block = struct.pack("<HHI", 0xF800, 0x001F, 0)
        rgba = xenos.decode(block, t)
        self.assertEqual(rgba[:4], bytes([255, 0, 0, 255]))
        self.assertEqual(len(rgba), 64)

    def test_short_dump(self):
        t = xenos.decode_fetch(fetch(6, 64, 64, tiled=True))
        with self.assertRaises(ValueError):
            xenos.decode(b"\0" * 100, t)


class Pm4Tests(unittest.TestCase):
    def test_walk(self):
        d = [
            (0 << 30) | (1 << 16) | 0x4800, 0x11, 0x22,            # type 0: two writes to fetch constant 0
            (3 << 30) | (2 << 16) | (0x2D << 8), 0x00010006, 1, 2,   # SET_CONSTANT: fetch, index 6
            (3 << 30) | (2 << 16) | (0x22 << 8), 0, (3 << 16) | 4, 0x1F000000,   # DRAW_INDX, 3 indices, DMA
            0,                                                      # padding
            (3 << 30) | (5 << 16) | (0x10 << 8), 1,                 # NOP that runs past the end
        ]
        p = xenos.walk(d)
        self.assertEqual([x[0] for x in p], [0, 3, 7, 11, 12])
        self.assertIn("fetch constant 0.0 = 0x00000011", p[0][3])
        self.assertIn("2 fetch value(s) from fetch constant 1.0", p[1][3])
        self.assertIn("triangle list, 3 indices, DMA source, indices at 0x1F000000", p[2][3])
        self.assertIn("TRUNCATED", p[4][3])

    def test_cli(self):
        d = tempfile.mkdtemp()
        dump = os.path.join(d, "ring.bin")
        with open(dump, "wb") as f:
            f.write(struct.pack(">4I", (3 << 30) | (2 << 16) | (0x22 << 8), 0, (6 << 16) | 4 | (2 << 6), 0))
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "xgpu.py"), "pm4", dump], capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("6 indices, auto source", r.stdout)
        self.assertIn("1 packets, 1 draws", r.stdout)
        tex = os.path.join(d, "tex.bin")
        with open(tex, "wb") as f:
            f.write(struct.pack("<HHI", 0xF800, 0x001F, 0))
        dw = ["%08X" % v for v in fetch(18, 4, 4, endian=0)]
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "xgpu.py"), "texture", tex, "--fetch", *dw,
                            "--out", os.path.join(d, "t.bmp")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.getsize(os.path.join(d, "t.bmp")) == 54 + 64)


if __name__ == "__main__":
    unittest.main()
