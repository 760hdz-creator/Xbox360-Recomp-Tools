"""xma_info tests on synthetic packets.  py -I -m unittest discover -s xma/tests
(The decoder bench is checked against real streams; see README.)"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import xma_info  # noqa: E402

PB = xma_info.PACKET_BITS


class Bits:
    def __init__(self, packets):
        self.buf = bytearray(packets * xma_info.PACKET)

    def put(self, pos, value, n):
        for i in range(n):
            if (value >> (n - 1 - i)) & 1:
                self.buf[(pos + i) >> 3] |= 0x80 >> ((pos + i) & 7)

    def header(self, p, frames, first_offset, skip=0):
        h = (frames << 26) | (first_offset << 11) | skip
        self.buf[p * 2048:p * 2048 + 4] = h.to_bytes(4, "big")


def stream(frame_lengths, packets):
    """Frames laid end to end across packets (headers skipped); headers filled in to match. Returns bytes."""
    b = Bits(packets)
    starts = {}
    p, o = 0, 32
    for n in frame_lengths:
        starts.setdefault(p, []).append(o)
        # write the 15-bit length, then filler, across packet boundaries
        for i in range(n):
            if o == PB:
                p, o = p + 1, 32
            if i < 15:
                b.put(p * PB + o, (n >> (14 - i)) & 1, 1)
            o += 1
    first_cont = {}
    # the first frame starting in each packet; a packet a frame runs into continues it first
    for q in range(packets):
        s = starts.get(q, [])
        b.header(q, len(s), (s[0] - 32) if s else 0x7FFF)
    # mark the end: all ones after the last frame (no further frame)
    if o + 15 <= PB:
        b.put(p * PB + o, 0x7FFF, 15)
    return bytes(b.buf), first_cont


class WalkTests(unittest.TestCase):
    def test_frames_across_packets(self):
        lengths = [3000, 5000, 9000, 7000, 2500]   # 26500 bits: one frame splits into packet 1
        data, _ = stream(lengths, 2)
        frames, problems, st = xma_info.walk_frames(data)
        self.assertEqual([n for _, n in frames], lengths)
        self.assertEqual(problems, [])
        self.assertEqual(st["split"], 1)

    def test_header_mismatch_is_reported(self):
        data, _ = stream([4000, 4000], 1)
        bad = bytearray(data)
        bad[0] = (5 << 2) | (bad[0] & 3)   # header now claims 5 frames
        _, problems, _ = xma_info.walk_frames(bytes(bad))
        self.assertTrue(any("header says 5" in p for p in problems))

    def test_cut_off_stream(self):
        data, _ = stream([10000, 10000], 2)
        _, problems, _ = xma_info.walk_frames(data[:2048])   # the frame that runs into packet 1 is gone
        self.assertTrue(any("runs past the end" in p for p in problems))

    def test_scan_finds_a_stream_at_any_16_byte_offset(self):
        data, _ = stream([3000] * 12, 3)
        blob = os.urandom(0x330) + data + os.urandom(0x200)
        runs = xma_info.scan(blob)
        self.assertIn((0x330, 3), runs)

    def test_dump_name(self):
        f = xma_info.dump_fields("out/loop_ctx3_1234_99999_2_1_ch2_44100.xma")
        self.assertEqual((f["context"], f["channels"], f["rate"], f["loop_start_bit"]), (3, 2, 44100, 1234))
        self.assertIsNone(xma_info.dump_fields("music.xma"))

    def test_cli(self):
        data, _ = stream([3000, 4000], 1)
        d = tempfile.mkdtemp()
        p = os.path.join(d, "s.xma")
        with open(p, "wb") as f:
            f.write(data)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "xma_info.py"), "frames", p], capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("2 frames", r.stdout)
        self.assertIn("no problems found", r.stdout)


if __name__ == "__main__":
    unittest.main()
