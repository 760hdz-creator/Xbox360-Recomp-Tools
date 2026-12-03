"""Find runs of matching normalized code lines between our tree and a reference tree.

usage: audit_copy.py <ours_dir> <reference_dir> [min_run]
Prints: ours_file:start-end  <->  ref_file:start-end  (n lines) and the first matched lines.
"""
import os
import re
import sys
from collections import defaultdict

SHAPE = os.environ.get("SHAPE") == "1"
EXT = (".cpp", ".h", ".c", ".hpp", ".inc", ".inl")
SKIP_DIRS = {"thirdparty", "build", "build_conv", ".git", "vcpkg", "flatpak", "toolchains"}


def norm_lines(path):
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return []
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    out = []
    for i, line in enumerate(text.split("\n"), 1):
        line = re.sub(r"//.*", "", line)
        if SHAPE:
            line = re.sub(r"\b(?!(?:if|else|for|while|return|switch|case|break|const|static|auto|uint32_t|uint64_t|uint8_t|uint16_t|int|bool|void|struct|sizeof)\b)[A-Za-z_]\w*", "i", line)
        line = re.sub(r"\s+", "", line)
        out.append((i, line))
    return out


def trivial(s):
    # braces, short lines, bare returns/breaks/includes are not evidence of copying
    return len(s) < 14 or s in ("break;", "return;", "default:") or s.startswith("#include") or s.startswith("#pragma")


def walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if f.endswith(EXT):
                yield os.path.join(d, f)


def main():
    ours, ref = sys.argv[1], sys.argv[2]
    min_run = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    index = defaultdict(list)  # norm line -> [(file, idx in list)]
    ref_files = {}
    for p in walk(ref):
        lines = [(n, s) for n, s in norm_lines(p) if s and not trivial(s)]
        ref_files[p] = lines
        for k, (_, s) in enumerate(lines):
            index[s].append((p, k))
    hits = 0
    for p in walk(ours):
        lines = [(n, s) for n, s in norm_lines(p) if s and not trivial(s)]
        k = 0
        while k < len(lines):
            best = None
            for rp, rk in index.get(lines[k][1], ()):
                rl = ref_files[rp]
                n = 0
                while k + n < len(lines) and rk + n < len(rl) and lines[k + n][1] == rl[rk + n][1]:
                    n += 1
                if not best or n > best[0]:
                    best = (n, rp, rk)
            if best and best[0] >= min_run:
                n, rp, rk = best
                rl = ref_files[rp]
                hits += 1
                print(f"{os.path.relpath(p, ours)}:{lines[k][0]}-{lines[k + n - 1][0]}  <->  "
                      f"{os.path.relpath(rp, ref)}:{rl[rk][0]}-{rl[rk + n - 1][0]}  ({n} lines)")
                for _, s in lines[k:k + min(n, 3)]:
                    print("      " + s[:110])
                k += n
            else:
                k += 1
    print(f"runs >= {min_run}: {hits}")


main()
