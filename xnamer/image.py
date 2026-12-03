"""A recompiled Xbox 360 title as functions: the flat image plus XenonRecomp's function list.

The flat image is the decrypted, decompressed default.xex loaded at its base (0x82000000 for nearly every title).
XenonRecomp's generated/ppc_func_mapping.cpp lists every function start it recompiled ({ 0x8XXXXXXX, sub_8XXXXXXX })
and every import thunk ({ 0x8XXXXXXX, __imp__Name }), which is all this needs to know about the code layout.
"""
import re
import struct

MAPPING_LINE = re.compile(r"\{\s*0x([0-9A-Fa-f]{8}),\s*(\w+)\s*\}")
# Larger "functions" are almost always XenonRecomp merging data or a jump table into code; skip them.
MAX_FUNCTION_SIZE = 0x20000


class Image:
    def __init__(self, image_path, mapping_path, base=0x82000000):
        with open(image_path, "rb") as f:
            self.data = f.read()
        self.base = base
        self.imports = {}   # thunk address -> import name (NtAllocateVirtualMemory, ...)
        self.helpers = {}   # address -> compiler helper name (__savegprlr_14, ...)
        starts = set()
        with open(mapping_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = MAPPING_LINE.search(line)
                if not m:
                    continue
                addr, name = int(m.group(1), 16), m.group(2)
                if name.startswith("__imp__"):
                    self.imports[addr] = name[7:]
                elif not name.startswith("sub_"):
                    self.helpers[addr] = name
                starts.add(addr)
        self.starts = sorted(starts)
        if not self.starts:
            raise ValueError(f"no function starts in {mapping_path}")
        self._end = {}
        for i, s in enumerate(self.starts):
            nxt = self.starts[i + 1] if i + 1 < len(self.starts) else self.base + len(self.data)
            self._end[s] = min(nxt, self.base + len(self.data))

    def functions(self):
        """Start addresses of real functions (not import thunks or compiler helpers)."""
        for s in self.starts:
            if s in self.imports or s in self.helpers:
                continue
            if 0 < self._end[s] - s <= MAX_FUNCTION_SIZE:
                yield s

    def end(self, start):
        return self._end[start]

    def word(self, addr):
        o = addr - self.base
        if o < 0 or o + 4 > len(self.data):
            return None
        return struct.unpack_from(">I", self.data, o)[0]

    def cstring(self, addr, maxlen=512):
        """A printable NUL-terminated ASCII string at addr (at least 4 characters), else None."""
        o = addr - self.base
        if o < 0 or o >= len(self.data):
            return None
        end = self.data.find(b"\0", o, o + maxlen)
        if end <= o + 3:
            return None
        s = self.data[o:end]
        if any(c < 0x20 or c > 0x7E for c in s if c not in (9, 10, 13)):
            return None
        if o > 0 and self.data[o - 1] != 0 and not re.fullmatch(rb"[\w.]+", s):
            return None  # middle of a longer run that is not a merged tail
        return s.decode("ascii")
