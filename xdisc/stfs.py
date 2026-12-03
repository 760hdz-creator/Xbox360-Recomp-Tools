"""STFS packages (LIVE, PIRS, CON): title updates, downloadable content, saves. Read only.

Layout (as documented by Free60 and the open-source py360 / Velocity readers):
- header up to 0xA000 or 0xB000 bytes; the first hash table follows it;
- 4 KB blocks; every 0xAA data blocks are preceded by a level-0 hash table, every 0x70E4 by a level-1 table;
- a package whose header rounds to 0xB000 keeps one copy of each table; one that rounds to 0xA000 keeps two
  copies, and a flag says which copy is current (here: supported while the package needs only level 0, which is
  every save and most small packages; larger two-copy packages are refused rather than read wrong);
- each hash entry is 0x18 bytes: SHA-1 (0x14), status (0x14), next block of the file (0x15, 24-bit BE);
- the file table is 0x40-byte entries: name (0x28), flags (0x28: low 6 bits name length, 0x80 directory),
  block count (0x29, LE24), first block (0x2F, LE24), parent index (0x32, BE16, -1 = root), size (0x34, BE32).
"""
import os
import struct

BLOCK = 0x1000
PER_L0 = 0xAA
PER_L1 = 0x70E4
END = 0xFFFFFF

CONTENT_TYPES = {
    0x1: "saved game", 0x2: "marketplace content", 0x3: "publisher", 0x1000: "Xbox 360 title", 0x2000: "IPTV DVR",
    0x4000: "installed game", 0x5000: "Xbox original game", 0x7000: "game on demand", 0x9000: "avatar item",
    0x10000: "profile", 0x20000: "gamer picture", 0x30000: "theme", 0x40000: "cache file", 0x50000: "storage download",
    0x60000: "Xbox saved game", 0x70000: "Xbox download", 0x80000: "game demo", 0x90000: "video", 0xA0000: "game title",
    0xB0000: "title update", 0xC0000: "game trailer", 0xD0000: "arcade title", 0xE0000: "XNA", 0xF0000: "license store",
    0x100000: "movie", 0x200000: "TV", 0x300000: "music video", 0x400000: "game video", 0x500000: "podcast video",
    0x600000: "viral video", 0x2000000: "community game",
}


def be24(b, o):
    return (b[o] << 16) | (b[o + 1] << 8) | b[o + 2]


def le24(b, o):
    return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16)


class Entry:
    __slots__ = ("path", "size", "first_block", "block_count", "is_dir")

    def __init__(self, path, size, first_block, block_count, is_dir):
        self.path, self.size, self.first_block, self.block_count, self.is_dir = (path, size, first_block, block_count,
                                                                                 is_dir)


def safe_name(name):
    return (bool(name) and name not in (".", "..") and not any(c in name for c in '\\/:*?"<>|')
            and all(32 <= ord(c) < 127 for c in name))


