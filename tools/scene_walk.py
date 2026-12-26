#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Walk The Urbz from its start into the Create-an-Urb room.

  scene_walk.py --pid N --log FILE

The walk talks to the game through its bridge (the game runs with XBE_BRIDGE=1) with
sdk/tools/xbe-drive.py. It presses and waits until the named states of tools/states.toml hold, or
those of the file URBZ_STATES names. Each press stops at the frame its state holds, so the walk
takes as long as the game does. The UP presses on the new game question have no state: they are
counted. Waits have real-time deadlines even when the frame rate changes. Every xbe-drive call
and its reply go to the log. The drive scripts import this module and start the game themselves.
Run alone, it walks the game that already runs as process N.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

REPO = Path(__file__).resolve().parent.parent
DRIVE = REPO / "sdk" / "tools" / "xbe-drive.py"
STATES = Path(os.environ.get("URBZ_STATES") or REPO / "tools" / "states.toml").resolve()
BRIDGE_SECONDS = 120
STOPPED_POLL_SECONDS = 0.5
PRESS_FRAMES = 8
GAP_FRAMES = 15


class WalkError(Exception):
    pass


@dataclass(frozen=True)
class Press:
    button: str
    state: str
    gap: float
    seconds: int


@dataclass(frozen=True)
class Wait:
    state: str
    seconds: int


@dataclass(frozen=True)
class Tap:
    button: str
    times: int


@dataclass(frozen=True)
class Hold:
    seconds: int


type Step = Press | Wait | Tap | Hold

TO_ROOM: tuple[Step, ...] = (
    Press("start", "title", 0.37, 120),
    Press("start", "main_menu", 1.5, 32),
    Press("a", "new_game", 1.5, 32),
    Press("a", "confirm_new_game", 1.5, 32),
    Tap("up", 5),
    Press("a", "select_urb", 5, 15),
    Press("a", "style_list", 1.5, 32),
    Wait("no_loading_screen", 10),
    Press("a", "cas_room", 2.5, 52),
    Hold(1),
)


class Bridge:
    def __init__(self, pid: int, log: TextIO, stopped: Callable[[], str | None]) -> None:
        self.pid = pid
        self.log = log
        self.stopped = stopped
        self.started = time.monotonic()

    def run(self, *words: str) -> tuple[int, str]:
        command = [sys.executable, str(DRIVE), *words, "--pid", str(self.pid)]
        if words[0] in ("press", "wait"):
            command += ["--states", str(STATES)]
        began = time.monotonic()
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        while True:
            try:
                out, err = proc.communicate(timeout=STOPPED_POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                if reason := self.stopped():
                    proc.kill()
                    proc.communicate()
                    self.note(words, began, None, reason)
                    raise WalkError(reason) from None
        reply = (out.strip() or err.strip()).replace("\n", " ")
        self.note(words, began, proc.returncode, reply)
        return proc.returncode, reply

    def note(self, words: tuple[str, ...], began: float, code: int | None, reply: str) -> None:
        at, took = began - self.started, time.monotonic() - began
        self.log.write(f"[{at:7.2f} s] xbe-drive {' '.join(words)}  ({took:.2f} s, exit {code})\n")
        self.log.write(f"  {reply}\n")
        self.log.flush()

    def call(self, *words: str) -> dict[str, Any]:
        code, reply = self.run(*words)
        if reason := self.stopped():
            raise WalkError(reason)
        if code != 0:
            raise WalkError(f"xbe-drive {' '.join(words)} failed: {reply}")
        return json.loads(reply)

    def matched(self, *words: str) -> bool:
        return self.call(*words).get("matched") is True

    def connect(self) -> None:
        end = time.monotonic() + BRIDGE_SECONDS
        reply = ""
        while time.monotonic() < end:
            code, reply = self.run("status")
            if reason := self.stopped():
                raise WalkError(f"{reason} before its bridge answered")
            if code == 0:
                return
        raise WalkError(
            f"the bridge of process {self.pid} did not answer in {BRIDGE_SECONDS} s: {reply}"
        )

    def frame(self, out: Path) -> None:
        self.call("frame", str(out))


def take(bridge: Bridge, step: Step) -> str:
    match step:
        case Wait(state, seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if bridge.matched("wait", "--until", state, "--frames", "30"):
                    return state
            raise WalkError(f"state {state} did not match in {seconds} s")
        case Press(button, state, gap, seconds):
            end = time.monotonic() + seconds
            n = 0
            while time.monotonic() < end:
                n += 1
                if bridge.matched("press", button, "--frames", str(PRESS_FRAMES), "--until", state):
                    return f"{state} after {n} presses of {button}"
                next_press = min(end, time.monotonic() + gap)
                while time.monotonic() < next_press:
                    if bridge.matched("wait", "--until", state, "--frames", str(GAP_FRAMES)):
                        return f"{state} after {n} presses of {button}"
            raise WalkError(f"state {state} did not match in {seconds} s after {n} presses")
        case Tap(button, times):
            for _ in range(times):
                bridge.call("press", button, "--frames", str(PRESS_FRAMES))
                time.sleep(0.25)
            return f"{times} presses of {button}"
        case Hold(seconds):
            time.sleep(seconds)
            return f"{seconds} s with no button"


def walk(bridge: Bridge, steps: Iterable[Step]) -> None:
    bridge.connect()
    for step in steps:
        done = take(bridge, step)
        print(f"  [{time.monotonic() - bridge.started:6.1f} s] {done}", flush=True)


def walk_to_room(
    pid: int, log: Path, stopped: Callable[[], str | None], frame: Path | None = None
) -> bool:
    try:
        with log.open("w", encoding="utf-8") as out:
            bridge = Bridge(pid, out, stopped)
            walk(bridge, TO_ROOM)
            if frame:
                bridge.frame(frame)
    except WalkError as failure:
        print(f"FAIL: walk to the Create-an-Urb room: {failure}", flush=True)
        return False
    print("PASS: Create-an-Urb room", flush=True)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pid", type=int, required=True, help="the process of the game")
    parser.add_argument("--log", type=Path, required=True, help="the file for xbe-drive calls")
    args = parser.parse_args()
    return 0 if walk_to_room(args.pid, args.log, lambda: None) else 1


if __name__ == "__main__":
    sys.exit(main())
