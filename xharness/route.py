"""Input routes for Xbox360-Recomp-Runtime's scripted pad (XR_AUTOPRESS / SCDA_AUTOPRESS).

The runtime skips an entry it cannot read, so a typo silently drops a button press and a long run ends somewhere
else. lint() reports those entries before the run.

Grammar (comma or newline separated; '#' starts a comment in a route file):
    <frame>:<button>[:<frames held>]          buttons A B X Y START BACK UP DOWN LEFT RIGHT LB RB LS RS
    <frame>:<axis>=<value>[:<frames held>]    sticks LX LY RX RY in [-1, 1], triggers LT RT in [0, 1]
    wait:log:<text>                           later frames count from when the log prints <text>
    wait:draws:<n>                            ... from when a frame has at least n draws
"""
import re

BUTTONS = {"A", "B", "X", "Y", "START", "BACK", "UP", "DOWN", "LEFT", "RIGHT", "LB", "RB", "LS", "RS"}
STICKS = {"LX", "LY", "RX", "RY"}
TRIGGERS = {"LT", "RT"}
ENTRY = re.compile(r"^(\d+):([A-Za-z]+)(?:=(-?\d+(?:\.\d+)?))?(?::(\d+))?$")


def items(text):
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0]
        for item in line.split(","):
            item = item.strip()
            if item:
                yield n, item


def lint(text):
    """Returns (problems, summary): problems are (line, entry, why)."""
    problems, presses, waits, last = [], 0, 0, -1
    for n, item in items(text):
        if item.startswith("wait:"):
            rest = item[5:]
            if rest.startswith("log:") and len(rest) > 4:
                waits += 1
            elif rest.startswith("draws:") and rest[6:].isdigit() and int(rest[6:]) > 0:
                waits += 1
            else:
                problems.append((n, item, "wait needs log:<text> or draws:<n > 0>"))
            last = -1   # frames after a wait count from the wait
            continue
        m = ENTRY.match(item)
        if not m:
            problems.append((n, item, "not <frame>:<name>[=<value>][:<frames>]"))
            continue
        frame, name, value, _held = int(m.group(1)), m.group(2).upper(), m.group(3), m.group(4)
        if name in BUTTONS:
            if value is not None:
                problems.append((n, item, f"{name} is a button and takes no value"))
                continue
        elif name in STICKS or name in TRIGGERS:
            if value is None:
                problems.append((n, item, f"{name} needs a value"))
                continue
            v = float(value)
            lo = 0.0 if name in TRIGGERS else -1.0
            if not lo <= v <= 1.0:
                problems.append((n, item, f"{name} value {v} outside [{lo:g}, 1]"))
                continue
        else:
            problems.append((n, item, f"unknown button or axis {name}"))
            continue
        if frame < last:
            problems.append((n, item, f"frame {frame} is before the previous entry's {last} (allowed, but check)"))
        last = max(last, frame)
        presses += 1
    return problems, {"entries": presses, "waits": waits, "last_frame": last}
