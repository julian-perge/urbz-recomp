#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Measure if the camera and the menus of The Urbz keep their speed at a frame rate.

  camera_check.py --pid N --out 60.json
  camera_check.py --pid N --out 120.json --base 60.json

The game runs with XBE_BRIDGE=1 and XBE_VIRTUAL_PAD=<file>, and stands in the city with
the HUD visible. Set the frame limit before each call. The check holds the right
stick for the same real time and reads from the memory of the game how far the camera zoomed and
turned. Then it holds DOWN in the pause menu and counts the moves. It talks through the bridge, and
holds the sticks through the file of the virtual pad, whose path it takes from the log of the game.

--out writes the numbers. --base compares them with the numbers of another run: each one must be
within the step of one frame of the slower run. A number that did not move fails too.
"""

import argparse
import importlib.util
import json
import re
import statistics
import struct
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

# HUDData and the HUD movie state are documented in src/game/hud_state.cpp.
HUD = 0x35A740
# 0x3C60A reads player one's camera, sub_0001FC20 changes distance, sub_0001F970 yaw.
CAMERA = 0x35A95C
# At 0x1F592 the update skips both stick handlers while the director owns the camera.
DIRECTOR = 0x35A9C8
DISTANCE = 0x450
YAW = 0x454
# sub_0001D530 resets the held direction's accumulator at each repeat.
DOWN_REPEAT = 0x3584D8 + 4

ZOOM_S = 0.12
TURN_S = 0.5
MENU_S = 1.0
MENU_HOLD_MAX_S = 1.05
# One hold can catch one frame more or less than its time, so the mean of these holds counts.
HOLDS = 5
MAX_REPEATS = 5
WAIT_S = 10
CAMERA_FRAMES = 1

PATH_RE = re.compile(r"input: virtual pad attached, states come from (.+)")
STATE_RE = re.compile(r"\[\s*([\d.]+)\] input: virtual pad seq=(\d+) ")


class CheckError(Exception):
    """The game is not in a state that the check can measure."""


class InterruptedHoldError(Exception):
    """The director or a message took control during a camera measurement."""


def load_drive() -> ModuleType:
    path = Path(__file__).resolve().parent.parent / "sdk" / "tools" / "xbe-drive.py"
    spec = importlib.util.spec_from_file_location("xbe_drive", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


drive = load_drive()


@dataclass(frozen=True)
class Numbers:
    fps: float
    zoom: float  # units of distance in ZOOM_S
    turn: float  # degrees in TURN_S
    menu_moves: float  # in MENU_S


class Game:
    def __init__(self, pid: int) -> None:
        self.session, _ = drive.choose(None, pid)
        log = Path(self.ask("status")["log"]).read_text(encoding="utf-8", errors="replace")
        if not (path := PATH_RE.search(log)):
            raise CheckError("the game has no virtual pad: start it with XBE_VIRTUAL_PAD=pad.txt")
        self.pad = Path(path[1].strip())
        self.seq = 0
        self.line = 0
        self.repeats = 0

    def ask(self, *words: str) -> dict[str, Any]:
        return drive.ask(self.session, list(words), WAIT_S)

    def u32(self, address: int) -> int:
        return struct.unpack("<I", self.read(address))[0]

    def f32(self, address: int) -> float:
        return struct.unpack("<f", self.read(address))[0]

    def read(self, address: int) -> bytes:
        return bytes.fromhex(self.ask("read", f"0x{address:x}", "4")["bytes"])

    def hold(self, state: str) -> float:
        """Give the virtual pad a state. Returns the time in the log at which the game took it."""
        # The game skips a state with the number of the one before, also from another run.
        self.seq = max(self.seq + 1, int(time.time() * 1000) % 10**9)
        self.pad.write_text(f"seq={self.seq} {state}\n", encoding="utf-8")
        end = time.monotonic() + WAIT_S
        while time.monotonic() < end:
            reply = self.ask("log", str(self.line))
            self.line = reply["next"]
            for line in reply["lines"]:
                if (taken := STATE_RE.match(line["text"])) and int(taken[2]) == self.seq:
                    return float(taken[1])
        raise CheckError(f"the game did not take a state from {self.pad}")

    def camera_busy(self) -> bool:
        director = self.u32(DIRECTOR)
        return bool(director and self.u32(director + 0x160)) or message(self)

    def require_control(self) -> None:
        if self.camera_busy():
            raise InterruptedHoldError

    def wait_in_control(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        self.require_control()
        while (remaining := end - time.monotonic()) > 0:
            time.sleep(min(0.01, remaining))
            self.require_control()

    def hold_for(self, state: str, seconds: float) -> float:
        """Time the stick hold, checking for a takeover even if it ends before release."""
        began = self.hold(state)
        self.wait_in_control(seconds)
        return self.hold("buttons=") - began

    def tap(self, button: str) -> None:
        self.ask("press", button, "8")
        self.ask("press", "none", "30")

    def fps(self) -> float:
        before = self.ask("status")
        time.sleep(1)
        after = self.ask("status")
        return (after["frames"] - before["frames"]) / (after["uptime_s"] - before["uptime_s"])


def message(game: Game) -> bool:
    return game.u32(game.u32(HUD) + 0xE0) in (1, 2)


def hud_visible(game: Game) -> bool:
    flags = game.read(game.u32(HUD) + 0xE4)
    return bool(flags[1]) and flags[2] == 2


def dismiss(game: Game) -> None:
    end = time.monotonic() + WAIT_S
    while message(game):
        if time.monotonic() > end:
            raise CheckError("A did not close the message")
        game.tap("a")


def zoomed(game: Game, camera: int) -> float:
    """How far the camera moves away from the nearest view while the stick is held for ZOOM_S."""
    nearest = game.f32(game.u32(camera + 8) + 8)
    game.hold("ry=-32768")
    end = time.monotonic() + WAIT_S
    while game.f32(camera + DISTANCE) != nearest:
        game.require_control()
        if time.monotonic() > end:
            raise CheckError("the camera did not zoom in to its nearest view")
    game.hold("buttons=")
    game.wait_in_control(0.25)  # give the stick the same neutral time at each limit
    held = game.hold_for("ry=32767", ZOOM_S)
    game.ask("press", "none", "4")
    return (game.f32(camera + DISTANCE) - nearest) * ZOOM_S / held


def turned(game: Game, camera: int) -> float:
    """How many degrees the camera turns while the stick is held for TURN_S."""
    # The game drops the rest of the step that passes 0 or 360 degrees.
    before = game.f32(camera + YAW)
    way = 1 if before < 180 else -1
    held = game.hold_for(f"rx={32767 * way}", TURN_S)
    game.ask("press", "none", "4")
    return abs(game.f32(camera + YAW) - before) * TURN_S / held


def menu_moves(game: Game) -> int:
    """Count repeats of DOWN while the pause menu is open."""
    game.tap("start")
    end = time.monotonic() + WAIT_S
    while game.read(game.u32(HUD) + 0xE4)[1]:
        if time.monotonic() > end:
            raise CheckError("START did not open the pause menu")
        time.sleep(0.05)
    last, moves = 0, 0
    began = game.hold("buttons=dpdown")
    end = time.monotonic() + MENU_S
    while time.monotonic() < end:
        now = game.u32(DOWN_REPEAT)
        moves += now < last
        last = now
        time.sleep(0.005)
    held = game.hold("buttons=") - began
    if held > MENU_HOLD_MAX_S:
        raise CheckError(f"DOWN was held for {held:.2f} s and not for {MENU_S} s")
    game.tap("b")
    end = time.monotonic() + WAIT_S
    while not hud_visible(game):
        if time.monotonic() > end:
            raise CheckError("B did not close the pause menu")
        time.sleep(0.05)
    return moves


def measure(game: Game) -> Numbers:
    camera = game.u32(CAMERA)
    if not camera or not game.u32(HUD) or not hud_visible(game):
        raise CheckError("the game is not in the city with its HUD visible")

    def mean_of(how_far: Callable[[Game, int], float]) -> float:
        moves = []
        before = game.repeats
        while len(moves) < HOLDS:
            deadline = time.monotonic() + 20
            while game.camera_busy():
                if time.monotonic() > deadline:
                    raise CheckError("the player did not regain control of the camera")
                dismiss(game)
                time.sleep(0.05)
            try:
                move = how_far(game, camera)
                game.require_control()
            except InterruptedHoldError:
                game.hold("buttons=")
                game.repeats += 1
                if game.repeats > MAX_REPEATS:
                    raise CheckError(f"{game.repeats} interrupted camera holds") from None
                continue
            moves.append(move)
        print(f"Camera holds: {moves}, repeated {game.repeats - before}", flush=True)
        return statistics.fmean(moves)

    # The game can reframe the camera as the Urb walks through a doorway.
    # Wait for the target position at camera + 0x444 to settle before the first hold.
    end = time.monotonic() + 20
    while True:
        dismiss(game)
        target = game.ask("read", hex(camera + 0x444), "12")["bytes"]
        time.sleep(1)
        if target == game.ask("read", hex(camera + 0x444), "12")["bytes"]:
            break
        if time.monotonic() > end:
            raise CheckError("the camera target did not settle")
    try:
        numbers = Numbers(game.fps(), mean_of(zoomed), mean_of(turned), menu_moves(game))
    finally:
        game.hold("buttons=")
    if min(numbers.zoom, numbers.turn, numbers.menu_moves) <= 0:
        raise CheckError(f"no motion: {numbers}")
    return numbers


def compare(now: Numbers, base: Numbers) -> bool:
    """Each number is within the step of one frame of the slower run."""
    frame = 1 / min(now.fps, base.fps)
    same = True
    for name, here, there, step in (
        ("zoom", now.zoom, base.zoom, CAMERA_FRAMES * base.zoom / ZOOM_S * frame),
        ("turn", now.turn, base.turn, CAMERA_FRAMES * base.turn / TURN_S * frame),
        ("menu moves", now.menu_moves, base.menu_moves, CAMERA_FRAMES),
    ):
        good = here > 0 and there > 0 and abs(here - there) <= step
        same &= good
        print(
            f"{'PASS' if good else 'FAIL'}: {name}: {here:.2f} at {now.fps:.0f} fps, {there:.2f} "
            f"at {base.fps:.0f} fps, one frame is {step:.2f}",
            flush=True,
        )
    return same


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pid", type=int, required=True, help="the process of the game")
    parser.add_argument("--out", type=Path, help="write the numbers to this file")
    parser.add_argument("--base", type=Path, help="compare with the numbers in this file")
    args = parser.parse_args()
    try:
        numbers = measure(Game(args.pid))
    except (CheckError, drive.DriveError, OSError) as failure:
        print(f"FAIL: camera check: {failure}", flush=True)
        return 1
    text = json.dumps(asdict(numbers))
    print(text, flush=True)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    if args.base:
        base = Numbers(**json.loads(args.base.read_text(encoding="utf-8")))
        return 0 if compare(numbers, base) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
