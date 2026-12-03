"""Run one scenario: fresh profile from a save snapshot, input route, frame dumps, log checks, image checks.

A recompiled game normally never exits, so a run ends when its timeout passes or, with stop_when_done (default
on), as soon as every expected log line has appeared and every requested frame has been dumped. Failure markers
(fail_patterns, the scenario's forbid list) stop it at once.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import images

SW_SHOWMINNOACTIVE = 7


def _startupinfo(window):
    if os.name != "nt" or window != "minimized":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = SW_SHOWMINNOACTIVE   # the game's first ShowWindow uses this: minimized, focus untouched
    return si


def _kill(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.kill()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        pass


def _pattern(p):
    """'re:<regex>' is a regular expression, anything else a plain substring."""
    return re.compile(p[3:]) if p.startswith("re:") else re.compile(re.escape(p))


class Result:
    def __init__(self, name):
        self.name, self.ok, self.reasons, self.frames, self.seconds, self.exit_code = name, True, [], {}, 0.0, None
        self.seen = {}

    def fail(self, why):
        self.ok = False
        self.reasons.append(why)

    def as_dict(self):
        return {"scenario": self.name, "ok": self.ok, "reasons": self.reasons, "seconds": round(self.seconds, 1),
                "exit_code": self.exit_code, "expect_seen_at_s": self.seen, "frames": self.frames}


def prepare_profile(cfg, scenario, run_dir):
    prof = os.path.join(run_dir, "profile")
    if os.path.isdir(prof):
        shutil.rmtree(prof)
    target = os.path.join(prof, cfg["profile_subdir"]) if cfg["profile_subdir"] else prof
    os.makedirs(target, exist_ok=True)
    if scenario.get("save"):
        src = os.path.join(cfg.path(cfg["saves"]), scenario["save"])
        if not os.path.isdir(src):
            raise FileNotFoundError(f"save snapshot not found: {src}")
        shutil.copytree(src, target, dirs_exist_ok=True)
    return prof


def run(cfg, name, log=print):
    s = cfg["scenarios"][name]
    r = Result(name)
    run_dir = os.path.join(cfg.path(cfg["out"]), name)
    os.makedirs(run_dir, exist_ok=True)
    for f in os.listdir(run_dir):
        p = os.path.join(run_dir, f)
        if os.path.isfile(p):
            os.remove(p)
    env = dict(os.environ)
    env.update({k: str(v) for k, v in cfg["env"].items()})
    env.update({k: str(v) for k, v in s.get("env", {}).items()})
    env[cfg["profile_env"]] = prepare_profile(cfg, s, run_dir)
    if s.get("route"):
        route = os.path.join(cfg.path(cfg["routes"]), s["route"])
        if not os.path.isfile(route):
            raise FileNotFoundError(f"route not found: {route}")
        env[cfg["route_env"]] = "@" + route
    frames = [int(f) for f in s.get("dump_frames", [])]
    if frames:
        env[cfg["dump_env"]] = ",".join(str(f) for f in frames)
        env.update({k: str(v) for k, v in cfg["dump_env_extra"].items()})
    exe = cfg.path(cfg["exe"])
    args = [exe] + [cfg.path(a) if not a.startswith("-") and os.path.exists(cfg.path(a)) else a
                    for a in cfg["args"] + s.get("args", [])]
    expect = [(p, _pattern(p)) for p in s.get("expect", [])]
    fail = [(p, _pattern(p)) for p in cfg["fail_patterns"] + s.get("forbid", [])]
    timeout = float(s.get("timeout", 120))
    stop_when_done = s.get("stop_when_done", True)
    out_log = os.path.join(run_dir, "run.log")

    log(f"[{name}] start: {os.path.basename(exe)}, timeout {timeout:.0f} s")
    start = time.time()
    lock = threading.Lock()
    state = {"failed": None}

    def scan(line):
        t = time.time() - start
        with lock:
            for p, rx in expect:
                if p not in r.seen and rx.search(line):
                    r.seen[p] = round(t, 1)
            if state["failed"] is None:
                for p, rx in fail:
                    if rx.search(line):
                        state["failed"] = f"log has '{p}': {line.strip()[:200]}"

    with open(out_log, "w", encoding="utf-8", errors="replace") as out:
        proc = subprocess.Popen(args, cwd=run_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                startupinfo=_startupinfo(cfg["window"]))

        def pump():
            for raw in iter(proc.stdout.readline, b""):
                line = raw.decode("utf-8", "replace")
                out.write(line)
                scan(line)

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        game_log = os.path.join(os.path.dirname(exe), cfg["log_file"]) if cfg["log_file"] else None
        game_pos = 0
        reason_end = "timeout"
        while True:
            time.sleep(0.25)
            if game_log and os.path.isfile(game_log):
                with open(game_log, "rb") as g:
                    g.seek(game_pos)
                    chunk = g.read()
                    game_pos += len(chunk)
                for line in chunk.decode("utf-8", "replace").splitlines():
                    scan(line)
            with lock:
                failed, seen_all = state["failed"], len(r.seen) == len(expect)
            dumped = all(os.path.isfile(os.path.join(run_dir, cfg["dump_name"].format(frame=f))) for f in frames)
            if failed:
                reason_end = "failure"
                break
            if proc.poll() is not None:
                reason_end = "exit"
                break
            if stop_when_done and (expect or frames) and seen_all and dumped:
                reason_end = "done"
                time.sleep(1.0)   # let the last frame file finish writing
                break
            if time.time() - start > timeout:
                break
        _kill(proc)
        reader.join(5)
        r.exit_code = proc.returncode
    r.seconds = time.time() - start
    if game_log and os.path.isfile(game_log):
        shutil.copy(game_log, os.path.join(run_dir, "game.log"))

    if state["failed"]:
        r.fail(state["failed"])
    if reason_end == "exit" and frames and not all(
            os.path.isfile(os.path.join(run_dir, cfg["dump_name"].format(frame=f))) for f in frames):
        r.fail(f"the game exited (code {r.exit_code}) before every frame was dumped")
    for p, _rx in expect:
        if p not in r.seen:
            r.fail(f"never logged: '{p}'")
    check_frames(cfg, s, run_dir, frames, r)
    with open(os.path.join(run_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(r.as_dict(), f, indent=1)
    log(f"[{name}] {'PASS' if r.ok else 'FAIL'} after {r.seconds:.0f} s ({reason_end})"
        + "".join(f"\n    {why}" for why in r.reasons))
    return r


def check_frames(cfg, s, run_dir, frames, r):
    golden_dir = cfg.path(cfg["golden"])
    compare = s.get("compare", {})
    for f in frames:
        shot = os.path.join(run_dir, cfg["dump_name"].format(frame=f))
        if not os.path.isfile(shot):
            r.fail(f"frame {f} was not dumped ({os.path.basename(shot)})")
            continue
        spec = compare.get(str(f))
        if spec is None:
            r.frames[str(f)] = {"file": shot}
            continue
        golden = os.path.join(golden_dir, spec["golden"] if isinstance(spec, dict) else spec)
        if not os.path.isfile(golden):
            r.fail(f"frame {f}: no golden image {golden} (run 'bless' once the frame looks right)")
            continue
        thr = (spec.get("threshold") if isinstance(spec, dict) else None) or s.get("threshold", cfg["threshold"])
        limit = (spec.get("max_changed_pct") if isinstance(spec, dict) else None)
        limit = limit if limit is not None else s.get("max_changed_pct", cfg["max_changed_pct"])
        try:
            d = images.compare(images.read(golden), images.read(shot), thr)
        except ValueError as e:
            r.fail(f"frame {f}: {e}")
            continue
        diff_path = os.path.join(run_dir, f"diff_{f}.bmp")
        images.write_bmp(diff_path, d.image)
        r.frames[str(f)] = {"file": shot, "changed_pct": round(d.changed_pct, 3), "max_delta": d.max_delta,
                            "mean_delta": round(d.mean_delta, 3), "diff": diff_path}
        if d.changed_pct > limit:
            r.fail(f"frame {f}: {d.changed_pct:.2f}% of pixels changed (limit {limit}%), diff {diff_path}")


def bless(cfg, name):
    """Copy a run's dumped frames to golden/ as the new reference images. Returns the files written."""
    s = cfg["scenarios"][name]
    run_dir = os.path.join(cfg.path(cfg["out"]), name)
    golden_dir = cfg.path(cfg["golden"])
    os.makedirs(golden_dir, exist_ok=True)
    written = []
    for f in s.get("dump_frames", []):
        spec = s.get("compare", {}).get(str(f))
        if spec is None:
            continue
        shot = os.path.join(run_dir, cfg["dump_name"].format(frame=f))
        if not os.path.isfile(shot):
            raise FileNotFoundError(f"run {name} has no frame {f}: run it first")
        dst = os.path.join(golden_dir, spec["golden"] if isinstance(spec, dict) else spec)
        shutil.copy(shot, dst)
        written.append(dst)
    return written

