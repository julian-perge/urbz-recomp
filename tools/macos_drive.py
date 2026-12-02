#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""Drives the native macOS build of The Urbz for tools/check_macos.sh.

scene  Walks from the boot movies to the Create-an-Urb room with scripted pad pulses (URBZ_STEP)
       and checks that the frame presented there is a lit 3D scene.
pad    Attaches the SDK's virtual SDL gamepad (XBE_VIRTUAL_PAD) and checks that START from that
       pad alone takes the game from the title to the main menu.

The driver reads the game's own frame captures (XBE_CAPTURE_DIR, XBE_CAPTURE_EVERY). The number of
draw calls in a captured frame tells the screens apart.
"""
import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

# Draw calls per frame, measured on the USA disc: boot movies 1 to 6, title 9 to 24, main menu 54,
# the dialogs after it 190 to 217, the style list 528, the Create-an-Urb room 585.
MOVIE_MAX_DRAWS = 6
TITLE_MAX_DRAWS = 30
MENU_MIN_DRAWS = 40
DIALOG_MIN_DRAWS = 150
SCENE_MIN_DRAWS = 550

MIN_LIT_FRACTION = 0.50  # share of pixels with luma above 24
MIN_COLOURS = 1000

DRAW_RE = re.compile(r"^\d+ draw ", re.M)
TRAP_RE = re.compile(r"guest trap|signal \d+ on guest thread|failed to start|could not reserve")
OTHER_PAD_RE = re.compile(r"input: controller \d+ plugged in: (?!XBE virtual pad)(.*)")
# Switches from the caller's shell that would press buttons on their own.
SCRUBBED = ("URBZ_AUTOSTART", "URBZ_STEP", "XBE_VIRTUAL_PAD", "XBE_VK_DEBUG")


def say(text):
    print(text, flush=True)


class Game:
    def __init__(self, binary, stage, env):
        self.stage = Path(stage).resolve()
        allowed = (Path(__file__).resolve().parent.parent / "out" / "check").resolve()
        if self.stage == allowed or not self.stage.is_relative_to(allowed):
            raise SystemExit(f"refusing to wipe a stage folder that is not inside {allowed}: {self.stage}")
        if self.stage.exists():
            shutil.rmtree(self.stage)
        (self.stage / "cap").mkdir(parents=True)
        binary = Path(binary).resolve()
        shutil.copy2(binary, self.stage / binary.name)
        os.symlink(Path("assets").resolve(), self.stage / "assets")
        (self.stage / "settings.toml").write_text(
            'display_mode = "windowed"\nwidth = 1280\nheight = 960\nfps_cap = 60\nvsync = true\n')
        self.log = self.stage / "run.log"
        full = {k: v for k, v in os.environ.items() if k not in SCRUBBED}
        full.update(XBE_MUTE="1", XBE_CAPTURE_DIR=str(self.stage / "cap"), XBE_CAPTURE_EVERY="60")
        full.update(env)
        self.out = open(self.log, "w")
        self.proc = subprocess.Popen([str(self.stage / binary.name)], cwd=self.stage, env=full,
                                     stdout=self.out, stderr=subprocess.STDOUT)

    def close(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.out.close()

    def text(self):
        return self.log.read_text(errors="replace")

    def alive(self):
        return self.proc.poll() is None and not TRAP_RE.search(self.text())

    def captures(self):
        return sorted(d for d in (self.stage / "cap").iterdir() if (d / "final.bmp").exists())

    def draws(self):
        """Draw calls of the newest finished capture, or -1 before the first one."""
        done = self.captures()
        # The newest folder can still be in writing, so the one before it is read.
        if len(done) < 2:
            return -1
        return len(DRAW_RE.findall((done[-2] / "frame.txt").read_text(errors="replace")))

    def wait_draws(self, want, timeout, press=None):
        """Waits until want(draws) holds. press() runs every 3 s while it does not."""
        end = time.monotonic() + timeout
        last_press = 0.0
        while time.monotonic() < end:
            if not self.alive():
                return False
            d = self.draws()
            if d >= 0 and want(d):
                return True
            if press and time.monotonic() - last_press >= 3.0:
                press()
                last_press = time.monotonic()
            time.sleep(0.5)
        return False


class StepPad:
    """The game's own scripted pad: one token in a file is one burst of button pulses."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.write_text("NONE\n")

    def press(self, token, hold=0.6):
        self.path.write_text(token + "\n")
        time.sleep(hold)
        self.path.write_text("NONE\n")
        time.sleep(0.3)


def frame_ok(bmp, png):
    img = Image.open(bmp).convert("RGB")
    img.save(png)
    small = img.resize((160, 120))
    raw = small.tobytes()
    px = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
    lit = sum(1 for r, g, b in px if 0.299 * r + 0.587 * g + 0.114 * b > 24) / len(px)
    colours = len(set(px))
    say(f"  frame {png}: lit {lit:.2f}, {colours} colours")
    return lit >= MIN_LIT_FRACTION and colours >= MIN_COLOURS


