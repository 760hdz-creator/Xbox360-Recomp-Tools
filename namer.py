#!/usr/bin/env python3
"""Xbox360-Recomp-Namer: name functions in a recompiled Xbox 360 title.

    py -I namer.py scan     IMAGE MAPPING [--out names.json] [--hooks hooks.cpp]
    py -I namer.py transfer IMAGE MAPPING --ref-image IMG --ref-mapping MAP --ref-names NAMES [--out names.json]
    py -I namer.py strings  IMAGE MAPPING --reference ref.json [--out names.json]
    py -I namer.py annotate --names names.json [...] [FILE ...]     (stdin when no FILE)
    py -I namer.py signature IMAGE MAPPING ADDRESS                  (prints a signature entry for signatures.json)

IMAGE is the title's flat image (decrypted default.xex at --base), MAPPING is XenonRecomp's
generated/ppc_func_mapping.cpp. Output: {"format": 1, "names": {"8XXXXXXX": {"name", "confidence", "source", ...}}}.
Python 3.8+, standard library only.
"""
import argparse
import collections
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xnamer.features import extract, extract_all
from xnamer.hooks import emit
from xnamer.image import Image
from xnamer.rules import apply_rules, load_rules, wrappers
from xnamer.strings import transfer as strings_transfer
from xnamer.transfer import match

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIDENCE = {"strong": 3, "medium": 2, "weak": 1, "ai": 0}


def hexint(s):
    return int(s, 16) if not s.lower().startswith("0x") else int(s, 0)


def load_image(a, img, mapping):
    im = Image(img, mapping, a.base)
    return im, extract_all(im)


def write_names(path, names, note):
    out = {f"{a:08X}": e for a, e in sorted(names.items())}
    if path == "-":
        json.dump({"format": 1, "names": out}, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"format": 1, "names": out}, f, indent=1)
    by = collections.Counter(e.get("source", "?") for e in names.values())
    print(f"[xnamer] {note}: {len(names)} named {dict(by)} -> {path}", file=sys.stderr)


def signature_names(feats, path):
    with open(path, encoding="utf-8") as f:
        sigs = json.load(f)["signatures"]
    by_hash = collections.defaultdict(list)
    for a, f in feats.items():
        by_hash[(f.hash, f.size)].append(a)
    names = {}
    for s in sigs:
        hits = by_hash.get((s["hash"], s["size"]), [])
        if len(hits) == 1:
            e = {"name": s["name"], "confidence": s["confidence"], "source": "signature"}
            if s.get("hook"):
                e["hook"] = s["hook"]
            names[hits[0]] = e
    return names


def cmd_scan(a):
    im, feats = load_image(a, a.image, a.mapping)
    rules = load_rules(a.rules)
    names, report = apply_rules(feats, rules)
    for addr, e in signature_names(feats, a.signatures).items():
        names.setdefault(addr, e)
    for addr, e in wrappers(feats, rules.get("wrapper_aliases", {}), names).items():
        names.setdefault(addr, e)
    for name, n in report:
        print(f"[xnamer] rule {name}: {n} matches, not used" if n else f"[xnamer] rule {name}: not in this title",
              file=sys.stderr)
    write_names(a.out, names, f"{len(feats)} functions")
    if a.hooks:
        with open(a.hooks, "w", encoding="utf-8", newline="\n") as f:
            f.write(emit(names, feats, im))
        print(f"[xnamer] runtime hooks -> {a.hooks}", file=sys.stderr)


def cmd_transfer(a):
    _, fa = load_image(a, a.image, a.mapping)
    _, fb = load_image(a, a.ref_image, a.ref_mapping)
    with open(a.ref_names, encoding="utf-8") as f:
        ref = {int(k, 16): v for k, v in json.load(f)["names"].items()}
    pairs = match(fa, fb, propagate=not a.no_propagate)
    names = {}
    for addr, (raddr, how) in pairs.items():
        e = ref.get(raddr)
        if not e:
            continue
        name = e["name"] if isinstance(e, dict) else e
        conf = e.get("confidence", "medium") if isinstance(e, dict) else "medium"
        if how == "call" and CONFIDENCE.get(conf, 0) > CONFIDENCE["medium"]:
            conf = "medium"   # paired through a caller, not identical code
        names[addr] = {"name": name, "confidence": conf, "source": f"transfer-{how}", "ref": f"{raddr:08X}"}
    print(f"[xnamer] matched {len(pairs)} functions "
          f"({collections.Counter(h for _, h in pairs.values())}), {len(names)} with a reference name", file=sys.stderr)
    write_names(a.out, names, "transfer")


