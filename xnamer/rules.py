"""Name XDK library functions by rules (rules.json) and by import-wrapper shape.

A rule names a function only when exactly one function in the title matches it: two matches mean the rule is not
specific enough for that title, and a wrong name costs more than a missing one.

Wrappers: a small function (<= WRAPPER_MAX_SIZE bytes) whose only kernel import is X, when it is the only such
function in the title, is named xapi_X. That name states a fact. `alias` adds the XDK API name it most likely is
(rules.json wrapper_aliases), which is a convention, not a proof.
"""
import collections
import json
import os

RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")
WRAPPER_MAX_SIZE = 256


def load_rules(path=RULES_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def matches(f, m):
    if "min_size" in m and f.size < m["min_size"]:
        return False
    if "max_size" in m and f.size > m["max_size"]:
        return False
    if "tail_import" in m and f.tail_import != m["tail_import"]:
        return False
    if "imports_exact" in m and sorted(set(f.imports)) != sorted(m["imports_exact"]):
        return False
    if "imports_include" in m and not set(m["imports_include"]) <= set(f.imports):
        return False
    mmio = {f"{a:08X}" for a in f.mmio}
    if "mmio_exact" in m and mmio != set(m["mmio_exact"]):
        return False
    if "mmio_include" in m and not set(m["mmio_include"]) <= mmio:
        return False
    return True


def apply_rules(feats, rules):
    """Returns ({address: entry}, report) where report lists rules with 0 or several matches."""
    names, report = {}, []
    for r in rules["rules"]:
        hits = [a for a, f in feats.items() if matches(f, r["match"])]
        if len(hits) != 1:
            report.append((r["name"], len(hits)))
            continue
        a = hits[0]
        e = {"name": r["name"], "confidence": r["confidence"], "source": "rule"}
        if r.get("hook"):
            e["hook"] = r["hook"]
        names[a] = e
    return names, report


def wrappers(feats, aliases, taken=()):
    by_import = {}
    for a, f in feats.items():
        imps = set(f.imports)
        if len(imps) == 1 and f.size <= WRAPPER_MAX_SIZE:
            by_import.setdefault(next(iter(imps)), []).append(a)
    names = {}
    for imp, addrs in by_import.items():
        if len(addrs) != 1 or addrs[0] in taken:
            continue
        e = {"name": f"xapi_{imp}", "confidence": "medium", "source": "wrapper"}
        if imp in aliases:
            e["alias"] = aliases[imp]
        names[addrs[0]] = e
    return names


def signature_names(feats, path):
    """signatures.json: a signature names a function when exactly one function has its hash and size."""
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
