#!/usr/bin/env python3
"""Read Xbox 360 XMA audio data without a decoder: packets, frames, and where a stream breaks.

    py -I xma_info.py packets DUMP [--first N] [--count N]
    py -I xma_info.py frames DUMP [--start-bit B] [--verbose]
    py -I xma_info.py scan FILE [--min-packets 4]

XMA is cut into 2048-byte packets. Each packet starts with a 32-bit header: how many frames start in it (6 bits),
the bit offset of the first frame after the header (15 bits), 3 more bits, and a packet skip count (8 bits).
Frames run on from one packet into the next, and each frame starts with its own 15-bit length.

packets  one line per packet header.
frames   walks the frames the way Xbox360-Recomp-Tools/runtime does (src/xma_frames.h) and reports anything that
         would make a decoder stumble: header frame counts that don't match, frame lengths that are impossible,
         frames cut off at the end of the data. A runtime dump name (loop_ctxN_START_END_SUBEND_SUBSKIP_chC_RATE.xma)
         is decoded too.
scan     looks through any file (a sound bank, a package) for streams of packets whose frames add up exactly,
         at any 16-byte alignment, and prints where they are, so you can cut one out for the decoder bench
         (--extract DIR writes each one as a .xma file).
Python 3.8+, standard library only.
"""
import argparse
import os
import re
import sys

PACKET = 2048
PACKET_BITS = PACKET * 8
HEADER_BITS = 32
MAX_FRAME_BITS = 0x7FFF


def header(packet):
    h = int.from_bytes(packet[:4], "big")
    return {"frames": h >> 26, "first_bit": HEADER_BITS + ((h >> 11) & 0x7FFF), "meta": (h >> 8) & 7, "skip": h & 0xFF}


class Stream:
    def __init__(self, data):
        self.data = data
        self.packets = len(data) // PACKET

    def packet(self, n):
        return self.data[n * PACKET:(n + 1) * PACKET] if 0 <= n < self.packets else None

    def bit(self, pos):
        return (self.data[pos >> 3] >> (7 - (pos & 7))) & 1

    def read_frame(self, pos):
        """Same rules as xma::ReadFrame: returns (length in bits, next position); length 0 = no frame here
        (padding up to the packet end), -1 = runs past the data."""
        p, b = divmod(pos, PACKET_BITS)
        if p >= self.packets:
            return -1, pos
        if PACKET_BITS - b < 15:
            n = self.packet(p + 1)
            if n is None:
                return -1, pos
            if header(n)["first_bit"] == HEADER_BITS:
                return 0, (p + 1) * PACKET_BITS + HEADER_BITS

        def walk(q, o, count):
            v = 0
            for _ in range(count):
                if o == PACKET_BITS:
                    q += 1
                    if q >= self.packets:
                        return None, q, o
                    o = HEADER_BITS
                v = (v << 1) | self.bit(q * PACKET_BITS + o)
                o += 1
            return v, q, o

        length, _, _ = walk(p, b, 15)
        if length is None:
            return -1, pos
        if length == MAX_FRAME_BITS or length < 15:
            n = self.packet(p + 1)
            return 0, (p + 1) * PACKET_BITS + (header(n)["first_bit"] if n is not None else HEADER_BITS)
        q, o = p, b
        for _ in range(length):   # step over the frame bit by bit, skipping packet headers
            if o == PACKET_BITS:
                q += 1
                if q >= self.packets:
                    return -1, pos
                o = HEADER_BITS
            o += 1
        nxt = (q + 1) * PACKET_BITS + HEADER_BITS if o == PACKET_BITS else q * PACKET_BITS + o
        return length, nxt


def walk_frames(data, start=None):
    """Every frame from start (default: packet 0's first frame) -> (frames, problems, stats)."""
    s = Stream(data)
    frames, problems = [], []
    if not s.packets:
        return frames, ["no complete 2048-byte packet"], {"packets": 0}
    pos = start if start is not None else header(s.packet(0))["first_bit"]
    started = [0] * s.packets
    padding = 0
    while True:
        p = pos // PACKET_BITS
        if p >= s.packets:
            break
        if pos % PACKET_BITS < header(s.packet(p))["first_bit"] and pos % PACKET_BITS == HEADER_BITS:
            pos = p * PACKET_BITS + header(s.packet(p))["first_bit"]
        n, nxt = s.read_frame(pos)
        if n < 0:
            if p == s.packets - 1 and PACKET_BITS - pos % PACKET_BITS < 15:
                padding += 1   # fewer bits than a frame length left in the last packet: the stream's end
            else:
                problems.append(f"frame at bit {pos} (packet {p}) runs past the end of the data")
            break
        if n == 0:
            padding += 1
        else:
            started[p] += 1
            frames.append((pos, n))
        if nxt <= pos:
            problems.append(f"no progress at bit {pos}")
            break
        pos = nxt
    for i in range(s.packets):
        h = header(s.packet(i))
        if h["first_bit"] - HEADER_BITS == 0x7FFF:
            continue   # no frame starts in this packet
        if started[i] != h["frames"]:
            problems.append(f"packet {i}: header says {h['frames']} frames start here, the walk found {started[i]}")
    lengths = [n for _, n in frames]
    stats = {"packets": s.packets, "frames": len(frames), "padding": padding,
             "min_bits": min(lengths) if lengths else 0, "max_bits": max(lengths) if lengths else 0,
             "split": sum(1 for at, n in frames if (at % PACKET_BITS) + n > PACKET_BITS)}
    return frames, problems, stats


