"""Merge the discs of a multi-disc game into one folder, so a port never needs a disc swap, and report what each
disc adds.

Each source is a disc image or an extracted folder. Paths are matched case-insensitively (the console's file
systems are). A path on several discs with the same size and SHA-1 is copied once. A path whose contents differ is
a conflict: the first disc's copy goes into the output, the others into <out>/../disc_merge_conflicts/discN/, and
the report lists it, because only the game can tell which one it wants.

Layout files: some engines keep their own table of the files on a disc (Ubisoft's Unreal titles: _dvd.layout).
A table listing only disc 1 makes every disc 2 file invisible to the game. With --layout NAME, NAME is merged
instead of being a conflict: disc 1's lines in order, then each later disc's lines for paths not already listed.
"""
import hashlib
import os

from .xdvdfs import Image


class Source:
    def __init__(self, path):
        self.path = path
        self.image = Image(path) if os.path.isfile(path) else None
        if self.image:
            self.entries = self.image.files()
            self.files = {p: e.size for p, e in self.entries.items()}
        else:
            self.files = {}
            for root, _dirs, names in os.walk(path):
                for nm in names:
                    full = os.path.join(root, nm)
                    self.files[os.path.relpath(full, path).replace(os.sep, "/")] = os.path.getsize(full)

    def chunks(self, rel):
        if self.image:
            yield from self.image.chunks(self.entries[rel])
            return
        with open(os.path.join(self.path, rel), "rb") as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    return
                yield b

    def read(self, rel):
        return b"".join(self.chunks(rel))

    def sha1(self, rel):
        h = hashlib.sha1()
        for b in self.chunks(rel):
            h.update(b)
        return h.hexdigest()

    def copy(self, rel, dst):
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        with open(dst, "wb") as o:
            for b in self.chunks(rel):
                o.write(b)


def merge_layout(texts):
    """Ubisoft _dvd.layout: 'sku:<sku>|count:<n>,<total bytes>' then 'path,size' lines (CRLF), ending with the
    uncounted '_dvd.layout,0'. Returns the merged text; the skus must match."""
    head0, merged, seen = None, [], set()
    for t in texts:
        lines = t.split("\r\n")
        head = lines[0]
        sku = head.split("|")[0]
        if head0 is None:
            head0 = sku
        elif sku != head0:
            raise ValueError(f"layout files are for different skus: {head0} and {sku}")
        for ln in lines[1:]:
            if not ln or ln.lower() == "_dvd.layout,0":
                continue
            path = ln.rsplit(",", 1)[0].lower()
            if path not in seen:
                seen.add(path)
                merged.append(ln)
    total = sum(int(ln.rsplit(",", 1)[1]) for ln in merged)
    return "\r\n".join([f"{head0}|count:{len(merged)},{total}"] + merged + ["_dvd.layout,0", ""])


def plan(sources, layout=None):
    """Which disc each output file comes from, plus conflicts. Returns (take, conflicts, report lines)."""
    take, conflicts, owner = {}, [], {}
    for i, s in enumerate(sources):
        for p in sorted(s.files):
            k = p.lower()
            if k not in owner:
                owner[k] = (i, p)
                take[p] = i
                continue
            j, p0 = owner[k]
            if layout and k == layout.lower():
                continue
            if s.files[p] == sources[j].files[p0] and s.sha1(p) == sources[j].sha1(p0):
                continue
            conflicts.append((p0, j, i, sources[j].files[p0], s.files[p]))
    rep = []
    for i, s in enumerate(sources):
        kind = "image" if s.image else "folder"
        extra = f" ({s.image.layout})" if s.image else ""
        rep.append(f"disc {i + 1}: {s.path} ({kind}{extra}), {len(s.files)} files, "
                   f"{sum(s.files.values()) / 2**30:.2f} GiB")
        added = [p for p, d in take.items() if d == i]
        if i:
            rep.append(f"disc {i + 1} adds {len(added)} files, {sum(s.files[p] for p in added) / 2**30:.2f} GiB")
        tops = sorted({p.split("/")[0] + ("/" if "/" in p else "") for p in s.files})
        rep.append(f"  top level: {', '.join(tops[:40])}{' ...' if len(tops) > 40 else ''}")
        xex = sorted(p for p in s.files if p.lower().endswith((".xex", ".xexp")))
        rep.append(f"  executables: {', '.join(xex) if xex else '(none)'}")
    rep.append(f"output: {len(take)} files; conflicts (same path, different data): {len(conflicts)}")
    for p, j, i, nj, ni in conflicts:
        rep.append(f"CONFLICT {p}: disc {j + 1} {nj} bytes, disc {i + 1} {ni} bytes")
    return take, conflicts, rep


def run(paths, out, layout=None, dry_run=False):
    sources = [Source(p) for p in paths]
    take, conflicts, rep = plan(sources, layout)
    text = "\n".join(rep)
    if dry_run:
        return text
    out = os.path.abspath(out)
    parent = os.path.dirname(out)
    os.makedirs(out, exist_ok=True)
    for p, i in take.items():
        sources[i].copy(p, os.path.join(out, p))
    for p0, _j, i, _nj, _ni in conflicts:
        p = next(q for q in sources[i].files if q.lower() == p0.lower())
        sources[i].copy(p, os.path.join(parent, "disc_merge_conflicts", f"disc{i + 1}", p))
    if layout:
        have = [(s, next((p for p in s.files if p.lower() == layout.lower()), None)) for s in sources]
        texts = [s.read(p).decode("ascii") for s, p in have if p]
        if len(texts) > 1:
            first = next(p for _s, p in have if p)
            with open(os.path.join(out, first), "wb") as f:
                f.write(merge_layout(texts).encode("ascii"))
            text += f"\nmerged {layout} from {len(texts)} discs"
    with open(os.path.join(parent, "disc_merge_report.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return text