def cmd_strings(a):
    im, feats = load_image(a, a.image, a.mapping)
    with open(a.reference, encoding="utf-8") as f:
        ref = json.load(f)
    names, with_strings = strings_transfer(im, feats, ref, a.max_refs, a.min_shared)
    print(f"[xnamer] {with_strings} functions reference strings", file=sys.stderr)
    write_names(a.out, names, "strings")


SUB = re.compile(r"\bsub_([0-9A-Fa-f]{8})\b(?!\[)")
HEX = re.compile(r"\b0x(8[0-9A-Fa-f]{7})\b(?!\[)")


def cmd_annotate(a):
    names = {}
    for p in a.names:
        with open(p, encoding="utf-8") as f:
            for k, v in json.load(f).get("names", {}).items():
                nm = v.get("name") if isinstance(v, dict) else v
                if nm:
                    names[k.upper()] = nm   # later files win
    if not names:
        sys.exit("no names loaded")

    def sub(m):
        k = m.group(1).upper()
        return f"{m.group(0)}[{names[k]}]" if k in names else m.group(0)

    for src in a.files or ["-"]:
        f = sys.stdin if src == "-" else open(src, encoding="utf-8", errors="replace")
        for line in f:
            sys.stdout.write(HEX.sub(sub, SUB.sub(sub, line)))
        if f is not sys.stdin:
            f.close()


def cmd_signature(a):
    im = Image(a.image, a.mapping, a.base)
    addr = hexint(a.address)
    f = extract(im, addr)
    same = sum(1 for s in im.functions() if s != addr and im.end(s) - s == f.size and extract(im, s).hash == f.hash)
    print(json.dumps({"name": "<name>", "hash": f.hash, "size": f.size, "confidence": "strong",
                      "why": "<what the function does>", "checked": ["<title>"]}, indent=2))
    if same:
        print(f"[xnamer] warning: {same} other functions in this title have the same signature", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=hexint, default=0x82000000, help="image load address (default 0x82000000)")
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("scan", help="name XDK library functions by rules, signatures and import wrappers")
    p.add_argument("image")
    p.add_argument("mapping")
    p.add_argument("--out", default="-")
    p.add_argument("--hooks", help="also write Xbox360-Recomp-Runtime hook C++ here")
    p.add_argument("--rules", default=os.path.join(HERE, "xnamer", "rules.json"))
    p.add_argument("--signatures", default=os.path.join(HERE, "xnamer", "signatures.json"))
    p.set_defaults(fn=cmd_scan)

    p = sp.add_parser("transfer", help="copy names from another title or build that shares code")
    p.add_argument("image")
    p.add_argument("mapping")
    p.add_argument("--ref-image", required=True)
    p.add_argument("--ref-mapping", required=True)
    p.add_argument("--ref-names", required=True, help="names JSON of the reference title")
    p.add_argument("--no-propagate", action="store_true", help="identical code only, no call-graph pairing")
    p.add_argument("--out", default="-")
    p.set_defaults(fn=cmd_transfer)

    p = sp.add_parser("strings", help="copy names from a reference build by shared strings")
    p.add_argument("image")
    p.add_argument("mapping")
    p.add_argument("--reference", required=True)
    p.add_argument("--max-refs", type=int, default=3)
    p.add_argument("--min-shared", type=int, default=2)
    p.add_argument("--out", default="-")
    p.set_defaults(fn=cmd_strings)

    p = sp.add_parser("annotate", help="append names to sub_X / 0x8XXXXXXX in logs, profiles, crash dumps")
    p.add_argument("--names", nargs="+", required=True)
    p.add_argument("files", nargs="*")
    p.set_defaults(fn=cmd_annotate)

    p = sp.add_parser("signature", help="print a signatures.json entry for one function")
    p.add_argument("image")
    p.add_argument("mapping")
    p.add_argument("address")
    p.set_defaults(fn=cmd_signature)

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
