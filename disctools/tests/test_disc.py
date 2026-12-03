"""Tests on synthetic images and packages: no game files needed.  py -I -m unittest discover -s tests"""
import os
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xdisc import merge, stfs, xdvdfs, xex  # noqa: E402

SECTOR = 2048


def xdvdfs_image(path, tree, base=0):
    """tree: {name: bytes | dict}. Writes an XDVDFS image (partition at base). Each directory is one sector, its
    entries chained through the 'right' pointer."""
    sectors = {}
    next_sector = [33]

    def alloc(n):
        s = next_sector[0]
        next_sector[0] += max(1, (n + SECTOR - 1) // SECTOR)
        return s

    def write_dir(d):
        sec = alloc(SECTOR)
        blob = bytearray()
        items = list(d.items())
        offs = []
        for name, _ in items:
            offs.append(len(blob) // 4)
            blob += b"\0" * ((14 + len(name) + 3) & ~3)
        for i, (name, v) in enumerate(items):
            if isinstance(v, dict):
                esec, esize, attr = write_dir(v), SECTOR, 0x10
            else:
                esec, esize, attr = alloc(len(v)), len(v), 0x20
                sectors[esec] = v
            right = offs[i + 1] if i + 1 < len(items) else 0
            struct.pack_into("<HHIIBB", blob, offs[i] * 4, 0, right, esec, esize, attr, len(name))
            blob[offs[i] * 4 + 14:offs[i] * 4 + 14 + len(name)] = name.encode("latin-1")
        sectors[sec] = bytes(blob).ljust(SECTOR, b"\xff")
        return sec

    root = write_dir(tree)
    size = base + next_sector[0] * SECTOR
    img = bytearray(size)
    vd = b"MICROSOFT*XBOX*MEDIA" + struct.pack("<II", root, SECTOR)
    img[base + 32 * SECTOR:base + 32 * SECTOR + len(vd)] = vd
    for s, data in sectors.items():
        img[base + s * SECTOR:base + s * SECTOR + len(data)] = data
    with open(path, "wb") as f:
        f.write(img)


def stfs_package(path, files, content_type=0xB0000, title_id=0x41560817, name="Test Update"):
    """files: [(path with '/', bytes)] -> a one-copy (0xB000 header) LIVE package with fewer than 0xAA blocks."""
    entries, blocks = [], []
    dirs = {}
    for p, data in files:
        parts = p.split("/")
        parent = -1
        for i in range(len(parts) - 1):
            key = "/".join(parts[:i + 1])
            if key not in dirs:
                dirs[key] = len(entries)
                entries.append((parts[i], parent, True, 0, 0, 0))
            parent = dirs[key]
        first = len(blocks) + 1   # block 0 holds the file table
        n = max(1, (len(data) + 0xFFF) // 0x1000)
        for i in range(n):
            blocks.append(data[i * 0x1000:(i + 1) * 0x1000].ljust(0x1000, b"\0"))
        entries.append((parts[-1], parent, False, len(data), first, n))
    table = bytearray(0x1000)
    for i, (nm, parent, is_dir, size, first, count) in enumerate(entries):
        r = 0x40 * i
        table[r:r + len(nm)] = nm.encode()
        table[r + 0x28] = len(nm) | (0x80 if is_dir else 0)
        table[r + 0x29:r + 0x2C] = count.to_bytes(3, "little")
        table[r + 0x2C:r + 0x2F] = count.to_bytes(3, "little")
        table[r + 0x2F:r + 0x32] = first.to_bytes(3, "little")
        struct.pack_into(">hI", table, r + 0x32, parent, size)
    data_blocks = [bytes(table)] + blocks
    h = bytearray(0xB000)
    h[:4] = b"LIVE"
    struct.pack_into(">II", h, 0x340, 0xAD0E, content_type)
    struct.pack_into(">I", h, 0x360, title_id)
    h[0x379], h[0x37B] = 0x24, 0
    h[0x37C:0x37E] = (1).to_bytes(2, "little")
    h[0x37E:0x381] = (0).to_bytes(3, "little")
    struct.pack_into(">I", h, 0x395, len(data_blocks))
    h[0x411:0x411 + 2 * len(name)] = name.encode("utf-16-be")
    l0 = bytearray(0x1000)
    # Next-block chain: within each file, block i -> i + 1; the last block of each file (and the table) ends it.
    b = 1
    nxt = {0: 0xFFFFFF}
    for _nm, _p, is_dir, _size, first, count in entries:
        if is_dir:
            continue
        for i in range(count):
            nxt[first + i] = first + i + 1 if i + 1 < count else 0xFFFFFF
    for blk, n in nxt.items():
        l0[blk * 0x18 + 0x15:blk * 0x18 + 0x18] = n.to_bytes(3, "big")
    with open(path, "wb") as f:
        f.write(h + l0 + b"".join(data_blocks))


class XdvdfsTests(unittest.TestCase):
    def test_tree_and_data_at_every_layout(self):
        tree = {"default.xex": b"XEX2" + b"x" * 5000, "Maps": {"a.map": b"A" * 10, "Sub": {"b.bin": b"B" * 3000}}}
        for base, name in xdvdfs.LAYOUTS:
            if base > 0x4000000:
                continue   # XGD1 partition starts 387 MB in; the other layouts cover the code path
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "disc.iso")
                xdvdfs_image(p, tree, base)
                with xdvdfs.Image(p) as im:
                    self.assertEqual(im.layout, name)
                    files = im.files()
                    self.assertEqual(sorted(files), ["Maps/Sub/b.bin", "Maps/a.map", "default.xex"])
                    self.assertEqual(b"".join(im.chunks(files["Maps/Sub/b.bin"])), b"B" * 3000)

    def test_unsafe_names_are_refused(self):
        for bad in ("..", "a:b", "x\\y"):
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "disc.iso")
                xdvdfs_image(p, {bad: b"evil"})
                with self.assertRaises(ValueError):
                    xdvdfs.Image(p)

    def test_not_a_disc(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"\0" * 0x20000)
        try:
            with self.assertRaises(ValueError):
                xdvdfs.Image(f.name)
        finally:
            os.unlink(f.name)


class StfsTests(unittest.TestCase):
    def test_files_directories_and_chains(self):
        big = bytes(range(256)) * 40   # 10240 bytes: three blocks
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "tu00000001_00000000")
            stfs_package(p, [("disc001/default.xexp", big), ("readme.txt", b"hello")])
            with stfs.Package(p) as pkg:
                self.assertEqual(pkg.magic, "LIVE")
                self.assertEqual(pkg.content_type, 0xB0000)
                self.assertEqual(pkg.title_id, 0x41560817)
                self.assertEqual(pkg.display_name, "Test Update")
                files = {e.path: e for e in pkg.entries}
                self.assertTrue(files["disc001"].is_dir)
                self.assertEqual(b"".join(pkg.chunks(files["disc001/default.xexp"])), big)
                self.assertEqual(b"".join(pkg.chunks(files["readme.txt"])), b"hello")
                cd = pkg.content_data("ABCD")
                self.assertEqual(len(cd), 0x134)
                self.assertEqual(struct.unpack_from(">II", cd), (1, 0xB0000))

    def test_backing_blocks_skip_hash_tables(self):
        p = stfs.Package.__new__(stfs.Package)
        p.shift = 0
        self.assertEqual(p._backing(0), 1)            # after the first level-0 table
        self.assertEqual(p._backing(0xA9), 0xAA)
        self.assertEqual(p._backing(0xAA), 0xAD)      # second level-0 table and the level-1 table
        self.assertEqual(p._l0_table(0xAA), 0xAC)     # the table just before block 0xAA
        p.shift = 1
        self.assertEqual(p._backing(0), 2)            # two copies of the first table

    def test_unsafe_names_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pkg")
            stfs_package(p, [("..", b"x")])
            with self.assertRaises(ValueError):
                stfs.Package(p)


