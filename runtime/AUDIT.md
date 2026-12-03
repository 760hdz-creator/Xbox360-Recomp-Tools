# License audit

This library is MIT licensed. It started as the kernel/XAM runtime of three 8gram Labs ports (Splinter Cell: Double
Agent, Conviction and Blacklist 360), whose comments say some behaviour "follows" UnleashedRecomp (GPL-3.0) or
Xenia (BSD-3-Clause). Following documented behaviour or a struct layout is fine under MIT; copying GPL code is not.
This file records how that was checked.

## Authorship

`git log --format='%an <%ae>' -- runtime` in all three source repos lists one author: 8gram Labs. No outside
contributor's code is in the runtime.

## Copy check against UnleashedRecomp

Source: the snapshot this repo started from (Project Blacklist 360 commit 6069daf, `runtime/`), compared with
UnleashedRecomp commit cf829a9.

Method (script below): strip comments and whitespace, drop trivial lines (braces, short lines, includes), then find
runs of consecutive matching lines between the two trees.

| Check | Threshold | Runs found |
|-|-|-|
| Exact normalized text, whole runtime vs whole UnleashedRecomp tree | 4 lines | 1 |
| Identifier-insensitive (names replaced, keywords kept), `src/` vs `UnleashedRecomp/` | 6 lines | 0 |
| Both checks on this repo's final `src/`, `include/`, `examples/`, `tests/` | 4 / 6 lines | 0 |
| Same identifier-insensitive check on `gpu/xenos/` vs XenosRecomp (a known fork, as a control) | 6 lines | 13 |

The control shows the check finds real copies. The one exact hit is a `byteSwap` template in `gpu/xenos/pch.h`
that UnleashedRecomp's tools also carry; it comes from XenosRecomp (MIT) and the GPU code is not in this library.

Result: no UnleashedRecomp code in this library.

## Xenia

Comments name Xenia (BSD-3-Clause) as the reference for kernel structures and behaviour (MM_STATISTICS, XNotify
startup notifications, xlivebase messages, LDR_DATA_TABLE_ENTRY layout). That is behaviour and layout, not copied
code; BSD-3-Clause would also be compatible with MIT given its notice.

## Re-running

The audit scripts are in `tools/audit_copy.py`:

    py -I tools/audit_copy.py <this repo>/src <UnleashedRecomp>/UnleashedRecomp 6
    SHAPE=1 py -I tools/audit_copy.py <this repo>/src <UnleashedRecomp>/UnleashedRecomp 6

Run both before merging code from another project.
