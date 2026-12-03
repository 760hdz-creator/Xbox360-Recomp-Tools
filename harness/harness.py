#!/usr/bin/env python3
"""Xbox360-Recomp-TestHarness: repeatable test runs for a recompiled Xbox 360 game.

    py -I harness.py [--config harness.json] list
    py -I harness.py [--config harness.json] run [SCENARIO ...] [--all]
    py -I harness.py [--config harness.json] bless SCENARIO
    py -I harness.py lint ROUTE [ROUTE ...]
    py -I harness.py compare A.bmp B.png [--threshold 16] [--diff out.bmp]

run: each scenario starts the game with a fresh profile (a save snapshot copied in), an input route and frame
dumps; checks the log (expected lines, failure markers) and the dumped frames against golden images. Exit code 0
when every scenario passes, 1 otherwise, so it works as a CI step. Results: <out>/<scenario>/ (run.log,
result.json, frames, diff images) and <out>/summary.json. Python 3.8+, standard library only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xharness import config, images, route, runner  # noqa: E402


def cmd_list(a):
    c = config.load(a.config)
    for name, s in c["scenarios"].items():
        bits = [f"timeout {s.get('timeout', 120)} s"]
        if s.get("save"):
            bits.append(f"save {s['save']}")
        if s.get("route"):
            bits.append(f"route {s['route']}")
        if s.get("dump_frames"):
            bits.append(f"frames {','.join(map(str, s['dump_frames']))}")
        print(f"{name:24} {'; '.join(bits)}" + (f"\n{'':24} {s['description']}" if s.get("description") else ""))


def cmd_run(a):
    c = config.load(a.config)
    names = list(c["scenarios"]) if a.all or not a.scenarios else a.scenarios
    missing = [n for n in names if n not in c["scenarios"]]
    if missing:
        sys.exit(f"unknown scenarios: {', '.join(missing)}")
    for n in names:
        rt = c["scenarios"][n].get("route")
        if rt:
            with open(os.path.join(c.path(c["routes"]), rt), encoding="utf-8") as f:
                problems, _ = route.lint(f.read())
            bad = [p for p in problems if "allowed" not in p[2]]
            if bad:
                sys.exit(f"route {rt} has entries the runtime would skip:\n"
                         + "\n".join(f"  line {ln}: {it}: {why}" for ln, it, why in bad))
    results = [runner.run(c, n).as_dict() for n in names]
    out = c.path(c["out"])
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)
    passed = sum(r["ok"] for r in results)
    print(f"{passed}/{len(results)} scenarios passed")
    sys.exit(0 if passed == len(results) else 1)


def cmd_bless(a):
    c = config.load(a.config)
    if a.scenario not in c["scenarios"]:
        sys.exit(f"unknown scenario {a.scenario}")
    for p in runner.bless(c, a.scenario):
        print(f"golden <- {p}")


def cmd_lint(a):
    bad = 0
    for path in a.routes:
        with open(path, encoding="utf-8") as f:
            problems, info = route.lint(f.read())
        print(f"{path}: {info['entries']} entries, {info['waits']} waits, last frame {info['last_frame']}")
        for ln, item, why in problems:
            print(f"  line {ln}: {item}: {why}")
            bad += "allowed" not in why
    sys.exit(1 if bad else 0)


def cmd_compare(a):
    d = images.compare(images.read(a.a), images.read(a.b), a.threshold)
    print(f"{d.changed_pct:.3f}% of pixels changed (> {a.threshold}), max delta {d.max_delta}, "
          f"mean delta {d.mean_delta:.3f}")
    if a.diff:
        images.write_bmp(a.diff, d.image)
        print(f"diff -> {a.diff}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="harness.json")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("list").set_defaults(fn=cmd_list)
    p = sp.add_parser("run")
    p.add_argument("scenarios", nargs="*")
    p.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_run)
    p = sp.add_parser("bless", help="make a run's frames the golden images")
    p.add_argument("scenario")
    p.set_defaults(fn=cmd_bless)
    p = sp.add_parser("lint", help="check input routes for entries the runtime would skip")
    p.add_argument("routes", nargs="+")
    p.set_defaults(fn=cmd_lint)
    p = sp.add_parser("compare", help="compare two images")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--threshold", type=int, default=16)
    p.add_argument("--diff")
    p.set_defaults(fn=cmd_compare)
    a = ap.parse_args()
    try:
        a.fn(a)
    except (ValueError, FileNotFoundError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
