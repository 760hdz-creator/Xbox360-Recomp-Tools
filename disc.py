#!/usr/bin/env python3
"""Xbox360-Recomp-DiscTools: get a game's files out of its discs and packages for a recompilation port.

    py -I disc.py iso list    IMAGE [--all]
    py -I disc.py iso extract IMAGE OUT [--file PATH ...]
    py -I disc.py xex info    FILE.xex | IMAGE --file default.xex
    py -I disc.py stfs info   PACKAGE
    py -I disc.py stfs extract PACKAGE OUT [--content-header]
    py -I disc.py merge       DISC1 DISC2 [...] --out DIR [--layout _dvd.layout] [--dry-run]

IMAGE: an Xbox 360 or original Xbox disc image (XGD1/2/3 or trimmed xiso). PACKAGE: an STFS file (title update,
DLC, save: LIVE/PIRS/CON). DISC: an image or an already extracted folder. Decrypting default.xex and applying a
title update's .xexp is native/xex_dump (needs XenonRecomp's XenonUtils). Python 3.8+, standard library only.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xdisc import merge, stfs, xdvdfs, xex  # noqa: E402


def inside(root, rel):
    """Target path for rel under root; refuses anything that would land outside root."""
    root = os.path.abspath(root)
    dst = os.path.abspath(os.path.join(root, *rel.split("/")))
    if os.path.commonpath([root, dst]) != root:
        raise ValueError(f"entry escapes the output folder: {rel}")
    return dst


def cmd_iso_list(a):
    with xdvdfs.Image(a.image) as im:
        print(f"{a.image}: XDVDFS ({im.layout}, partition at 0x{im.base:X}), {len(im.entries)} entries")
        for e in sorted(im.entries, key=lambda e: e.path.lower()):
            top = e.path.count("/") == 0
            if a.all or top or e.path.lower().endswith((".xex", ".xexp")):
                print(f"{'D' if e.is_dir else 'F'} {'' if e.is_dir else e.size:>12}  {e.path}{'/' if e.is_dir else ''}")


def cmd_iso_extract(a):
    with xdvdfs.Image(a.image) as im:
        files = im.files()
        want = files.values()
        if a.file:
            lower = {p.lower(): e for p, e in files.items()}
            missing = [f for f in a.file if f.replace("\\", "/").lower() not in lower]
            if missing:
                sys.exit(f"not in the image: {', '.join(missing)}")
            want = [lower[f.replace("\\", "/").lower()] for f in a.file]
        n = total = 0
        for e in want:
            im.extract(e, inside(a.out, e.path))
            n, total = n + 1, total + e.size
        print(f"extracted {n} files, {total / 2**30:.2f} GiB -> {a.out}")


def cmd_xex_info(a):
    if a.file:
        with xdvdfs.Image(a.path) as im:
            lower = {p.lower(): e for p, e in im.files().items()}
            e = lower.get(a.file.lower())
            if not e:
                sys.exit(f"not in the image: {a.file}")
            data = b"".join(im.chunks(e))
    else:
        with open(a.path, "rb") as f:
            data = f.read()
    print(xex.report(xex.parse(data)))


def cmd_stfs_info(a):
    with stfs.Package(a.package) as p:
        kind = stfs.CONTENT_TYPES.get(p.content_type, "unknown")
        print(f"{p.magic} package: {kind} (0x{p.content_type:X}), title {p.title_id:08X} media {p.media_id:08X}")
        print(f"display name: {p.display_name}" + (f"; title: {p.title_name}" if p.title_name else ""))
        print(f"{len(p.entries)} entries, {p.allocated_blocks} blocks, hash tables "
              f"{'one copy' if p.shift == 0 else 'two copies'}")
        for e in p.entries:
            print(f"{'D' if e.is_dir else 'F'} {'' if e.is_dir else e.size:>12}  {e.path}")


def cmd_stfs_extract(a):
    with stfs.Package(a.package) as p:
        os.makedirs(a.out, exist_ok=True)
        for e in p.entries:
            dst = inside(a.out, e.path)
            if e.is_dir:
                os.makedirs(dst, exist_ok=True)
            else:
                p.extract(e, dst)
                print(f"{e.size:>12}  {e.path}")
        if a.content_header:
            # Next to the folder: <out>.header holds the XCONTENT_DATA a content enumerator returns for it.
            name = os.path.basename(os.path.abspath(a.out))
            with open(os.path.abspath(a.out) + ".header", "wb") as f:
                f.write(p.content_data(name))
            print(f"content header -> {os.path.abspath(a.out)}.header")


def cmd_merge(a):
    print(merge.run(a.discs, a.out, a.layout, a.dry_run))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    iso = sp.add_parser("iso", help="disc images").add_subparsers(dest="sub", required=True)
    p = iso.add_parser("list", help="top level and executables (--all: everything)")
    p.add_argument("image")
    p.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_iso_list)
    p = iso.add_parser("extract", help="extract every file, or --file ones")
    p.add_argument("image")
    p.add_argument("out")
    p.add_argument("--file", nargs="+")
    p.set_defaults(fn=cmd_iso_extract)

    x = sp.add_parser("xex", help="XEX headers").add_subparsers(dest="sub", required=True)
    p = x.add_parser("info", help="title, versions, imports, static libraries, sections")
    p.add_argument("path", help="an .xex, or a disc image with --file")
    p.add_argument("--file", help="read this file from the disc image (e.g. default.xex)")
    p.set_defaults(fn=cmd_xex_info)

    s = sp.add_parser("stfs", help="title updates, DLC, saves").add_subparsers(dest="sub", required=True)
    p = s.add_parser("info")
    p.add_argument("package")
    p.set_defaults(fn=cmd_stfs_info)
    p = s.add_parser("extract")
    p.add_argument("package")
    p.add_argument("out")
    p.add_argument("--content-header", action="store_true",
                   help="also write <out>.header (XCONTENT_DATA) for a runtime's content enumerator")
    p.set_defaults(fn=cmd_stfs_extract)

    p = sp.add_parser("merge", help="merge a multi-disc game into one folder")
    p.add_argument("discs", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--layout", help="engine file table to merge instead of treating as a conflict (_dvd.layout)")
    p.add_argument("--dry-run", action="store_true", help="report only")
    p.set_defaults(fn=cmd_merge)

    a = ap.parse_args()
    try:
        a.fn(a)
    except (ValueError, IOError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