def to_title(game, press_start):
    if not game.wait_draws(lambda d: MOVIE_MAX_DRAWS < d <= TITLE_MAX_DRAWS, 90, press_start):
        return False
    # The title takes input a few seconds after it appears.
    time.sleep(7)
    return game.alive()


def scene(args):
    step = Path(args.stage).resolve().parent / "step.txt"
    pad = StepPad(step)
    game = Game(args.bin, args.stage, {"URBZ_STEP": str(step)})
    try:
        if not to_title(game, lambda: pad.press("START")):
            say("FAIL: the title screen did not appear")
            return 1
        say("PASS: title screen")
        if not game.wait_draws(lambda d: d >= MENU_MIN_DRAWS, 30, lambda: pad.press("START")):
            say("FAIL: START did not open the main menu")
            return 1
        say("PASS: main menu")
        time.sleep(2)
        pad.press("A")  # 1 Player
        if not game.wait_draws(lambda d: d >= DIALOG_MIN_DRAWS, 30):
            say("FAIL: the new game dialog did not open")
            return 1
        time.sleep(3)
        pad.press("A")  # new game
        time.sleep(4)
        pad.press("UP")  # the confirm dialog starts on No
        pad.press("A")
        time.sleep(6)
        # Add an Urb, Create Urb, the first style: one A each.
        if not game.wait_draws(lambda d: d >= SCENE_MIN_DRAWS, 60, lambda: pad.press("A")):
            say(f"FAIL: the Create-an-Urb room did not load (last frame had {game.draws()} draws)")
            return 1
        time.sleep(3)
        shot = game.captures()[-2]
        draws = len(DRAW_RE.findall((shot / "frame.txt").read_text(errors="replace")))
        say(f"PASS: Create-an-Urb room, {draws} draws in the frame")
        Path(args.evidence).mkdir(parents=True, exist_ok=True)
        if not frame_ok(shot / "final.bmp", Path(args.evidence) / "scene.png"):
            say("FAIL: the frame in the Create-an-Urb room is dark or flat")
            return 1
        say("PASS: the frame is lit")
        return 0
    finally:
        game.close()
        if Path(args.evidence).exists():
            shutil.copy2(game.log, Path(args.evidence) / "scene.log")


def pad(args):
    stage = Path(args.stage).resolve()
    state = stage.parent / "virtual_pad.txt"
    state.write_text("seq=0 buttons=\n")
    step = stage.parent / "step.txt"
    walk = StepPad(step)
    game = Game(args.bin, args.stage, {"XBE_VIRTUAL_PAD": str(state), "URBZ_STEP": str(step)})
    seq = 0

    def send(buttons):
        nonlocal seq
        seq += 1
        state.write_text(f"seq={seq} buttons={buttons}\n")
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if f"input: virtual pad seq={seq} " in game.text() + " ":
                return True
            time.sleep(0.1)
        return False

    try:
        end = time.monotonic() + 20
        while time.monotonic() < end and "input: virtual pad attached" not in game.text():
            time.sleep(0.2)
        if "input: virtual pad attached" not in game.text():
            say("FAIL: SDL attached no virtual gamepad")
            return 1
        say("PASS: virtual gamepad attached")
        if "plugged in: XBE virtual pad" not in game.text():
            say("FAIL: the runtime did not open the virtual gamepad as a controller")
            return 1
        say("PASS: the runtime opened it as a controller")
        # The scripted pad only skips the boot movies. From the title on, the virtual gamepad is the one input.
        if not to_title(game, lambda: walk.press("START")):
            say("FAIL: the title screen did not appear")
            return 1
        walk.path.write_text("NONE\n")
        time.sleep(1)
        if game.draws() >= MENU_MIN_DRAWS:
            say("FAIL: the main menu opened before the virtual gamepad pressed START")
            return 1

        if other := OTHER_PAD_RE.search(game.text()):
            say(f"FAIL: another controller is plugged in ({other.group(1).strip()}), so START can come from it")
            return 1
        # The title must hold with no input, or the menu could open by itself.
        time.sleep(8)
        if game.draws() >= MENU_MIN_DRAWS:
            say("FAIL: the main menu opened with no input")
            return 1
        sent = []

        def start():
            sent.append(send("start"))
            time.sleep(0.3)
            send("")

        if not game.wait_draws(lambda d: d >= MENU_MIN_DRAWS, 30, start):
            say("FAIL: START from the virtual gamepad did not open the main menu")
            return 1
        if not any(sent):
            say("FAIL: the runtime logged no START state of the virtual gamepad")
            return 1
        say(f"PASS: START from the virtual gamepad opened the main menu ({game.draws()} draws)")
        return 0
    finally:
        game.close()
        if Path(args.evidence).exists():
            shutil.copy2(game.log, Path(args.evidence) / "pad.log")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["scene", "pad"])
    ap.add_argument("--bin", required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--evidence", required=True)
    args = ap.parse_args()
    Path(args.evidence).mkdir(parents=True, exist_ok=True)
    Path(args.stage).parent.mkdir(parents=True, exist_ok=True)
    sys.exit(scene(args) if args.mode == "scene" else pad(args))


if __name__ == "__main__":
    main()