class MergeTests(unittest.TestCase):
    def test_two_folders_with_a_layout_file(self):
        with tempfile.TemporaryDirectory() as d:
            d1, d2, out = (os.path.join(d, n) for n in ("disc1", "disc2", "game"))
            files1 = {"default.xex": b"same", "Maps/a.map": b"A", "only1.bin": b"1", "conf.ini": b"one",
                      "_dvd.layout": b"sku:x|count:2,2\r\nMaps/a.map,1\r\nonly1.bin,1\r\n_dvd.layout,0\r\n"}
            files2 = {"default.xex": b"same", "Maps/b.map": b"BB", "conf.ini": b"two",
                      "_dvd.layout": b"sku:x|count:2,3\r\nMaps/a.map,1\r\nMaps/b.map,2\r\n_dvd.layout,0\r\n"}
            for root, files in ((d1, files1), (d2, files2)):
                for rel, data in files.items():
                    os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
                    with open(os.path.join(root, rel), "wb") as f:
                        f.write(data)
            text = merge.run([d1, d2], out, layout="_dvd.layout")
            self.assertIn("CONFLICT conf.ini", text)
            self.assertIn("disc 2 adds 1 files", text)
            with open(os.path.join(out, "Maps", "b.map"), "rb") as f:
                self.assertEqual(f.read(), b"BB")
            with open(os.path.join(out, "conf.ini"), "rb") as f:
                self.assertEqual(f.read(), b"one")
            with open(os.path.join(d, "disc_merge_conflicts", "disc2", "conf.ini"), "rb") as f:
                self.assertEqual(f.read(), b"two")
            with open(os.path.join(out, "_dvd.layout"), "rb") as f:
                self.assertEqual(f.read(), b"sku:x|count:3,4\r\nMaps/a.map,1\r\nonly1.bin,1\r\nMaps/b.map,2\r\n"
                                           b"_dvd.layout,0\r\n")

    def test_layouts_of_different_skus_are_refused(self):
        with self.assertRaises(ValueError):
            merge.merge_layout(["sku:a|count:0,0\r\n", "sku:b|count:0,0\r\n"])


