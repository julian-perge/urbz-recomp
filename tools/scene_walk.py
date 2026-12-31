#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Walk The Urbz from its start into the Create-an-Urb room.

  scene_walk.py --pid N --log FILE

The walk talks to the game through its bridge (the game runs with XBE_BRIDGE=1) with
recomp bridge of the SDK. It presses and waits until the named states of tools/states.toml hold, or
those of the file URBZ_STATES names. Each press stops at the frame its state holds, so the walk
takes as long as the game does. The UP presses on the new game question have no state: they are
counted. Waits have real-time deadlines even when the frame rate changes. Every bridge call
and its reply go to the log. The drive scripts import this module and start the game themselves.
Run alone, it walks the game that already runs as process N.
"""

import argparse
import functools
import json
import os
import re
import statistics
import struct
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, TextIO

import camera_check as camera

REPO = Path(__file__).resolve().parent.parent
STATES = Path(os.environ.get("URBZ_STATES") or REPO / "tools" / "states.toml").resolve()
BRIDGE_SECONDS = 120
BRIDGE_POLL_SECONDS = 0.05
STOPPED_POLL_SECONDS = 0.5
PRESS_FRAMES = 8
GAP_FRAMES = 15
ICON_LINE = "icon: title image 128x128"
# A Linux desktop such as GNOME on Wayland does not let a window set its icon. The owner accepted
# this line there on 2026-12-29 (https://github.com/julian-perge/bustinout-recomp/issues/191).
NO_ICON_PROTOCOL_LINE = (
    "icon: none, wayland: cannot set icon; required xdg_toplevel_icon_v1 protocol not supported"
)
# These two limits belong to https://github.com/julian-perge/bustinout-recomp/issues/176.
CURSOR_SECONDS = 5
QUIT_SECONDS = 8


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


@functools.cache
def client() -> Path:
    """The program recomp of the SDK, built once for each run of a check.

    A walk starts it for each step, and blood run looks at every source each time.
    """
    out = REPO / "out" / ("recomp.exe" if os.name == "nt" else "recomp")
    out.parent.mkdir(exist_ok=True)
    for command in (
        ["blood", "pkg", "fetch"],
        ["blood", "--frozen", "build", "recomp.main", "-o", str(out)],
    ):
        try:
            done = subprocess.run(
                command, cwd=REPO / "sdk", capture_output=True, text=True, check=False
            )
        except FileNotFoundError:
            raise WalkError("blood is not on PATH") from None
        if done.returncode != 0:
            if os.name == "nt" and "errno 13" in done.stderr:
                raise WalkError(f"{out} cannot be built, because another check runs it")
            raise WalkError(f"{' '.join(command)} failed: {done.stderr.strip()}")
    return out


def build_client_before_the_game() -> None:
    try:
        client()
    except WalkError as failure:
        raise SystemExit(f"FAIL: {failure}") from None


class Bridge:
    def __init__(self, pid: int, log: TextIO, stopped: Callable[[], str | None]) -> None:
        self.pid = pid
        self.log = log
        self.stopped = stopped
        self.started = time.monotonic()

    def run(self, *words: str) -> tuple[int, str]:
        command = [str(client()), "bridge", *words, "--pid", str(self.pid)]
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
        self.log.write(
            f"[{at:7.2f} s] recomp bridge {' '.join(words)}  ({took:.2f} s, exit {code})\n"
        )
        self.log.write(f"  {reply}\n")
        self.log.flush()

    def call(self, *words: str) -> dict[str, Any]:
        code, reply = self.run(*words)
        if reason := self.stopped():
            raise WalkError(reason)
        if code != 0:
            raise WalkError(f"recomp bridge {' '.join(words)} failed: {reply}")
        return json.loads(reply)

    def matched(self, *words: str) -> bool:
        return self.call(*words).get("matched") is True

    def connect(self) -> None:
        client()
        end = time.monotonic() + BRIDGE_SECONDS
        reply = ""
        while time.monotonic() < end:
            code, reply = self.run("status")
            if reason := self.stopped():
                raise WalkError(f"{reason} before its bridge answered")
            if code == 0:
                return
            time.sleep(BRIDGE_POLL_SECONDS)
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


SPEED_RE = re.compile(r"speed: ([\d.]+) game seconds per second at ([\d.]+) fps")
LIMITS = {
    60: "60",
    30: "30",
    120: "120",
    144: "144",
    240: "240",
    1: "Your display's rate",
    0: "No limit",
}


def hud_clock(game: camera.Game) -> int:
    # src/game/hud_state.cpp: hour and minute of the HUD clock. The next word counts
    # seconds, from 0 to 59 before the minute changes. Read them in one bridge reply.
    clock = game.u32(0x2EDF60)
    raw = bytes.fromhex(game.ask("read", hex(clock + 0x14), "14")["bytes"])
    hour, minute, second = struct.unpack("<H8xHH", raw)
    if hour >= 24 or minute >= 60 or second >= 60:
        raise WalkError(f"invalid HUD clock {hour}:{minute}:{second}")
    return hour * 3600 + minute * 60 + second


def sound_clock(game: camera.Game) -> tuple[int, float]:
    # sub_000FB840 adds 1 at +0x34 in each update of the sound scripts.
    return game.u32(game.u32(0x2EE088) + 0x34), time.monotonic()


def clock_rate(game: camera.Game) -> float:
    """Count HUD minutes over 40 seconds of play, omitting messages and their dismissal."""
    elapsed = advanced = 0.0
    last = moved = time.monotonic()
    end = last + 90
    previous = None
    while elapsed < 40:
        if time.monotonic() > end:
            raise WalkError("the city HUD was not available for 40 seconds")
        if camera.message(game):
            previous = None
            camera.dismiss(game)
        elif not camera.hud_visible(game):
            previous = None
        else:
            current = hud_clock(game)
            now = time.monotonic()
            if previous is not None:
                delta = (current - previous) % 86400
                advanced += delta
                elapsed += now - last
                if delta:
                    moved = now
                elif now - moved > 2:
                    raise WalkError("the HUD clock stood still")
            else:
                moved = now
            previous, last = current, now
        time.sleep(0.1)
    if not advanced:
        raise WalkError("the HUD clock did not advance")
    return advanced / 60 / elapsed


def set_limit(log: Path, panel: Path, cap: int) -> int:
    """Return the log offset after the panel applies the limit."""
    mark = log.stat().st_size
    with panel.open("a", encoding="utf-8", newline="\n") as out:
        out.write(f"open\nfps_cap={cap}\nvsync=0\napply\nclose\n")
    end = time.monotonic() + 5
    while time.monotonic() < end:
        time.sleep(0.1)
        with log.open("rb") as stream:
            stream.seek(mark)
            applied = stream.read()
            if b"unknown panel command" in applied:
                break
            if b"panel command close" in applied:
                return stream.tell()
    raise WalkError(f"panel did not apply {LIMITS[cap]}")


def speed(pid: int, panel: Path, evidence: Path) -> int:
    """Check the city clock and each complete SDK interval at every panel limit."""
    try:
        game = camera.Game(pid)
        log = Path(game.ask("status")["log"])
        # Advance through the Power Social tutorial until the city HUD appears.
        end = time.monotonic() + 120
        while not camera.hud_visible(game):
            if time.monotonic() > end:
                raise WalkError("the city HUD never appeared")
            game.tap("a")
        baseline = 0.0
        passed = True
        print(
            "Limit | fps | HUD minutes/s | game seconds/s (min to max) | sound script steps/s",
            flush=True,
        )
        for cap, label in LIMITS.items():
            mark = set_limit(log, panel, cap)
            with log.open("rb") as stream:
                stream.seek(mark)
                ticks, began = sound_clock(game)
                rate = clock_rate(game)
                last_ticks, ended = sound_clock(game)
                # The first speed line can include frames from the previous limit.
                rows = SPEED_RE.findall(stream.read().decode(errors="replace"))[1:]
            if not rows:
                raise WalkError(f"no full speed interval at {label}")
            steps = [float(step) for step, _ in rows]
            fps = statistics.fmean(float(f) for _, f in rows)
            if cap == 60:
                baseline = rate
            sound = (last_ticks - ticks) / (ended - began)
            console_fps = statistics.fmean(min(float(f), 60) for _, f in rows)
            good = (
                abs(rate - baseline) <= 0.05 * baseline
                and all(0.99 <= s <= 1.01 for s in steps)
                # https://github.com/julian-perge/urbz-recomp/issues/119
                and abs(sound - console_fps) <= 0.05 * console_fps
            )
            passed &= good
            print(
                f"{'PASS' if good else 'FAIL'}: {label} | {fps:.1f} | {rate:.4f} | "
                f"{min(steps):.3f} to {max(steps):.3f} | {sound:.1f}",
                flush=True,
            )
        # The Urb walks into the apartment during the clock checks. Keep the camera
        # comparisons together so a change of room does not reframe a single limit.
        reference = None
        for cap in (60, 144, 240):
            set_limit(log, panel, cap)
            numbers = camera.measure(game)
            (evidence / f"camera-{cap}.json").write_text(
                json.dumps(asdict(numbers)) + "\n", encoding="utf-8"
            )
            if reference is None:
                reference = numbers
            else:
                passed &= camera.compare(numbers, reference)
        return 0 if passed else 1
    except (WalkError, camera.CheckError, camera.drive.DriveError, OSError) as failure:
        print(f"FAIL: speed: {failure}", flush=True)
        return 1


def icon_logged(text: str) -> bool:
    found = re.findall(r"icon: .*", text)
    if sys.platform == "linux" and NO_ICON_PROTOCOL_LINE in found:
        print(
            f"PASS: this desktop lets no window set its icon: {NO_ICON_PROTOCOL_LINE}", flush=True
        )
        return True
    if ICON_LINE not in found:
        why = f"it says {found}" if found else "it has no icon line, so the SDK is too old"
        print(f"FAIL: the log does not say '{ICON_LINE}': {why}", flush=True)
        return False
    print(f"PASS: log line: {ICON_LINE}", flush=True)
    return True


def cursor_follows_panel(shown: Callable[[], bool | None], send: Callable[..., bool]) -> bool:
    says = {
        True: "shown",
        False: "hidden",
        None: "not in the bridge status, so the SDK is too old",
    }
    for command, want in (("close", False), ("open", True), ("close", False)):
        if not send(command):
            print(f"FAIL: the game did not take the panel command {command}", flush=True)
            return False
        end = time.monotonic() + CURSOR_SECONDS
        while (got := shown()) is not want and time.monotonic() < end:
            time.sleep(0.1)
        if got is not want:
            print(
                f"FAIL: after the panel command {command} the mouse cursor is {says[got]}, "
                f"expected {says[want]}",
                flush=True,
            )
            return False
    print("PASS: the mouse cursor shows only while the settings panel is open", flush=True)
    return True


def quits(
    process: subprocess.Popen[bytes], send: Callable[..., bool], text: Callable[[], str]
) -> bool:
    began = time.monotonic()
    send("quit")
    try:
        code = process.wait(timeout=max(0.0, began + QUIT_SECONDS - time.monotonic()))
    except subprocess.TimeoutExpired:
        print(
            f"FAIL: the game still runs {QUIT_SECONDS} s after the panel command quit", flush=True
        )
        return False
    seconds = time.monotonic() - began
    logged = "Exit (0)" in text()
    good = code == 0 and logged and seconds <= QUIT_SECONDS
    print(
        f"{'PASS' if good else 'FAIL'}: the panel command quit ended the game in {seconds:.1f} s "
        f"with exit code {code}, and the log {'has' if logged else 'does not have'} 'Exit (0)'",
        flush=True,
    )
    return good


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pid", type=int, required=True, help="the process of the game")
    parser.add_argument("--log", type=Path, required=True, help="the file for the bridge calls")
    args = parser.parse_args()
    return 0 if walk_to_room(args.pid, args.log, lambda: None) else 1


if __name__ == "__main__":
    sys.exit(main())
