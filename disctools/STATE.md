# Xbox360-Recomp-DiscTools: state

Tool #4 of the shared Xbox 360 recomp tools (user, 2026-12-03: "do the all" = build #4-#8, own repos, MIT).

## Done
- disc.py iso/xex/stfs/merge; xdisc/ package; native/xex_dump (XenonUtils); 11 unit tests (synthetic).
- Checked on the Blacklist, Conviction and two original-Xbox discs, Blacklist's TU packages, and the Blacklist
  image end to end (same SHA-256 as the port's).

## Ideas
- Two-copy STFS packages above 170 blocks (read the level-1 table's active-copy flags).
- GOD (Games on Demand) containers; SVOD.
