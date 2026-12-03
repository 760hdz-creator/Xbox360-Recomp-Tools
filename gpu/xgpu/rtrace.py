"""Render-to-texture chains from a port's per-draw trace log.

Water, reflections, shadows, glow and most post effects work the same way on the 360: draws render into EDRAM,
a resolve copies EDRAM out to a texture in memory, and later draws read that texture. This module reads a trace of
one frame and links every resolve to the draws that filled it and the draws that read it, then flags the links
that look broken.

Trace lines (Project Blacklist 360's runtime writes them with SCDA_TRACE_RESOLVE=<present>; any port can print
the same lines):

    [rtrace] present #<n> guest frame <g>
    [rtrace] draw <i> vs <hash> ps <hash> rt <surface>/<...> ...
    [rtrace] draw <i> slot <s> fetch <addr> fmt <f> <w>x<h>x<d> ... resolve <w>x<h> fmt <f>
    [rtrace] resolve @draw <i> ctrl <c> src <s> surf <surface> -> dest <addr> fmt <f> <w>x<h> rect ...

"resolve @draw i" means the copy happens after draws 0..i-1 of the frame. On a fetch line, "resolve 0x0" means
the port did not tie that fetch to any resolve it knows about.
"""
import re

from . import xenos

# Bytes per texel of the uncompressed formats a resolve can write.
BPP = {2: 1, 3: 2, 4: 2, 5: 2, 6: 4, 7: 4, 10: 2, 13: 4, 15: 2, 16: 4, 17: 4, 21: 8, 22: 4, 23: 4, 24: 2, 25: 4,
       26: 8, 27: 2, 28: 4, 29: 8, 30: 2, 31: 4, 32: 8, 33: 4, 34: 8, 35: 16, 36: 4, 37: 8, 38: 16, 62: 4, 63: 4}

R_PRESENT = re.compile(r"\[rtrace\] present #(\d+) guest frame (\d+)")
R_DRAW = re.compile(r"\[rtrace\] draw (\d+) vs (\S+) ps (\S+) rt ([0-9A-Fa-f]+)")
R_FETCH = re.compile(r"\[rtrace\] draw (\d+) slot (\d+) fetch ([0-9A-Fa-f]+) fmt (\d+) (\d+)x(\d+)x(\d+)"
                     r".*?resolve (\d+)x(\d+) fmt (\d+)")
R_RESOLVE = re.compile(r"\[rtrace\] resolve @draw (\d+) ctrl \S+ src \S+ surf ([0-9A-Fa-f]+) -> dest ([0-9A-Fa-f]+) "
                       r"fmt (\d+) (\d+)x(\d+) rect (-?\d+) (-?\d+) (-?\d+) (-?\d+)")


def _align(v, a):
    return (v + a - 1) // a * a


class Frame:
    def __init__(self, guest, present):
        self.guest, self.present = guest, present
        self.draws = {}      # index -> {"vs", "ps", "rt"}
        self.fetches = []    # {"draw", "slot", "addr", "fmt", "w", "h", "linked"}
        self.resolves = []   # {"n", "at", "surf", "dest", "fmt", "w", "h", "size", "rect", "mip_of", "part_of"}
        self.base = 0        # resolve "@draw" counts from the start of each partial present; draws do not


def parse(lines):
    """[rtrace] lines -> frames in log order, one per guest frame (partial presents merged)."""
    frames, cur = [], None
    for line in lines:
        if "[rtrace]" not in line:
            continue
        m = R_PRESENT.search(line)
        if m:
            g = int(m.group(2))
            if cur is None or cur.guest != g:
                cur = Frame(g, int(m.group(1)))
                frames.append(cur)
            cur.base = max(cur.draws) + 1 if cur.draws else 0
            continue
        if cur is None:
            continue
        m = R_FETCH.search(line)
        if m:
            cur.fetches.append({"draw": int(m.group(1)), "slot": int(m.group(2)), "addr": int(m.group(3), 16),
                                "fmt": int(m.group(4)), "w": int(m.group(5)), "h": int(m.group(6)),
                                "linked": int(m.group(8)) > 0 and int(m.group(9)) > 0})
            continue
        m = R_DRAW.search(line)
        if m:
            cur.draws[int(m.group(1))] = {"vs": m.group(2), "ps": m.group(3), "rt": int(m.group(4), 16)}
            continue
        m = R_RESOLVE.search(line)
        if m:
            fmt, w, h = int(m.group(4)), int(m.group(5)), int(m.group(6))
            cur.resolves.append({"n": len(cur.resolves) + 1, "at": cur.base + int(m.group(1)), "surf": int(m.group(2), 16),
                                 "dest": int(m.group(3), 16), "fmt": fmt, "w": w, "h": h,
                                 "size": _align(w, 32) * _align(h, 32) * BPP.get(fmt, 4), "mip_of": None,
                                 "rect": tuple(int(m.group(i)) for i in range(7, 11)), "part_of": None})
    for f in frames:
        _mark_tiles(f)
        _mark_mips(f)
    return frames


