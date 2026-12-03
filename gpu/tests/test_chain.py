"""Resolve-chain tests on made-up trace logs.  py -I -m unittest discover -s gpu/tests"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xgpu import rtrace  # noqa: E402


def draw(i, rt):
    return f"[rtrace] draw {i} vs aaaa ps bbbb rt {rt:08X}/00000000 blend 0"


def fetch(i, slot, addr, fmt=6, w=256, h=256, linked=True):
    rw, rh = (w, h) if linked else (0, 0)
    return (f"[rtrace] draw {i} slot {slot} fetch {addr:08X} fmt {fmt} {w}x{h}x1 dim 1 st 0 tiled 1 "
            f"resolve {rw}x{rh} fmt {fmt if linked else 0}")


def resolve(at, surf, dest, fmt=6, w=256, h=256, rect=None):
    x0, y0, x1, y1 = rect or (0, 0, w, h)
    return (f"[rtrace] resolve @draw {at} ctrl 00000004 src 00000000 surf {surf:08X} -> dest {dest:08X} fmt {fmt} "
            f"{w}x{h} rect {x0} {y0} {x1} {y1} info 00000302")


def present(g):
    return f"[rtrace] present #{g} guest frame {g}"


# A water frame: draws 0-1 render the mirrored scene into surface A, resolve copies it to 0x1000000,
# draw 2 (the water) reads it.
SURF_A, SURF_B = 0x13000100, 0x04000140
WATER = [present(1), draw(0, SURF_A), draw(1, SURF_A), resolve(2, SURF_A, 0x1000000), draw(2, SURF_B),
         fetch(2, 0, 0x1000000), present(2)]


def frame_of(lines):
    return rtrace.parse(lines)[0]


def flags(lines, kind="problems"):
    fr = rtrace.parse(lines)
    return [p for c in rtrace.chains(fr[0], fr[1] if len(fr) > 1 else None) for p in c[kind]]


class ChainTests(unittest.TestCase):
    def test_clean_chain(self):
        c = rtrace.chains(frame_of(WATER))[0]
        self.assertEqual(c["producers"], [0, 1])
        self.assertEqual([f["draw"] for f, _ in c["readers"]], [2])
        self.assertEqual(c["problems"] + c["checks"], [])

    def test_fetch_not_tied_to_resolve(self):
        lines = WATER[:5] + [fetch(2, 0, 0x1000000, linked=False), present(2)]
        self.assertTrue(any("did not tie" in p for p in flags(lines)))

    def test_wrong_format_and_size(self):
        lines = WATER[:5] + [fetch(2, 0, 0x1000000, fmt=26, w=128, h=128), present(2)]
        p = flags(lines)
        self.assertTrue(any("reads it as k_16_16_16_16" in x for x in p), p)
        self.assertTrue(any("128x128" in x for x in p), p)

    def test_reinterpretation_is_only_a_note(self):
        lines = WATER[:5] + [fetch(2, 0, 0x1000000, fmt=22), present(2)]   # k_24_8: same 4 bytes per texel
        self.assertEqual(flags(lines), [])
        self.assertTrue(any("reinterpretation" in n for n in flags(lines, "notes")))

    def test_pitch_width_is_not_a_size_mismatch(self):
        lines = [present(1), draw(0, SURF_A), resolve(1, SURF_A, 0x1000000, w=1216, h=720), draw(1, SURF_B),
                 fetch(1, 0, 0x1000000, w=1200, h=720), present(2)]
        self.assertEqual(flags(lines), [])

    def test_unread_and_overwritten(self):
        lines = [present(1), draw(0, SURF_A), resolve(1, SURF_A, 0x1000000), draw(1, SURF_A),
                 resolve(2, SURF_A, 0x1000000), draw(2, SURF_A), resolve(3, SURF_A, 0x2000000), draw(3, SURF_B),
                 fetch(3, 0, 0x1000000), present(2)]
        checks = flags(lines, "checks")
        self.assertTrue(any("#2 overwrites it" in c for c in checks), checks)
        self.assertFalse(any("most likely the image shown" in c for c in checks))
        self.assertTrue(any("most likely the image shown" in n for n in flags(lines, "notes")))

    def test_read_next_frame(self):
        lines = [present(1), draw(0, SURF_A), resolve(1, SURF_A, 0x1000000), draw(1, SURF_A),
                 resolve(2, SURF_A, 0x2000000),
                 present(2), draw(0, SURF_B), fetch(0, 0, 0x1000000), draw(1, SURF_A), resolve(2, SURF_A, 0x1000000)]
        notes = flags(lines, "notes")
        self.assertTrue(any("next frame" in n for n in notes), notes)

    def test_partial_presents_offset_resolve_draws(self):
        lines = [present(1), draw(0, SURF_A), draw(1, SURF_A), present(1), draw(2, SURF_A),
                 resolve(1, SURF_A, 0x1000000), draw(3, SURF_B), fetch(3, 0, 0x1000000)]
        f = frame_of(lines)
        self.assertEqual(f.resolves[0]["at"], 3)
        self.assertEqual(rtrace.chains(f)[0]["producers"], [0, 1, 2])

    def test_mips_and_screen_tiles(self):
        lines = [present(1), draw(0, SURF_A), resolve(1, SURF_A, 0x1000000, w=512, h=256),
                 draw(1, SURF_A), resolve(2, SURF_A, 0x1080000, w=256, h=128),
                 draw(2, SURF_A), resolve(3, SURF_A, 0x2000000, w=1216, h=720, rect=(0, 0, 640, 720)),
                 draw(3, SURF_A), resolve(4, SURF_A, 0x2014000, w=1216, h=720, rect=(0, 0, 560, 720)),
                 draw(4, SURF_B), fetch(4, 0, 0x1000000, w=512, h=256), fetch(4, 1, 0x2000000, w=1200, h=720)]
        f = frame_of(lines)
        self.assertEqual(f.resolves[1]["mip_of"], 1)
        self.assertEqual(f.resolves[3]["part_of"], 3)
        self.assertEqual(flags(lines) + flags(lines, "checks"), [])

    def test_trace_draw_and_cli(self):
        self.assertIn("resolve #1 (this frame)", "\n".join(rtrace.trace_draw(frame_of(WATER), 2)))
        d = tempfile.mkdtemp()
        log = os.path.join(d, "boot.log")
        pics = os.path.join(d, "res")
        os.makedirs(pics)
        open(os.path.join(pics, "p1_res_01_01000000_y0.bmp"), "wb").close()
        with open(log, "w", encoding="utf-8") as f:
            f.write("[xam] noise\n" + "\n".join(WATER) + "\n")
        page = os.path.join(d, "chain.html")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "xgpu.py"), "chain", log, "--html", page,
                            "--images", pics], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("resolve #1 after draw 1", r.stdout)
        with open(page, encoding="utf-8") as f:
            self.assertIn('src="res/p1_res_01_01000000_y0.bmp"', f.read())
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "xgpu.py"), "chain", log, "--frame", "9"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("guest frame 9 is not in the log", r.stderr)


if __name__ == "__main__":
    unittest.main()
