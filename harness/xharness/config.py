"""harness.json: everything game-specific about running a port under test, in one file. Paths are relative to
the file's folder. See README for every key; a minimal one:

{
  "exe": "runtime/build/game.exe", "args": ["assets/game/default.img"],
  "scenarios": {"boot": {"timeout": 120, "expect": ["[boot] calling _xstart"]}}
}
"""
import json
import os

DEFAULTS = {
    "args": [],
    "env": {},
    "profile_env": "LOCALAPPDATA",   # the runtime keeps saves under this folder; each run gets a fresh one
    "profile_subdir": "",            # folder inside it the game uses (e.g. "GameRecomp")
    "route_env": "XR_AUTOPRESS",
    "dump_env": "XR_DUMP_FRAME",     # comma-separated frame numbers the renderer should dump
    "dump_env_extra": {},
    "dump_name": "frame_{frame}.bmp",  # file the renderer writes for frame N, in the run folder
    "log_file": "",                  # a log the game writes (relative to the exe's folder); stdout/stderr always kept
    "fail_patterns": ["[fatal]"],    # any of these in the log fails the run
    "saves": "saves",                # snapshot folders: copied into the fresh profile
    "routes": "routes",
    "golden": "golden",
    "out": "out/harness",
    "window": "minimized",           # minimized | normal
    "threshold": 16,                 # per-channel difference that counts a pixel as changed
    "max_changed_pct": 0.5,          # frame passes while fewer pixels changed than this
    "scenarios": {},
}


class Config(dict):
    def path(self, value):
        return value if os.path.isabs(value) else os.path.normpath(os.path.join(self["root"], value))


def load(path):
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    c = Config(DEFAULTS)
    c.update(raw)
    c["root"] = os.path.dirname(os.path.abspath(path))
    if "exe" not in c:
        raise ValueError(f"{path}: 'exe' is required")
    for name, s in c["scenarios"].items():
        unknown = set(s) - {"save", "route", "timeout", "dump_frames", "expect", "forbid", "env", "args", "compare",
                            "threshold", "max_changed_pct", "stop_when_done", "description"}
        if unknown:
            raise ValueError(f"scenario {name}: unknown keys {sorted(unknown)}")
    return c