class Package:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        try:
            self._open()
        except Exception:
            self.f.close()
            raise

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _open(self):
        h = self.f.read(0x971A)
        if len(h) < 0x971A or h[:4] not in (b"LIVE", b"PIRS", b"CON "):
            raise ValueError(f"{self.path}: not an STFS package (no LIVE, PIRS or CON magic)")
        self.magic = h[:4].decode().strip()
        self.header_size, self.content_type = struct.unpack_from(">II", h, 0x340)
        self.media_id = struct.unpack_from(">I", h, 0x354)[0]
        self.version, self.base_version, self.title_id = struct.unpack_from(">III", h, 0x358)
        self.display_name_raw = h[0x411:0x511]
        self.display_name = self.display_name_raw.decode("utf-16-be", "replace").split("\0")[0]
        self.title_name = h[0x1691:0x1791].decode("utf-16-be", "replace").split("\0")[0]
        if h[0x379] != 0x24:
            raise ValueError(f"{self.path}: not an STFS volume (descriptor size {h[0x379]:#x})")
        sep = h[0x37B]
        self.table_blocks = h[0x37C] | (h[0x37D] << 8)
        table_first = le24(h, 0x37E)
        self.allocated_blocks = struct.unpack_from(">I", h, 0x395)[0]
        self.first_table = (self.header_size + 0xFFF) & 0xFFFFF000
        self.shift = 0 if self.first_table == 0xB000 else 1
        if self.shift and self.allocated_blocks > PER_L0:
            raise ValueError(f"{self.path}: two-copy hash tables with more than {PER_L0} blocks are not supported")
        # Two-copy packages: the volume descriptor says which copy of the top (level-0) table is current.
        self.top_copy = BLOCK if self.shift and sep & 2 else 0
        self.entries = self._file_table(table_first)

    def _backing(self, block):
        """Data block number -> block number in the file, counting the hash tables before it."""
        n = ((block + PER_L0) // PER_L0 << self.shift) + block
        if block < PER_L0:
            return n
        if block < PER_L1:
            return n + ((block + PER_L1) // PER_L1 << self.shift)
        return (1 << self.shift) + n + ((block + PER_L1) // PER_L1 << self.shift)

    def _l0_table(self, block):
        if block < PER_L0:
            return 0
        step0 = 0xAB if self.shift == 0 else 0xAC
        n = (block // PER_L0) * step0 + ((block // PER_L1 + 1) << self.shift)
        return n if block // PER_L1 == 0 else n + (1 << self.shift)

    def _address(self, backing):
        return self.first_table + backing * BLOCK

    def _read_block(self, block):
        self.f.seek(self._address(self._backing(block)))
        b = self.f.read(BLOCK)
        if len(b) != BLOCK:
            raise IOError(f"{self.path}: block {block} is past the end of the file")
        return b

    def _next(self, block):
        off = self._address(self._l0_table(block)) + self.top_copy + (block % PER_L0) * 0x18 + 0x15
        self.f.seek(off)
        b = self.f.read(3)
        return be24(b, 0) if len(b) == 3 else END

    def _file_table(self, block):
        raw = []
        for _ in range(self.table_blocks):
            if block == END:
                break
            data = self._read_block(block)
            for i in range(0, BLOCK, 0x40):
                r = data[i:i + 0x40]
                flags = r[0x28]
                nlen = flags & 0x3F
                if not nlen:
                    continue
                name = r[:nlen].decode("latin-1")
                if not safe_name(name):
                    raise ValueError(f"{self.path}: unsafe file name in the package: {name!r}")
                parent = struct.unpack_from(">h", r, 0x32)[0]
                size = struct.unpack_from(">I", r, 0x34)[0]
                raw.append((name, parent, Entry("", size, le24(r, 0x2F), le24(r, 0x29), bool(flags & 0x80))))
            block = self._next(block)
        out = []
        for name, parent, e in raw:
            parts, p, guard = [name], parent, 0
            while 0 <= p < len(raw) and guard < 64:
                parts.append(raw[p][0])
                p, guard = raw[p][1], guard + 1
            if guard >= 64:
                raise ValueError(f"{self.path}: file table has a parent loop")
            e.path = "/".join(reversed(parts))
            out.append(e)
        return out

    def chunks(self, e):
        block, left = e.first_block, e.size
        for _ in range(e.block_count + 1):
            if not left:
                return
            if block == END:
                break
            b = self._read_block(block)
            take = min(left, BLOCK)
            yield b[:take]
            left -= take
            block = self._next(block)
        if left:
            raise IOError(f"{self.path}: block chain ends before {e.path} does")

    def extract(self, e, dst):
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        with open(dst, "wb") as o:
            for b in self.chunks(e):
                o.write(b)

    def content_data(self, file_name, device_id=1):
        """XCONTENT_DATA as XamContentCreateEnumerator returns it: device, type, display name, file name."""
        if len(file_name) > 42:
            raise ValueError("content file names are at most 42 characters")
        return (struct.pack(">II", device_id, self.content_type) + self.display_name_raw
                + file_name.encode("ascii").ljust(42, b"\0") + b"\0\0")
