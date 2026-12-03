# memtrack: state

Tool #6 (2026-12-03). Header-only core, generator, report. Core tests 14/14; Python tests 5; generated example
compiles against runtime/. Report output is the same as Blacklist's own memtrack_report.py on a real log.

## Ideas
- Optional per-chain block size histogram (fragmentation).
- Hook "size query" functions too, to report the allocator's own overhead.