def _mark_tiles(frame):
    """A screen drawn in tiles (columns, for EDRAM size) is copied tile by tile into one texture: a copy landing
    inside an earlier copy's texture, same format and pitch, is another piece of that texture."""
    rs = frame.resolves
    for i, r in enumerate(rs):
        for h in rs[:i]:
            if h["part_of"] is None and h["fmt"] == r["fmt"] and h["w"] == r["w"] and h["h"] == r["h"] \
                    and h["dest"] < r["dest"] < h["dest"] + h["size"]:
                r["part_of"] = h["n"]
                break


def _mark_mips(frame):
    """Downsample chains (512x256, 256x128, ... each copied just past the one before) are the mip levels of one
    texture: draws read them through the first copy's address, so they count as read when it is."""
    rs = frame.resolves
    for i in range(1, len(rs)):
        r, h = rs[i], rs[i - 1]
        if r["part_of"]:
            continue
        if (h["fmt"] == r["fmt"] and r["w"] * r["h"] < h["w"] * h["h"] and h["w"] // 2 <= r["w"] <= h["w"]
                and h["h"] // 2 <= r["h"] <= h["h"] and 0 < r["dest"] - h["dest"] <= _align(h["size"], 0x1000)):
            r["mip_of"] = h["mip_of"] or h["n"]


def pick(frames, guest=None):
    """The frame asked for, else the first one (the trace starts at a present, so it is complete)."""
    if guest is None:
        return frames[0] if frames else None
    return next((f for f in frames if f.guest == guest), None)


def source_of(frame, fetch):
    """(resolve, how) for the copy this fetch reads, or (None, None). how: "this frame", or "an earlier frame" when
    the read comes before this frame's copy (so it sees the previous frame's). A read at a copy's exact address
    wins over one that only lands inside a copy's range; then the closest copy below the address."""
    hits = [r for r in frame.resolves if r["dest"] <= fetch["addr"] < r["dest"] + r["size"]]
    if not hits:
        return None, None
    top = max(r["dest"] for r in hits)
    hits = [r for r in hits if r["dest"] == top]
    before = [r for r in hits if r["at"] <= fetch["draw"]]
    return (before[-1], "this frame") if before else (hits[0], "an earlier frame")


def _same_size(f, r):
    """The resolve's width is the surface pitch (a multiple of 32); the fetch may use the visible width."""
    return f["h"] == r["h"] and (f["w"] == r["w"] or _align(f["w"], 32) == r["w"])


def chains(frame, following=None):
    """Per resolve: producers (draws into its surface since the previous resolve of that surface), readers
    (fetches that land inside its copy), and problems. following (the next frame) tells copies read a frame
    later apart from copies nobody reads."""
    out = []
    prev_at = {}   # surface -> (at of its latest resolve, at of the one before it)
    for r in frame.resolves:
        last, before = prev_at.get(r["surf"], (0, 0))
        start = before if last == r["at"] else last   # several copies at one point (MRT) share the same draws
        prev_at[r["surf"]] = (r["at"], start)
        producers = [i for i, d in frame.draws.items() if start <= i < r["at"] and d["rt"] == r["surf"]]
        out.append({"resolve": r, "producers": sorted(producers), "readers": [], "problems": [], "checks": []})
    by_n = {c["resolve"]["n"]: c for c in out}
    for f in frame.fetches:
        r, how = source_of(frame, f)
        if r is None:
            continue
        c = by_n[r["n"]]
        c["readers"].append((f, how))
    for c in out:
        r = c["resolve"]
        if not c["producers"]:
            c["checks"].append("nothing drew into its surface before the copy (copies a clear or old contents)")
        c["notes"] = []
        if r["part_of"]:
            head = by_n[r["part_of"]]
            c["notes"].append(f"another screen tile of resolve #{r['part_of']}'s texture"
                              + (", which is read" if head["readers"] else ""))
            if not head["readers"]:
                c["checks"].append(f"no draw reads it or resolve #{r['part_of']}")
        elif r["mip_of"]:
            head = by_n[r["mip_of"]]
            c["notes"].append(f"mip level of resolve #{r['mip_of']}" + (", which is read" if head["readers"] else ""))
            if not head["readers"]:
                c["checks"].append(f"no draw in this frame reads it or resolve #{r['mip_of']}")
        elif not c["readers"]:
            later = [x for x in frame.resolves if x["n"] > r["n"] and x["dest"] == r["dest"]]
            nxt = following and any(source_of(following, f)[1] == "an earlier frame"
                                    and source_of(following, f)[0]["dest"] == r["dest"] for f in following.fetches)
            if nxt:
                c["notes"].append("read in the next frame (a copy kept for one frame, e.g. last frame's image)")
            elif later:
                c["checks"].append(f"resolve #{later[0]['n']} overwrites it before any draw reads it")
            elif r is frame.resolves[-1]:
                c["notes"].append("last copy of the frame: most likely the image shown on screen")
            else:
                c["checks"].append("no draw in this frame or the next reads it (the CPU may, e.g. for auto exposure)")
        seen = set()
        for f, how in c["readers"]:
            notes = []
            if not f["linked"]:
                notes.append("the port did not tie this fetch to the resolve (it reads guest memory instead)")
            if f["addr"] != r["dest"]:
                notes.append(f"reads from +0x{f['addr'] - r['dest']:X} inside the copy")
            if f["fmt"] != r["fmt"]:
                same = BPP.get(f["fmt"]) == BPP.get(r["fmt"])
                text = f"reads it as {xenos.name(f['fmt'])}, copy is {xenos.name(r['fmt'])}"
                if same:
                    key = ("fmt", f["fmt"])
                    if key not in seen:
                        seen.add(key)
                        c["notes"].append(f"draw {f['draw']}: {text} (same bytes per texel: a reinterpretation, "
                                          f"often on purpose, e.g. depth read back)")
                else:
                    notes.append(text)
            if not _same_size(f, r) and f["addr"] == r["dest"]:
                notes.append(f"reads it as {f['w']}x{f['h']}, copy is {r['w']}x{r['h']}")
            for n in notes:
                key = (n.split(" (")[0].split(" inside")[0], f["fmt"], f["w"], f["h"])
                if key not in seen:
                    seen.add(key)
                    c["problems"].append(f"draw {f['draw']} slot {f['slot']}: {n}")
    return out


def rng(ix):
    """[1, 2, 3, 7, 8] -> '1-3, 7-8'"""
    if not ix:
        return "none"
    parts, a, b = [], ix[0], ix[0]
    for i in ix[1:]:
        if i == b + 1:
            b = i
        else:
            parts.append(f"{a}-{b}" if a != b else f"{a}")
            a = b = i
    parts.append(f"{a}-{b}" if a != b else f"{a}")
    return ", ".join(parts)


def report(frame, only_problems=False, following=None):
    lines = [f"guest frame {frame.guest}: {len(frame.draws)} draws, {len(frame.resolves)} resolves, "
             f"{len(frame.fetches)} texture reads"]
    for c in chains(frame, following):
        r = c["resolve"]
        if only_problems and not (c["problems"] or c["checks"]):
            continue
        readers = sorted({f["draw"] for f, _ in c["readers"]})
        earlier = any(how == "an earlier frame" for _, how in c["readers"])
        x0, y0, x1, y1 = r["rect"]
        part = "" if (x0, y0, x1, y1) == (0, 0, r["w"], r["h"]) else f", rect {x0},{y0}-{x1},{y1}"
        lines.append(f"resolve #{r['n']} after draw {r['at'] - 1}: surface {r['surf']:08X} -> {r['dest']:08X} "
                     f"{xenos.name(r['fmt'])} {r['w']}x{r['h']}{part}")
        lines.append(f"    drawn by: {rng(c['producers'])}")
        lines.append(f"    read by:  {rng(readers)}" + ("  (some before the copy: last frame's image)" if earlier else ""))
        for n in c["notes"]:
            lines.append(f"    note    {n}")
        for p in c["checks"]:
            lines.append(f"    check   {p}")
        for p in c["problems"]:
            lines.append(f"    PROBLEM {p}")
    return lines


def trace_draw(frame, draw, depth=3):
    """What one draw reads, where each copy came from, and what those draws read, depth levels deep."""
    lines, done = [], set()
    cs = {c["resolve"]["n"]: c for c in chains(frame)}

    def go(d, level):
        pad = "    " * level
        info = frame.draws.get(d)
        rt = f" into surface {info['rt']:08X}, ps {info['ps']}" if info else ""
        lines.append(f"{pad}draw {d}{rt}")
        if d in done or level >= depth:
            return
        done.add(d)
        for f in [f for f in frame.fetches if f["draw"] == d]:
            r, how = source_of(frame, f)
            tex = f"slot {f['slot']}: {f['addr']:08X} {xenos.name(f['fmt'])} {f['w']}x{f['h']}"
            if r is None:
                lines.append(f"{pad}  {tex}: plain texture")
                continue
            lines.append(f"{pad}  {tex}: resolve #{r['n']} ({how}), surface {r['surf']:08X}"
                         + ("" if f["linked"] else "  [port did not tie it to the resolve]"))
            for p in cs[r["n"]]["producers"][-3:]:
                go(p, level + 1)
    go(draw, 0)
    return lines


R_IMAGE = re.compile(r"p(\d+)_res_(\d+)_([0-9A-Fa-f]{8})_y(\d+)\.(bmp|png)$")


def images(folder, frame):
    """Resolve n -> image file, from a folder of per-resolve pictures named p<present>_res_<k>_<dest>_y<dy>.bmp
    (Blacklist 360's SCDA_DUMP_RESOLVES writes these). Matched by destination address in order; pictures of the
    frame's own present are preferred."""
    import os
    files = []
    for name in sorted(os.listdir(folder)):
        m = R_IMAGE.match(name)
        if m:
            files.append((int(m.group(1)), int(m.group(2)), int(m.group(3), 16), name))
    mine = [f for f in files if f[0] == frame.present] or files
    pool = {}
    for present, k, dest, name in sorted(mine):
        pool.setdefault(dest, []).append(name)
    out = {}
    for r in frame.resolves:
        names = pool.get(r["dest"])
        if names:
            out[r["n"]] = names.pop(0)
    return out


def html(frame, following=None, image_folder=None, rel=""):
    """One page: every resolve with its picture (when there is one), what drew it, what reads it, and flags."""
    import html as h
    pics = images(image_folder, frame) if image_folder else {}
    rows = []
    for c in chains(frame, following):
        r = c["resolve"]
        flags = "".join(f'<li class="p">PROBLEM {h.escape(p)}</li>' for p in c["problems"])
        flags += "".join(f'<li class="c">check: {h.escape(p)}</li>' for p in c["checks"])
        flags += "".join(f'<li>{h.escape(p)}</li>' for p in c["notes"])
        readers = sorted({f["draw"] for f, _ in c["readers"]})
        pic = pics.get(r["n"])
        img = f'<img src="{h.escape(rel + pic)}" alt="resolve {r["n"]}">' if pic else '<div class="none">no picture</div>'
        cls = "row bad" if c["problems"] else "row warn" if c["checks"] else "row"
        rows.append(f'<div class="{cls}" id="r{r["n"]}">{img}<div><b>resolve #{r["n"]}</b> after draw {r["at"] - 1}: '
                    f'surface {r["surf"]:08X} &rarr; {r["dest"]:08X} {xenos.name(r["fmt"])} {r["w"]}x{r["h"]}<br>'
                    f'drawn by: {rng(c["producers"])}<br>read by: {rng(readers)}<ul>{flags}</ul></div></div>')
    bad = sum(1 for c in chains(frame, following) if c["problems"])
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Resolve chains, guest frame "
            f"{frame.guest}</title><style>body{{font:14px system-ui,sans-serif;background:#111;color:#ddd;margin:20px}}"
            ".row{display:flex;gap:16px;padding:10px;border-bottom:1px solid #333}.row img,.none{width:320px;"
            "min-width:320px;image-rendering:pixelated;background:repeating-conic-gradient(#222 0 25%,#2a2a2a 0 50%)"
            " 0 0/16px 16px}.none{height:60px;display:flex;align-items:center;justify-content:center;color:#666}"
            ".bad{background:#2a1414}.warn{background:#22200f}li.p{color:#f77}li.c{color:#ec6}ul{margin:4px 0}"
            "</style></head><body>"
            f"<h2>Guest frame {frame.guest}: {len(frame.draws)} draws, {len(frame.resolves)} resolves, "
            f"{bad} with problems</h2>" + "".join(rows) + "</body></html>")
