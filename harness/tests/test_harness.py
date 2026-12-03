"""Tests with a fake game (tests/fake_game.py): no real port needed.  py -I -m unittest discover -s tests"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xharness import config, images, route, runner  # noqa: E402

FAKE = os.path.join(ROOT, "tests", "fake_game.py")


def png(path, w, h, rgb):
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Project:
    def __init__(self, scenarios, **extra):
        self.dir = tempfile.mkdtemp()
        cfg = {"exe": sys.executable, "args": [FAKE], "profile_subdir": "Game", "scenarios": scenarios,
               "max_changed_pct": 1.0}
        cfg.update(extra)
        os.makedirs(os.path.join(self.dir, "saves", "slot1"))
        with open(os.path.join(self.dir, "saves", "slot1", "save.dat"), "w") as f:
            f.write("x")
        os.makedirs(os.path.join(self.dir, "routes"))
        with open(os.path.join(self.dir, "routes", "r.txt"), "w") as f:
            f.write("100:A, 200:START\nwait:log:[boot]\n10:LX=-0.5:30\n")
        self.path = os.path.join(self.dir, "harness.json")
        with open(self.path, "w") as f:
            json.dump(cfg, f)
        self.cfg = config.load(self.path)

    def run(self, name):
        return runner.run(self.cfg, name, log=lambda *_: None)


class RunTests(unittest.TestCase):
    def test_pass_stops_early_with_save_route_and_frames(self):
        p = Project({"boot": {"save": "slot1", "route": "r.txt", "timeout": 30, "dump_frames": [5, 9],
                              "expect": ["[content] save found", "re:\\[route\\] loaded @.*r\\.txt"]}})
        r = p.run("boot")
        self.assertTrue(r.ok, r.reasons)
        self.assertLess(r.seconds, 20)   # stopped when done, not at the timeout
        self.assertTrue(os.path.isfile(os.path.join(p.cfg.path("out/harness"), "boot", "frame_9.bmp")))

    def test_fatal_line_fails_at_once(self):
        p = Project({"crash": {"timeout": 30, "env": {"FAKE_CRASH": "1"}, "expect": ["never printed"]}})
        r = p.run("crash")
        self.assertFalse(r.ok)
        self.assertTrue(any("[fatal]" in why for why in r.reasons))
        self.assertLess(r.seconds, 20)

    def test_missing_line_fails_at_timeout(self):
        p = Project({"t": {"timeout": 2, "expect": ["never printed"]}})
        r = p.run("t")
        self.assertFalse(r.ok)
        self.assertIn("never logged: 'never printed'", r.reasons)

    def test_exit_before_frames_fails(self):
        p = Project({"e": {"timeout": 30, "env": {"FAKE_EXIT": "3"}, "expect": ["[boot]"]}})
        r = p.run("e")
        self.assertTrue(r.ok, r.reasons)   # no frames asked: exiting is fine
        self.assertEqual(r.exit_code, 3)

    def test_golden_compare_bless_and_regression(self):
        sc = {"f": {"timeout": 30, "dump_frames": [5], "compare": {"5": "f5.bmp"}}}
        p = Project(sc)
        r = p.run("f")
        self.assertFalse(r.ok)   # no golden yet
        self.assertTrue(any("no golden image" in why for why in r.reasons))
        runner.bless(p.cfg, "f")
        self.assertTrue(p.run("f").ok)
        p.cfg["scenarios"]["f"]["env"] = {"FAKE_COLOR": "200,20,30"}
        r = p.run("f")
        self.assertFalse(r.ok)
        self.assertEqual(r.frames["5"]["changed_pct"], 100.0)
        self.assertTrue(os.path.isfile(r.frames["5"]["diff"]))

    def test_unknown_scenario_key_is_an_error(self):
        with self.assertRaises(ValueError):
            Project({"x": {"timout": 5}})


class ImageTests(unittest.TestCase):
    def test_png_and_bmp_read_the_same(self):
        d = tempfile.mkdtemp()
        png(os.path.join(d, "a.png"), 7, 3, (1, 2, 250))
        images.write_bmp(os.path.join(d, "b.bmp"), images.Picture(7, 3, bytes((1, 2, 250)) * 21))
        a, b = images.read(os.path.join(d, "a.png")), images.read(os.path.join(d, "b.bmp"))
        self.assertEqual((a.width, a.height, a.rgb), (b.width, b.height, b.rgb))
        diff = images.compare(a, b)
        self.assertEqual((diff.changed, diff.max_delta), (0, 0))

    def test_threshold(self):
        a = images.Picture(2, 1, bytes([0, 0, 0, 100, 100, 100]))
        b = images.Picture(2, 1, bytes([10, 0, 0, 100, 100, 130]))
        d = images.compare(a, b, threshold=16)
        self.assertEqual(d.changed, 1)
        self.assertEqual(d.max_delta, 30)

    def test_size_mismatch(self):
        with self.assertRaises(ValueError):
            images.compare(images.Picture(1, 1, b"\0\0\0"), images.Picture(2, 1, b"\0" * 6))


class RouteTests(unittest.TestCase):
    def test_lint(self):
        problems, info = route.lint("100:A,120:START:10\nwait:log:[menu]\n5:LX=-1,6:LT=0.5\n# comment\n")
        self.assertEqual(problems, [])
        self.assertEqual((info["entries"], info["waits"]), (4, 1))
        problems, _ = route.lint("100:Q, 50:LX, 60:LT=-1, 70:A=1, wait:draws:0, junk")
        whys = [w for _, _, w in problems]
        self.assertEqual(len(problems), 6)
        self.assertIn("unknown button or axis Q", whys)


class CliTests(unittest.TestCase):
    def test_run_exit_code(self):
        p = Project({"ok": {"timeout": 20, "expect": ["[boot]"]}, "bad": {"timeout": 2, "expect": ["nope"]}})
        h = os.path.join(ROOT, "harness.py")
        r = subprocess.run([sys.executable, "-I", h, "--config", p.path, "run", "ok"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = subprocess.run([sys.executable, "-I", h, "--config", p.path, "run", "--all"], capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("1/2 scenarios passed", r.stdout)


if __name__ == "__main__":
    unittest.main()
