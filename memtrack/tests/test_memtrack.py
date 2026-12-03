"""Generator and report tests.  py -I -m unittest discover -s memtrack/tests  (C++ core: tests/build_tests.bat)"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import memtrack_gen  # noqa: E402
import memtrack_report  # noqa: E402

CFG = {"code": ["0x82000000", "0x83000000"], "trackers": [{
    "name": "heap", "env": "MEMTRACK", "skip": [["0x82100000", "0x82100100"]],
    "hooks": [{"func": "0x82200000", "kind": "malloc", "size": "r4", "tag": "r7"},
              {"func": "0x82200100", "kind": "free", "ptr": "r4"},
              {"func": "0x82200200", "kind": "realloc", "ptr": "r4", "size": "r5", "tag": 3}]}]}

LOG = """[boot] start
[memtrack] 20 s: live 100 MB peak 120 MB blocks 5000 | tags 2:60 7:40
[memtrack]   82300010 <- 82300100 <- 00000000 tag 2: live 60.0 MB peak 60.0 MB total 61.0 MB blocks 10
[memtrack] crossed 512 MB at 95 s: live 512 MB peak 512 MB blocks 9000 | tags 2:400 7:112
[memtrack]   82300010 <- 82300100 <- 00000000 tag 2: live 400.0 MB peak 400.0 MB total 401.0 MB blocks 90
[memtrack] + 82400020 <- 00000000 <- 00000000 tag 7: live 1.0 MB peak 9.0 MB total 900.0 MB blocks 3
[memtrack] 115 s: live 300 MB peak 512 MB blocks 8000 | tags 2:200 7:100
"""


class GenTests(unittest.TestCase):
    def test_hooks(self):
        text = memtrack_gen.generate(CFG)
        self.assertEqual(text.count("PPC_FUNC(sub_"), 3)
        self.assertIn('extern "C" PPC_FUNC(__imp__sub_82200000);', text)
        self.assertIn("const uint32_t size = ctx.r4.u32, tag = ctx.r7.u32;", text)
        self.assertIn("const uint32_t old = ctx.r4.u32, size = ctx.r5.u32, tag = 3u;", text)
        self.assertIn("o.skip = { { 0x82100000, 0x82100100 } };", text)
        self.assertIn('EnvOn("MEMTRACK")', text)

    def test_errors(self):
        bad = [
            {"kind": "malloc", "size": "r11"},            # not an argument register
            {"kind": "alloc", "size": "r4"},              # unknown kind
            {"kind": "free"},                             # missing ptr
        ]
        for h in bad:
            cfg = json.loads(json.dumps(CFG))
            cfg["trackers"][0]["hooks"] = [dict(h, func="0x82200000")]
            with self.assertRaises((ValueError, KeyError)):
                memtrack_gen.generate(cfg)
        cfg = json.loads(json.dumps(CFG))
        cfg["trackers"].append(dict(cfg["trackers"][0], name="other"))
        with self.assertRaises(ValueError):   # same function hooked twice
            memtrack_gen.generate(cfg)
        cfg = json.loads(json.dumps(CFG))
        cfg["trackers"][0]["hooks"][0]["func"] = "0x84000000"
        with self.assertRaises(ValueError):   # outside the code range
            memtrack_gen.generate(cfg)


class ReportTests(unittest.TestCase):
    def test_parse_and_pick(self):
        reports = memtrack_report.parse(LOG.splitlines(), "[memtrack]")
        self.assertEqual([r["s"] for r in reports], [20, 95, 115])
        r, why = memtrack_report.pick(reports, 512, None)
        self.assertEqual((r["s"], why), (95, "first report past 512 MB"))
        self.assertEqual(r["churn_chains"][0]["total"], 900.0)
        r, _ = memtrack_report.pick(reports, 1024, None)
        self.assertEqual(r["s"], 95)   # never past 1024: last report with chains
        r, _ = memtrack_report.pick(reports, 512, 50)
        self.assertEqual(r["s"], 20)

    def test_names(self):
        d = tempfile.mkdtemp()
        j, t = os.path.join(d, "n.json"), os.path.join(d, "n.txt")
        with open(j, "w") as f:
            json.dump({"names": {"82300000": {"name": "World::Load"}}}, f)
        with open(t, "w") as f:
            f.write("82400000 Texture::Stream\n")
        name = memtrack_report.namer(*memtrack_report.load_names([j, t]))
        self.assertEqual(name("82300010"), "82300010 World::Load+0x10")
        self.assertEqual(name("82400020"), "82400020 Texture::Stream+0x20")
        self.assertEqual(name("00000000"), "-")

    def test_cli(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "run.log")
        with open(p, "w") as f:
            f.write(LOG)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "memtrack_report.py"), p], capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("first report past 512 MB: 95 s", r.stdout)
        self.assertIn("<- crossed 512 MB", r.stdout)


if __name__ == "__main__":
    unittest.main()
