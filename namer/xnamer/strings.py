"""Carry function names from a reference build (PS3, PC, an older 360 build with symbols) to a 360 title by the
text strings both builds reference. Both builds compile the same source, so a function keeps its strings.

Reference file (you make it from your build's symbols; see README):
    {"functions": {"<any id>": {"name": "UFoo::Bar", "strings": ["...", ...], "confidence": "strong"}}}

A string is an anchor when at most max_refs reference functions and at most max_refs 360 functions use it. Each
360 function scores reference candidates by shared anchors (rarer anchors weigh more). The best one is taken when
it shares >= min_shared anchors (or one anchor unique on both sides), beats the runner-up by 1.5x, and no other 360
function claims the same reference function with a close score. A transferred name is never more confident than
its source.
"""
import collections


def function_strings(image, feats):
    out = {}
    for a, f in feats.items():
        got = {s for s in (image.cstring(t) for t in f.addresses) if s}
        if got:
            out[a] = got
    return out


def transfer(image, feats, reference, max_refs=3, min_shared=2):
    x_strs = function_strings(image, feats)
    x_ref = collections.Counter(s for v in x_strs.values() for s in v)
    ref = {k: e for k, e in reference["functions"].items() if e.get("name") and e.get("strings")}
    p_ref = collections.Counter(s for e in ref.values() for s in set(e["strings"]))
    by_str = collections.defaultdict(list)
    for k, e in ref.items():
        for s in set(e["strings"]):
            if p_ref[s] <= max_refs:
                by_str[s].append(k)

    cand = {}
    for xa, strs in x_strs.items():
        score, shared = collections.Counter(), collections.Counter()
        for s in strs:
            if x_ref[s] > max_refs or s not in by_str:
                continue
            w = 1.0 / (p_ref[s] * x_ref[s])
            for k in by_str[s]:
                score[k] += w
                shared[k] += 1
        if not score:
            continue
        best = score.most_common(2)
        k, s1 = best[0]
        s2 = best[1][1] if len(best) > 1 else 0.0
        n = shared[k]
        if (n >= min_shared or (n == 1 and s1 >= 1.0)) and s1 >= 1.5 * s2 + 1e-9:
            cand[xa] = (k, n, s1)

    by_ref = collections.defaultdict(list)
    for xa, (k, n, s1) in cand.items():
        by_ref[k].append((s1, xa))
    names = {}
    for k, lst in by_ref.items():
        lst.sort(reverse=True)
        if len(lst) > 1 and lst[0][0] < 1.5 * lst[1][0]:
            continue
        s1, xa = lst[0]
        names[xa] = {"name": ref[k]["name"], "confidence": ref[k].get("confidence", "weak"), "source": "strings",
                     "ref": k, "shared": cand[xa][1], "score": round(s1, 3)}
    return names, len(x_strs)
