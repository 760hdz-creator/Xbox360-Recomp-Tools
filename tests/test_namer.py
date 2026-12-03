"""Tests on synthetic PowerPC code: no game files needed.  py -I -m unittest discover -s tests"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xnamer.features import extract, extract_all  # noqa: E402
from xnamer.hooks import emit, saved_lr_offset  # noqa: E402
from xnamer.image import Image  # noqa: E402
from xnamer.rules import apply_rules, load_rules, signature_names, wrappers  # noqa: E402
from xnamer.transfer import match  # noqa: E402

BASE = 0x82000000
BLR = 0x4E800020
NOP = 0x60000000


def b(src, dst, link=False):
    return 0x48000000 | ((dst - src) & 0x03FFFFFC) | (1 if link else 0)


def lis(rd, v):
    return (15 << 26) | (rd << 21) | (v & 0xFFFF)


def addi(rd, ra, v):
    return (14 << 26) | (rd << 21) | (ra << 16) | (v & 0xFFFF)


def ori(ra, rs, v):
    return (24 << 26) | (rs << 21) | (ra << 16) | (v & 0xFFFF)


def lwz(rd, ra, d):
    return (32 << 26) | (rd << 21) | (ra << 16) | (d & 0xFFFF)


def stw(rs, ra, d):
    return (36 << 26) | (rs << 21) | (ra << 16) | (d & 0xFFFF)


def stwu(rs, ra, d):
    return (37 << 26) | (rs << 21) | (ra << 16) | (d & 0xFFFF)


MFLR_R12 = 0x7D8802A6


class Title:
    """Builds an image + ppc_func_mapping.cpp: funcs is [(name or None, [words or callables(addr)])]."""

    def __init__(self, funcs, imports=(), helpers=(), data=b""):
        self.dir = tempfile.mkdtemp()
        words, mapping, addr = [], [], BASE
        self.addr = {}
        layout = [(n, None, w) for n, w in funcs]
        for imp in imports:
            layout.append((imp, "import", [NOP, NOP, NOP, BLR]))
        for h in helpers:
            layout.append((h, "helper", [BLR]))
        for name, kind, body in layout:
            self.addr[name] = addr
            addr += 4 * len(body)
        for name, kind, body in layout:
            a = self.addr[name]
            for i, w in enumerate(body):
                words.append(w(a + 4 * i, self.addr) if callable(w) else w)
            label = f"__imp__{name}" if kind == "import" else name if kind == "helper" else f"sub_{a:08X}"
            mapping.append(f"\t{{ 0x{a:08X}, {label} }},")
        blob = struct.pack(f">{len(words)}I", *words) + data
        self.data_base = BASE + 4 * len(words)
        self.image = os.path.join(self.dir, "default.img")
        self.mapping = os.path.join(self.dir, "ppc_func_mapping.cpp")
        with open(self.image, "wb") as f:
            f.write(blob)
        with open(self.mapping, "w") as f:
            f.write("PPCFuncMapping PPCFuncMappings[] = {\n" + "\n".join(mapping) + "\n};\n")

    def load(self):
        im = Image(self.image, self.mapping)
        return im, extract_all(im)


def call(name, link=True):
    return lambda a, m: b(a, m[name], link)


SWITCH = ("switch", [NOP] * 70 + [call("KeSetCurrentStackPointers", link=False)])
DELETE = ("delete", [MFLR_R12, call("MmDeleteKernelStack"), BLR])
VALLOC = ("valloc", [MFLR_R12, stw(12, 1, -8), stwu(1, 1, -96), NOP, call("NtAllocateVirtualMemory"), NOP, BLR])
XMA_ARRAY = ("xma_array", [lis(11, 0x7FEA), lwz(3, 11, 0x1800), BLR])
XMA_LOCK = ("xma_lock", [lis(11, 0x1FFA), ori(7, 11, 0x8690), NOP, BLR])  # register index of 0x7FEA1A40


class Features(unittest.TestCase):
    def test_imports_tail_and_mmio(self):
        t = Title([SWITCH, DELETE, XMA_ARRAY, XMA_LOCK], ["KeSetCurrentStackPointers", "MmDeleteKernelStack"])
        im, f = t.load()
        self.assertEqual(f[t.addr["switch"]].tail_import, "KeSetCurrentStackPointers")
        self.assertEqual(f[t.addr["delete"]].imports, ["MmDeleteKernelStack"])
        self.assertIsNone(f[t.addr["delete"]].tail_import)
        self.assertEqual(f[t.addr["xma_array"]].mmio, {0x7FEA1800})
        self.assertEqual(f[t.addr["xma_lock"]].mmio, {0x7FEA1A40})

    def test_import_thunks_are_not_functions(self):
        t = Title([DELETE], ["MmDeleteKernelStack"])
        _, f = t.load()
        self.assertEqual(list(f), [t.addr["delete"]])

    def test_hash_ignores_addresses_but_not_shape(self):
        one = Title([("f", [lis(3, 0x8200), addi(3, 3, 0x10), stw(4, 1, 0x50), BLR])])
        two = Title([("f", [lis(3, 0x8300), addi(3, 3, 0x40), stw(4, 1, 0x50), BLR])])
        three = Title([("f", [lis(3, 0x8200), addi(3, 3, 0x10), stw(4, 1, 0x54), BLR])])
        h = [extract(*(lambda im: (im, BASE))(Image(x.image, x.mapping))).hash for x in (one, two, three)]
        self.assertEqual(h[0], h[1])      # other addresses: same code
        self.assertNotEqual(h[0], h[2])   # other stack slot: other code


class Rules(unittest.TestCase):
    def setUp(self):
        self.t = Title([SWITCH, DELETE, VALLOC, XMA_ARRAY, XMA_LOCK],
                       ["KeSetCurrentStackPointers", "MmDeleteKernelStack", "NtAllocateVirtualMemory"])
        self.im, self.f = self.t.load()
        self.rules = load_rules()

    def test_each_rule_names_its_function(self):
        names, _ = apply_rules(self.f, self.rules)
        got = {e["name"]: a for a, e in names.items()}
        self.assertEqual(got["SwitchToFiber"], self.t.addr["switch"])
        self.assertEqual(got["DeleteFiber"], self.t.addr["delete"])
        self.assertEqual(got["VirtualAlloc"], self.t.addr["valloc"])
        self.assertEqual(got["XAudio_XmaGetContextArray"], self.t.addr["xma_array"])
        self.assertEqual(got["XAudio_XmaLockContexts"], self.t.addr["xma_lock"])

    def test_two_matches_name_nothing(self):
        t = Title([DELETE, ("delete2", [NOP, call("MmDeleteKernelStack"), BLR])], ["MmDeleteKernelStack"])
        _, f = t.load()
        names, report = apply_rules(f, self.rules)
        self.assertNotIn("DeleteFiber", [e["name"] for e in names.values()])
        self.assertIn(("DeleteFiber", 2), report)

    def test_wrappers_named_with_alias(self):
        t = Title([("w", [call("NtSetEvent"), BLR]), ("x", [call("NtClose"), BLR]), ("y", [call("NtClose"), BLR])],
                  ["NtSetEvent", "NtClose"])
        _, f = t.load()
        w = wrappers(f, self.rules["wrapper_aliases"])
        self.assertEqual(w[t.addr["w"]]["name"], "xapi_NtSetEvent")
        self.assertEqual(w[t.addr["w"]]["alias"], "SetEvent")
        self.assertEqual(len(w), 1)   # NtClose has two wrappers: neither is named

    def test_hooks_compute_alloc_tag_frame(self):
        self.assertEqual(saved_lr_offset(self.im, self.t.addr["valloc"]), 88)
        names, _ = apply_rules(self.f, self.rules)
        cpp = emit(names, self.f, self.im)
        site = self.t.addr["valloc"] + 16
        self.assertIn(f"ctx.lr) == 0x{site + 4:08X} ? GuestLoad32(ctx.r1.u32 + 88)", cpp)
        self.assertIn(f"PPC_FUNC(sub_{self.t.addr['switch']:08X}) {{ XrSwitchToFiber(ctx, base); }}", cpp)
        self.assertIn("const bool locks = !(GuestLoad32(set + 4) & 0x30000);", cpp)
        self.assertIn("    if (locks)\n        XmaLockVoiceSet(set);", cpp)


class Signatures(unittest.TestCase):
    BODY = [MFLR_R12, stw(12, 1, -8), stwu(1, 1, -96), lis(3, 0x8200), addi(3, 3, 0x10), NOP, BLR]

    def test_hash_is_stable(self):
        # signatures.json depends on this exact masking: change features.py and every signature stops matching.
        t = Title([("f", self.BODY)])
        _, f = t.load()
        self.assertEqual(f[t.addr["f"]].hash, "62c5943019151af6")

    def test_signature_names_only_a_unique_match(self):
        t = Title([("f", self.BODY)])
        _, f = t.load()
        sig = os.path.join(t.dir, "sigs.json")
        h = f[t.addr["f"]].hash
        with open(sig, "w") as fh:
            json.dump({"signatures": [{"name": "Thing", "hash": h, "size": 28, "confidence": "strong"}]}, fh)
        self.assertEqual(signature_names(f, sig)[t.addr["f"]]["name"], "Thing")
        t2 = Title([("f", self.BODY), ("g", self.BODY)])
        _, f2 = t2.load()
        self.assertEqual(signature_names(f2, sig), {})


class Transfer(unittest.TestCase):
    def test_identical_code_then_callees_by_position(self):
        # A and B share "outer" (identical) which calls "inner"; inner differs (different stack slot) so only the
        # call position pairs it.
        def title(slot):
            return Title([("outer", [NOP] * 8 + [call("inner"), call("leaf"), BLR]),
                          ("inner", [stw(3, 1, slot)] + [NOP] * 8 + [BLR]),
                          ("leaf", [NOP] * 10 + [BLR])])
        ta, tb = title(0x50), title(0x60)
        _, fa = ta.load()
        _, fb = tb.load()
        pairs = match(fa, fb)
        self.assertEqual(pairs[ta.addr["outer"]], (tb.addr["outer"], "hash"))
        self.assertEqual(pairs[ta.addr["inner"]], (tb.addr["inner"], "call"))
        self.assertNotIn(ta.addr["inner"], match(fa, fb, propagate=False))


def load_address(rd, value):
    """lis rd, hi; addi rd, rd, lo (addi sign-extends lo, so hi is rounded up when lo >= 0x8000)."""
    lo = value & 0xFFFF
    return [lis(rd, (value + 0x8000) >> 16), addi(rd, rd, lo - 0x10000 if lo & 0x8000 else lo)]


class Strings(unittest.TestCase):
    def test_rare_shared_strings_carry_the_name(self):
        from xnamer.strings import transfer
        text = b"\0\0\0\0FooLoadMap failed\0\0\0BarSave\0"   # strings sit after NUL padding, as in an image
        # Two 3-word functions; the data follows them, at BASE + 24.
        data = BASE + 24
        t = Title([("load", load_address(3, data + 4) + [BLR]), ("save", load_address(3, data + 24) + [BLR])], data=text)
        self.assertEqual(t.data_base, data)
        im, f = t.load()
        reference = {"functions": {
            "p1": {"name": "UGame::LoadMap", "strings": ["FooLoadMap failed"], "confidence": "strong"},
            "p2": {"name": "UGame::Save", "strings": ["BarSave"]}}}
        names, _ = transfer(im, f, reference)
        self.assertEqual(names[t.addr["load"]]["name"], "UGame::LoadMap")
        self.assertEqual(names[t.addr["load"]]["confidence"], "strong")
        self.assertEqual(names[t.addr["save"]]["name"], "UGame::Save")
        self.assertEqual(names[t.addr["save"]]["confidence"], "weak")   # no confidence in the reference


class Cli(unittest.TestCase):
    def test_scan_and_annotate(self):
        t = Title([SWITCH, DELETE], ["KeSetCurrentStackPointers", "MmDeleteKernelStack"])
        out = os.path.join(t.dir, "names.json")
        hooks = os.path.join(t.dir, "hooks.cpp")
        cli = os.path.join(ROOT, "namer.py")
        subprocess.run([sys.executable, "-I", cli, "scan", t.image, t.mapping, "--out", out, "--hooks", hooks],
                       check=True, capture_output=True)
        with open(out) as f:
            names = json.load(f)["names"]
        self.assertEqual(names[f"{t.addr['switch']:08X}"]["name"], "SwitchToFiber")
        r = subprocess.run([sys.executable, "-I", cli, "annotate", "--names", out],
                           input=f"pc sub_{t.addr['delete']:08X}\n", capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout, f"pc sub_{t.addr['delete']:08X}[DeleteFiber]\n")


if __name__ == "__main__":
    unittest.main()
