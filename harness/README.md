# Xbox 360 Recomp Test Harness

Repeatable test runs for a statically recompiled Xbox 360 game. Each scenario starts the port with a fresh save
folder (a snapshot copied in), plays an input route, dumps chosen frames, and checks the log and the frames
against golden images. Exit code 0 when everything passes, so it is one CI step.

Nothing in it is game-specific: the game, its folders, its log markers and its environment switches live in one
`harness.json` next to the port. Python 3.8+, standard library only. MIT licensed.

> Only download from the official [Forge](https://git.8gramlabs.com/8gramlabs/Xbox360-Recomp-TestHarness),
> [GitLab](https://gitlab.com/octagram-labs-group/Xbox360-Recomp-TestHarness) or
> [GitHub](https://github.com/760hdz-creator/Xbox360-Recomp-TestHarness) repositories (releases pages once there
> are releases), or from recomp launcher sites like [RecompLauncher](https://recomplauncher.com) or
> [Quiver](https://github.com/tgeorgiadis/quiver).

Made for ports built on [Xbox360-Recomp-Runtime](https://gitlab.com/octagram-labs-group/Xbox360-Recomp-Runtime)
(its `XR_AUTOPRESS` scripted pad), but any game that reads an input script and dumps frames from environment
variables works.

## Commands

```
py -I harness.py list                       # the scenarios in harness.json
py -I harness.py run [NAME ...] [--all]     # run them; exit code 0 = all passed
py -I harness.py bless NAME                 # the last run's frames become the golden images
py -I harness.py lint ROUTE ...             # entries the runtime would skip (typos, bad values)
py -I harness.py compare A.bmp B.png [--threshold 16] [--diff diff.bmp]
```

`--config PATH` picks another config (default `harness.json` in the current folder).

## What a run does

1. Empties `out/harness/<scenario>/` and makes a fresh profile folder there. The save snapshot
   (`saves/<save>/`) is copied into `<profile>/<profile_subdir>/`, and `profile_env` (default `LOCALAPPDATA`) points
   the game at it. Runs never touch your real saves.
2. Sets the route (`XR_AUTOPRESS=@routes/<route>`) and the frames to dump (`XR_DUMP_FRAME=1500,3000`), plus any
   `env` from the config and the scenario.
3. Starts the game **minimized without focus** (Windows), in the run folder, stdout and stderr to `run.log`.
4. Watches the log. A `fail_patterns` or `forbid` line (default `[fatal]`) stops the run at once and fails it.
   The run ends when every `expect` line has appeared and every frame is dumped, or at `timeout`.
5. Compares each dumped frame named in `compare` with its golden image: a pixel counts as changed when a channel
   differs by more than `threshold`; the frame fails when more than `max_changed_pct` % of pixels changed. A diff
   image (`diff_<frame>.bmp`: changed pixels red over a dimmed frame) is written next to it.
6. Writes `result.json` per scenario and `summary.json` for the run.

Routes are linted before anything starts: an entry the runtime cannot read would be skipped silently and the run
would end up somewhere else.

## harness.json

```json
{
  "exe": "../runtime/build/game.exe",
  "args": ["../assets/game/default.img"],
  "profile_subdir": "GameRecomp",
  "scenarios": {
    "boot": {"timeout": 180, "expect": ["[boot] calling _xstart"], "route": "title.txt",
             "dump_frames": [1500], "compare": {"1500": "title_1500.bmp"}},
    "mission1": {"save": "m1_start", "route": "resume_walk.txt", "timeout": 600, "dump_frames": [3000],
                 "compare": {"3000": {"golden": "m1_3000.bmp", "max_changed_pct": 2.0}}}
  }
}
```

Paths are relative to the config file. A full example is in [examples/](examples/).

| Key | Default | Meaning |
|-|-|-|
| `exe`, `args` | required, `[]` | the port and its arguments |
| `env` | `{}` | extra environment for every run |
| `profile_env` | `LOCALAPPDATA` | variable that points the game at its save folder |
| `profile_subdir` | `""` | folder inside it the game uses |
| `route_env` | `XR_AUTOPRESS` | input script variable (`@file` form) |
| `dump_env`, `dump_env_extra` | `XR_DUMP_FRAME`, `{}` | frame dump variable (comma-separated frames) and anything else the renderer needs to dump |
| `dump_name` | `frame_{frame}.bmp` | file the renderer writes for a frame, in its working folder |
| `log_file` | `""` | a log file the game writes beside the exe, scanned as well as stdout |
| `fail_patterns` | `["[fatal]"]` | log text that fails any run |
| `saves`, `routes`, `golden`, `out` | `saves`, `routes`, `golden`, `out/harness` | folders |
| `window` | `minimized` | or `normal` |
| `threshold`, `max_changed_pct` | `16`, `0.5` | image comparison |

Scenario keys: `description`, `save`, `route`, `timeout` (s, default 120), `expect`, `forbid`, `env`, `args`,
`dump_frames`, `compare` (`{"frame": "golden.bmp"}` or `{"frame": {"golden", "threshold", "max_changed_pct"}}`),
`threshold`, `max_changed_pct`, `stop_when_done` (default true). Unknown keys are an error, so a typo does not
quietly turn a check off. Log patterns are plain text, or a regular expression with a `re:` prefix.

Ports that started from the SCDA runtime name their switches `SCDA_*`; set `dump_env` to `SCDA_DUMP_FRAME` and
`dump_name` to `scda_frame_{frame}.bmp` (the example does). The runtime reads `XR_<name>` and `SCDA_<name>` both.

## Routes

```
# comments with '#'; entries comma or newline separated
wait:draws:200          # later frames count from the first frame with >= 200 draws
60:START                # frame 60 after that: press START
850:A, 2500:A
3100:LY=1:300           # left stick up for 300 frames
wait:log:[menu] ready   # ... or from a log line
```

Buttons `A B X Y START BACK UP DOWN LEFT RIGHT LB RB LS RS`; sticks `LX LY RX RY` in [-1, 1]; triggers `LT RT`
in [0, 1].

## Image formats

BMP (24/32-bit) and PNG (8-bit gray, RGB, RGBA) are read; diffs are written as BMP.

## Tests

```
py -I -m unittest discover -s tests
```

The tests run a stand-in game (`tests/fake_game.py`) that logs, dumps frames and crashes on request; no port
needed.

## License

MIT, see [LICENSE](LICENSE). Grew out of the run scripts of 8gram Labs' Xbox 360 ports; see [AUDIT.md](AUDIT.md).