class XexTests(unittest.TestCase):
    def test_header_fields(self):
        b = bytearray(0x400)
        b[:4] = b"XEX2"
        opts = [(0x00010100, 0x82123456), (0x00040006, 0x100), (0x000005FF, 0x140)]
        struct.pack_into(">IIIII", b, 4, 1, 0x1000, 0, 0x200, len(opts))
        for i, (k, v) in enumerate(opts):
            struct.pack_into(">II", b, 24 + i * 8, k, v)
        struct.pack_into(">IIII", b, 0x100, 0xAABBCCDD, 0x00000305, 0x00000005, 0x41560817)
        b[0x112], b[0x113] = 1, 2
        struct.pack_into(">III", b, 0x140, 0x20, 0x00000305, 0x00000005)
        struct.pack_into(">I", b, 0x204, 0x10000)
        struct.pack_into(">II", b, 0x30C, 0x10000000, 0x82000000)
        struct.pack_into(">II", b, 0x380, 1, (16 << 4) | 1)
        x = xex.parse(bytes(b))
        self.assertEqual(x["entry_point"], 0x82123456)
        self.assertEqual((x["title_id"], x["version"], x["base_version"]), (0x41560817, "0.0.3.5", "0.0.0.5"))
        self.assertEqual((x["disc"], x["discs"]), (1, 2))
        self.assertEqual((x["patch_from"], x["patch_to"]), ("0.0.0.5", "0.0.3.5"))
        self.assertEqual(x["sections"], [("code", 0x82000000, 0x82010000)])

    def test_not_xex(self):
        with self.assertRaises(ValueError):
            xex.parse(b"MZ" + b"\0" * 100)


class CliTests(unittest.TestCase):
    def test_extract_stays_inside_out(self):
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, "disc.iso")
            xdvdfs_image(img, {"default.xex": b"x" * 10, "Maps": {"a.map": b"A"}})
            out = os.path.join(d, "out")
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "disc.py"), "iso", "extract", img, out],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.isfile(os.path.join(out, "Maps", "a.map")))


if __name__ == "__main__":
    unittest.main()
