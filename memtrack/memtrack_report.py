#!/usr/bin/env python3
"""Memory budget report from a run log of a title built with memtrack hooks.

    py -I memtrack_report.py LOG [--prefix "[memtrack]"] [--names names.json ...] [--budget 512] [--at SECONDS]

Prints the live-MB timeline, which tags (memory categories) hold the memory, and the caller chains in the first
report past --budget MB (default 512, a retail Xbox 360's total memory), or in the last report at or before --at
seconds. Each address is named with the nearest function at or below it, "+0x.." from its start.

--names takes the Namer's names.json ({"names": {"8XXXXXXX": {"name": ...}}}), or a text file of "ADDRESS NAME"
lines; give several to combine them. Without names, plain addresses are printed.
"""
import argparse
import bisect
import json
import re
import sys


def patterns(prefix):
    p = re.escape(prefix)
    live = re.compile(rf"^{p} (?:(\d+) s|crossed (\d+) MB at (\d+) s): live (\d+) MB peak (\d+) MB blocks (\d+) \| tags(.*)$")
    chain = re.compile(rf"^{p} ( |\+) ([0-9A-F]{{8}}) <- ([0-9A-F]{{8}}) <- ([0-9A-F]{{8}}) tag (\d+): live ([\d.]+) MB "
                       rf"peak ([\d.]+) MB total ([\d.]+) MB blocks (\d+)$")
    return live, chain


def load_names(paths):
    names = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if text.lstrip().startswith("{"):
            for k, v in json.loads(text).get("names", {}).items():
                names[int(k, 16)] = v["name"] if isinstance(v, dict) else str(v)
        else:
            for line in text.splitlines():
                parts = line.split(None, 1)
                if len(parts) == 2 and re.fullmatch(r"(0x)?[0-9A-Fa-f]{8}", parts[0]):
                    names[int(parts[0], 16)] = parts[1].strip()
    addrs = sorted(names)
    return addrs, [names[a] for a in addrs]


def namer(addrs, labels, reach=0x4000):
    def name(a):
        a = int(a, 16)
        if not a:
            return "-"
        i = bisect.bisect_right(addrs, a) - 1
        if i < 0 or a - addrs[i] > reach:
            return "%08X" % a
        return "%08X %s+0x%X" % (a, labels[i], a - addrs[i])
    return name


def parse(lines, prefix):
    live_rx, chain_rx = patterns(prefix)
    reports = []
    cur = None
    for line in lines:
        line = line.rstrip("\r\n")
        m = live_rx.match(line)
        if m:
            tags = []
            for t in m.group(7).split():
                k, mb = t.rsplit(":", 1)
                tags.append((k, int(mb)))
            cur = {"s": int(m.group(1) or m.group(3)), "crossed": int(m.group(2)) if m.group(2) else None,
                   "live": int(m.group(4)), "peak": int(m.group(5)), "blocks": int(m.group(6)), "tags": tags,
                   "live_chains": [], "churn_chains": []}
            reports.append(cur)
            continue
        m = chain_rx.match(line)
        if m and cur is not None:
            g = m.groups()
            c = {"chain": g[1:4], "tag": int(g[4]), "live": float(g[5]), "peak": float(g[6]), "total": float(g[7]),
                 "blocks": int(g[8])}
            cur["churn_chains" if g[0] == "+" else "live_chains"].append(c)
    return reports


def pick(reports, budget, at):
    if at is not None:
        p = [r for r in reports if r["s"] <= at and r["live_chains"]]
        return (p[-1] if p else reports[-1]), f"last report at or before {at} s"
    p = [r for r in reports if r["crossed"] is not None and r["crossed"] >= budget]
    if p:
        return p[0], f"first report past {budget} MB"
    p = [r for r in reports if r["live_chains"]]
    return (p[-1] if p else reports[-1]), f"never past {budget} MB: last report"


def render(reports, name, budget, at):
    out = ["timeline (s: live MB, peak MB, blocks):"]
    for r in reports:
        mark = f"   <- crossed {r['crossed']} MB" if r["crossed"] else ""
        out.append(f"  {r['s']:>5}: {r['live']:>5} {r['peak']:>5} {r['blocks']:>8}{mark}")
    r, why = pick(reports, budget, at)
    out.append(f"\n{why}: {r['s']} s, live {r['live']} MB, peak {r['peak']} MB")
    out.append("  tags (category: live MB): " + ", ".join(f"{t}:{mb}" for t, mb in r["tags"]))
    for title, key in (("caller chains holding the most live memory", "live_chains"),
                       ("caller chains that allocated the most in total (churn)", "churn_chains")):
        out.append(f"  {title}:")
        for c in r[key]:
            out.append(f"    {c['live']:7.1f} MB live (peak {c['peak']:.1f}, total {c['total']:.1f}, {c['blocks']} blocks) "
                       f"tag {c['tag']}")
            out += [f"        {name(a)}" for a in c["chain"]]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--prefix", default="[memtrack]")
    ap.add_argument("--names", nargs="*", default=[])
    ap.add_argument("--budget", type=int, default=512)
    ap.add_argument("--at", type=int)
    a = ap.parse_args()
    with open(a.log, encoding="utf-8", errors="replace") as f:
        reports = parse(f, a.prefix)
    if not reports:
        sys.exit(f"{a.log}: no {a.prefix} report lines (run with XR_MEMTRACK=1, or the env name in memtrack.json)")
    print(render(reports, namer(*load_names(a.names)), a.budget, a.at))


if __name__ == "__main__":
    main()