DUMP_NAME = re.compile(r"loop_ctx(\d+)_(\d+)_(\d+)_(\d+)_(\d+)_ch(\d)_(\d+)\.xma$")


def dump_fields(path):
    m = DUMP_NAME.search(path.replace("\\", "/"))
    if not m:
        return None
    k = ("context", "loop_start_bit", "loop_end_bit", "subframe_end", "subframe_skip", "channels", "rate")
    return dict(zip(k, (int(x) for x in m.groups())))


def _bits(data, pos, n):
    v = 0
    for i in range(n):
        v = (v << 1) | ((data[(pos + i) >> 3] >> (7 - ((pos + i) & 7))) & 1)
    return v


def packet_check(data, off):
    """Walks the frames that start in the packet at byte off. Returns how many bits of a frame that runs on into
    the next packet's data, or None when the frame lengths don't add up to the header's frame count."""
    if off + PACKET > len(data):
        return None
    h = header(data[off:off + 4])
    fb = h["first_bit"] - HEADER_BITS
    if fb == 0x7FFF:
        return None
    if h["frames"] == 0 or h["first_bit"] > PACKET_BITS - 15:
        return None
    pos, count = h["first_bit"], 0
    while pos + 15 <= PACKET_BITS:
        n = _bits(data, off * 8 + pos, 15)
        if n == MAX_FRAME_BITS:
            break
        if n < 15:
            return None
        count += 1
        if pos + n > PACKET_BITS:
            return pos + n - PACKET_BITS if count == h["frames"] else None
        pos += n
    return 0 if count == h["frames"] else None


def scan(data, min_packets=2, step=16):
    """Streams of packets whose frame lengths add up to their headers' counts, each packet's first-frame offset
    matching where the previous packet's last frame ends: [(byte offset, packets)]. Sound banks store streams at
    any 16-byte alignment, so every step bytes is tried."""
    runs = []
    off = 0
    while off + PACKET <= len(data):
        n, at = 0, off
        carry = packet_check(data, at)
        while carry is not None:
            n += 1
            at += PACKET
            if at + PACKET > len(data):
                break
            nxt = header(data[at:at + 4])
            if nxt["first_bit"] - HEADER_BITS != carry:
                break
            carry = packet_check(data, at)
        if n >= min_packets:
            runs.append((off, n))
            off += n * PACKET
        else:
            off += step
    return runs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("packets")
    p.add_argument("dump")
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--count", type=int, default=64)
    p = sp.add_parser("frames")
    p.add_argument("dump")
    p.add_argument("--start-bit", type=int)
    p.add_argument("--verbose", action="store_true")
    p = sp.add_parser("scan")
    p.add_argument("file")
    p.add_argument("--min-packets", type=int, default=2)
    p.add_argument("--extract")
    a = ap.parse_args()
    with open(getattr(a, "dump", None) or a.file, "rb") as f:
        data = f.read()
    if a.cmd == "packets":
        s = Stream(data)
        for i in range(a.first, min(s.packets, a.first + a.count)):
            h = header(s.packet(i))
            first = "none" if h["first_bit"] - HEADER_BITS == 0x7FFF else f"bit {h['first_bit']}"
            print(f"packet {i:5}: {h['frames']:2} frames start, first at {first}, skip {h['skip']}, meta {h['meta']}")
        if len(data) % PACKET:
            print(f"({len(data) % PACKET} bytes after the last whole packet)")
    elif a.cmd == "frames":
        fields = dump_fields(a.dump)
        if fields:
            print("runtime dump: " + ", ".join(f"{k} {v}" for k, v in fields.items()))
        frames, problems, st = walk_frames(data, a.start_bit)
        print(f"{st['packets']} packets, {st['frames']} frames ({st.get('split', 0)} split across packets), "
              f"{st.get('padding', 0)} padding stops, frame sizes {st.get('min_bits', 0)}-{st.get('max_bits', 0)} bits")
        if fields and st["frames"]:
            secs = st["frames"] * 512 / fields["rate"]
            print(f"about {secs:.2f} s of audio at {fields['rate']} Hz")
        if a.verbose:
            for at, n in frames:
                print(f"  bit {at:9} (packet {at // PACKET_BITS}, +{at % PACKET_BITS}): {n} bits")
        for pr in problems:
            print("PROBLEM " + pr)
        if not problems:
            print("no problems found")
        sys.exit(1 if problems else 0)
    else:
        runs = scan(data, a.min_packets)
        for off, n in runs:
            print(f"offset 0x{off:X}: {n} packets ({n * PACKET} bytes)")
            if a.extract:
                os.makedirs(a.extract, exist_ok=True)
                with open(os.path.join(a.extract, f"stream_{off:08X}.xma"), "wb") as f:
                    f.write(data[off:off + n * PACKET])
        print(f"{len(runs)} XMA runs")


if __name__ == "__main__":
    main()
