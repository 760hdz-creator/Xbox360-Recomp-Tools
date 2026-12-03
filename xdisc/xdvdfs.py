"""XDVDFS, the Xbox and Xbox 360 disc file system: read an image's file tree and file data.

The volume descriptor ("MICROSOFT*XBOX*MEDIA") sits in sector 32 of the game partition. Where that partition
starts depends on the disc layout: 0 in a trimmed xiso, 0x18300000 on XGD1 (original Xbox), 0xFD90000 on XGD2,
0x2080000 on XGD3. Directories are binary trees of entries: left/right child offsets (in 4-byte units), first
sector, size, attributes, name.
"""
import os
import struct

SECTOR = 2048
LAYOUTS = ((0, "xiso"), (0xFD90000, "XGD2"), (0x2080000, "XGD3"), (0x18300000, "XGD1"))
MAGIC = b"MICROSOFT*XBOX*MEDIA"
ATTR_DIRECTORY = 0x10


class Entry:
    __slots__ = ("path", "sector", "size", "is_dir")

    def __init__(self, path, sector, size, is_dir):
        self.path, self.sector, self.size, self.is_dir = path, sector, size, is_dir


def safe_name(name):
    """A single path component that cannot leave the output folder or be invalid on Windows."""
    return (bool(name) and name not in (".", "..") and not any(c in name for c in '\\/:*?"<>|')
            and all(32 <= ord(c) < 127 for c in name))


class Image:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        self.base = self.layout = None
        for base, name in LAYOUTS:
            self.f.seek(base + 32 * SECTOR)
            vd = self.f.read(28)
            if vd[:20] == MAGIC:
                self.base, self.layout = base, name
                root_sector, root_size = struct.unpack_from("<II", vd, 20)
                break
        if self.base is None:
            self.f.close()
            raise ValueError(f"{path}: no XDVDFS volume at the xiso, XGD1, XGD2 or XGD3 offsets")
        self.entries = self._walk(root_sector, root_size, "", 0)

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _walk(self, sector, size, prefix, depth):
        if depth > 64:
            raise ValueError(f"{self.path}: directories nested more than 64 deep")
        self.f.seek(self.base + sector * SECTOR)
        data = self.f.read(size)
        out, stack, seen = [], [0], set()
        while stack:
            off = stack.pop()
            if off in seen or off * 4 + 14 > len(data):
                continue
            seen.add(off)
            left, right, esec, esize, attr, nlen = struct.unpack_from("<HHIIBB", data, off * 4)
            if left == 0xFFFF and right == 0xFFFF and esec == 0xFFFFFFFF:
                continue   # sector padding
            name = data[off * 4 + 14:off * 4 + 14 + nlen].decode("latin-1")
            if not safe_name(name):
                raise ValueError(f"{self.path}: unsafe name in the file system: {name!r}")
            path = prefix + name
            if attr & ATTR_DIRECTORY:
                out.append(Entry(path, esec, esize, True))
                if esize:
                    out += self._walk(esec, esize, path + "/", depth + 1)
            else:
                out.append(Entry(path, esec, esize, False))
            for nxt in (left, right):
                if nxt not in (0, 0xFFFF):
                    stack.append(nxt)
        return out

    def files(self):
        return {e.path: e for e in self.entries if not e.is_dir}

    def chunks(self, entry, chunk=1 << 20):
        self.f.seek(self.base + entry.sector * SECTOR)
        left = entry.size
        while left:
            b = self.f.read(min(left, chunk))
            if not b:
                raise IOError(f"{self.path}: image ends inside {entry.path}")
            left -= len(b)
            yield b

    def extract(self, entry, dst):
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        with open(dst, "wb") as o:
            for b in self.chunks(entry):
                o.write(b)
