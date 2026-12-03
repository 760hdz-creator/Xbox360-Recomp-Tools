# Xbox360-Recomp-TestHarness: state

Tool #5 of the shared Xbox 360 recomp tools (2026-12-03, "do the all": #4-#8, own repos, MIT).

## Done
- harness.py list/run/bless/lint/compare; xharness/ config, runner, route lint, images (BMP/PNG, diff).
- 11 tests with a stand-in game (tests/fake_game.py).

## Ideas
- Run scenarios in parallel (one GPU: probably not worth it).
- Linux: window minimizing is Windows-only; everything else is portable.
