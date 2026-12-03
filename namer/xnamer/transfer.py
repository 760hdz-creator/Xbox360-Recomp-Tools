"""Match functions between two Xbox 360 titles (or two builds of one) that link the same code.

Seeds: functions whose masked hash (features.py) is unique in both titles and equal, with at least
MIN_SEED_SIZE bytes (tiny functions such as `li r3,0; blr` are equal by accident).
Propagation: a matched pair whose code is identical calls the same functions in the same order, so its i-th
outgoing call in one title and its i-th in the other are the same function. That pairs callees that changed a
little (new XDK revision, other compiler flags) and so have no equal hash. Pairs that conflict (one function
paired with two) are dropped, and propagation repeats until nothing new is found.
"""
import collections

MIN_SEED_SIZE = 32


def unique_by_hash(feats):
    count = collections.Counter(f.hash for f in feats.values() if f.size >= MIN_SEED_SIZE)
    return {f.hash: a for a, f in feats.items() if f.size >= MIN_SEED_SIZE and count[f.hash] == 1}


def match(feats_a, feats_b, propagate=True):
    """Returns {address in A: (address in B, "hash" or "call")}."""
    ua, ub = unique_by_hash(feats_a), unique_by_hash(feats_b)
    pairs = {ua[h]: (ub[h], "hash") for h in ua.keys() & ub.keys()}
    if not propagate:
        return pairs
    used_b = {b for b, _ in pairs.values()}
    blocked = set()
    frontier = list(pairs)
    while frontier:
        proposals = collections.defaultdict(set)
        for a in frontier:
            b = pairs[a][0]
            fa, fb = feats_a.get(a), feats_b.get(b)
            if not fa or not fb or fa.hash != fb.hash or len(fa.calls) != len(fb.calls):
                continue
            for (ka, ta, _), (kb, tb, _) in zip(fa.calls, fb.calls):
                if ka == kb and ta in feats_a and tb in feats_b:
                    proposals[ta].add(tb)
        frontier = []
        claimed = collections.defaultdict(set)
        for ta, tbs in proposals.items():
            if ta in pairs or ta in blocked:
                continue
            if len(tbs) != 1:
                blocked.add(ta)
                continue
            claimed[next(iter(tbs))].add(ta)
        for tb, tas in claimed.items():
            if len(tas) != 1 or tb in used_b:
                continue
            ta = next(iter(tas))
            pairs[ta] = (tb, "call")
            used_b.add(tb)
            frontier.append(ta)
    return pairs
