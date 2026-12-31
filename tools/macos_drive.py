#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow", "pyobjc-framework-Quartz; sys_platform == 'darwin'"]
# ///
"""Drives the native macOS build of The Urbz for tools/check_macos.sh.

speed  Measures the city clock, camera and pause menu at different frame rates.
scene  Walks from the boot movies to the Create-an-Urb room through the game's bridge
       (tools/scene_walk.py) and checks that the frame presented there is a lit 3D scene.
pad    Attaches the SDK's virtual SDL gamepad (XBE_VIRTUAL_PAD) and checks that START from that
       pad alone takes the game from the title to the main menu.
firststart  Runs the game as a player gets it: the executable and the compiler folder, with no
       game code library. Checks that it builds the library from assets/ behind its progress
       window, starts on A from the gamepad, reaches the Create-an-Urb room, and builds nothing
       on the second start.
interrupt   Stops the first-start build with a quit and then with a kill, and checks that the
       start after each carries on from the files that were done. Checks that a default.xbe
       that is not the one the game was made from makes the game ask, and build nothing.
launcherstart  Needs an app. Clicks through the launcher of the game with the script that
       windows_drive.py has, builds the game code after PLAY and walks into the Create-an-Urb room.
       Checks that the second PLAY builds nothing and that the signature of the app stays valid.
tools  Needs an app. Hides Apple's developer tools and Homebrew from it. Checks that the app builds
       the game code and starts the game without them.
update  Changes files of the compiler folder after a first start, as a newer release does when it
       is unpacked over the game, and gives them an old date. Checks that the game builds again
       what changed: one file for a new build of the executable, every file for a changed header.
display  Walks to the Create-an-Urb room and changes the aspect ratio, ultrawide and resolution rows
       of the F1 panel there (URBZ_PANEL). Checks the place and size of the picture in the window
       after each change (XBE_CAPTURE_PRESENT), that the panel has no HDR row and names fps_cap = 1
       as RecompLauncher does, that an hdr setting is logged as without effect, and that Save writes
       the rows to settings.toml and keeps the HDR keys.

--bin is the program that build.sh made, or the one in the app that release.sh packed. An app gets a
folder for its data in the stage (RECOMPLAUNCHER_DATA), as RecompLauncher gives it one.

URBZ_SETTINGS holds lines that every mode but display and launcherstart adds to the settings.toml of
its runs, for example URBZ_SETTINGS='aspect_ratio = "21:9"'. launcherstart starts with no settings,
as a player does.

Each walk into the Create-an-Urb room runs the game with XBE_BRIDGE=1 and waits for the named states
of tools/states.toml, or of the file that URBZ_STATES names. Its calls go to <name>-walk.log in the
evidence folder. After the room, ab and verify press with scripted pad pulses (URBZ_STEP), and so
does pad, which runs without the bridge. There the driver reads the game's own frame captures
(XBE_CAPTURE_DIR, XBE_CAPTURE_EVERY), and the number of draw calls in a captured frame tells the
screens apart.
"""

import argparse
import importlib
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

import numpy as np
import scene_walk
import windows_drive
from numpy.typing import NDArray
from PIL import Image

type Picture = NDArray[np.int_]
type PerfSample = dict[str, float]

# Draw calls per frame, measured on the USA disc: boot movies 1 to 6, title 9 to 24, main menu 54,
# the style list 528, the Create-an-Urb room 585.
MOVIE_MAX_DRAWS = 6
TITLE_MAX_DRAWS = 30
MENU_MIN_DRAWS = 50
SCENE_MIN_DRAWS = 570
SCENE_BELOW_DRAWS = 600
HAIR_MAX_DRAWS = 450
CITY_MIN_DRAWS = 700

MIN_LIT_FRACTION = 0.60  # share of pixels with luma above 24
MIN_COLOURS = 4000

DRAW_RE = re.compile(r"^\d+ draw ", re.MULTILINE)
TRAP_RE = re.compile(r"guest trap|signal \d+ on guest thread|failed to start|could not reserve")
OTHER_PAD_RE = re.compile(r"input: controller \d+ plugged in: (?!XBE virtual pad)(.*)")
SCRUBBED = (
    "URBZ_AUTOSTART",
    "URBZ_STEP",
    "XBE_BRIDGE",
    "XBE_VIRTUAL_PAD",
    "XBE_VK_DEBUG",
    "XBE_NO_STATE_DIRTY",
    "XBE_NO_DRAW_REUSE",
    "XBE_STATE_VERIFY",
)
# The colours of the first-start window (sdk/runtime/app/game_code_sdl.cpp).
BAR_FULL = (145, 158, 130)
BAR_EMPTY = (28, 33, 26)


WINDOW_SETTINGS = (
    'display_mode = "windowed"\nwidth = {width}\nheight = {height}\nfps_cap = 60\nvsync = true\n'
)


def written_at(folder: Path) -> int:
    return folder.stat().st_mtime_ns


def say(text: str) -> None:
    print(text, flush=True)


class Game:
    """One run of the built game in a stage folder.

    code says where the game code comes from: "library" stages the library that build.sh made,
    "compiler" stages the compiler folder alone, so the game builds the library at its start. An app
    has no library to stage, so for "library" it builds one with --prepare first.
    keep runs the game again in the folder of an earlier run, with what that run left there.
    xbe puts these bytes in the stage as assets/default.xbe, in place of the owner's game files.
    prefix is a command that runs the game.
    """

    def __init__(
        self,
        binary: Path | str,
        stage: Path | str,
        env: dict[str, str],
        code: str = "library",
        keep: bool = False,
        log: str = "run.log",
        xbe: bytes | None = None,
        prefix: tuple[str, ...] = (),
        settings: str | None = None,
        launcher_script: str | None = None,
        ready_page: bool = False,
    ) -> None:
        self.stage = Path(stage).resolve()
        allowed = (Path(__file__).resolve().parent.parent / "out" / "check").resolve()
        if self.stage == allowed or not self.stage.is_relative_to(allowed):
            raise SystemExit(
                f"refusing to wipe a stage folder that is not inside {allowed}: {self.stage}"
            )
        binary = Path(binary).resolve()
        self.app = next((p for p in binary.parents if p.suffix == ".app"), None)
        # what the game writes: beside the executable, and for an app in its data folder
        self.data = self.stage
        self.exe = self.stage / binary.name
        code_folder, work = self.stage, self.stage / "compiler" / "work"
        if self.app:
            self.data = self.stage / "data"
            self.exe = self.stage / binary.relative_to(self.app.parent)
            code_folder, work = self.data / "build", self.data / "cache" / "work"
        suffix = ".so" if sys.platform == "linux" else ".dylib"
        self.library = code_folder / (binary.name + suffix)
        self.stamp = code_folder / (binary.name + "_built.txt")
        self.work = work / binary.name
        if not keep:
            shutil.rmtree(self.stage, ignore_errors=True)
            (self.stage / "cap").mkdir(parents=True)
            self.data.mkdir(exist_ok=True)
            if self.app:
                shutil.copytree(self.app, self.stage / self.app.name, symlinks=True)
                (self.stage / "assets").symlink_to(Path("assets").resolve())
            else:
                self.fill(binary, code, xbe)
            if launcher_script is None:
                self.write_settings(settings, ready_page)
        self.log = self.stage / log
        full = {k: v for k, v in os.environ.items() if k not in SCRUBBED}
        full.update(
            XBE_MUTE="1",
            XBE_CAPTURE_DIR=str(self.stage / "cap"),
            XBE_CAPTURE_EVERY="60",
            SDL_MAC_BACKGROUND_APP="1",
            SDL_WINDOW_ACTIVATE_WHEN_SHOWN="0",
        )
        if self.app:
            full["RECOMPLAUNCHER_DATA"] = str(self.data)
        command = [*prefix, str(self.exe)]
        if self.app and code == "library":
            prepare = [*command, "--prepare", f"--game={self.stage / 'assets'}"]
            if subprocess.run(prepare, env=full, stdout=subprocess.DEVNULL, check=False).returncode:
                raise SystemExit(f"FAIL: the app did not build its code: {self.data / 'logs'}")
        if launcher_script is None and not ready_page:
            full["XBE_SKIP_LAUNCHER"] = "1"
        else:
            full.pop("XBE_SKIP_LAUNCHER", None)
        if launcher_script is not None:
            script = self.stage / "launcher.txt"
            script.write_text(launcher_script)
            full["XBE_LAUNCHER_SHOTS"] = str(self.stage)
            command += ["--launcher-script", str(script)]
        full.update(env)
        if "XBE_BRIDGE" in full:
            scene_walk.build_client_before_the_game()
        self.out = self.log.open("w", encoding="utf-8")
        self.proc: subprocess.Popen[bytes] = subprocess.Popen(
            command, cwd=self.stage, env=full, stdout=self.out, stderr=subprocess.STDOUT
        )

    def fill(self, binary: Path, code: str, xbe: bytes | None) -> None:
        """Puts the program that build.sh made into the stage folder.

        The game looks for its hard disk, logs and settings beside the executable.
        """
        shutil.copy2(binary, self.exe)
        built = binary.with_name(self.library.name)
        if code == "library":
            if not built.exists():
                raise SystemExit(f"FAIL: no game code library at {built}: run ./build.sh")
            # After the executable: a library without a stamp is current only when it is the newer
            # of the two.
            shutil.copy2(built, self.library)
        else:
            compiler = binary.parent / "compiler"
            if not (compiler / "xbe_recomp").exists():
                raise SystemExit(f"FAIL: no compiler folder at {compiler}: run ./build.sh")
            # without what a first start of the built game itself left there
            shutil.copytree(
                compiler, self.stage / "compiler", ignore=shutil.ignore_patterns("work")
            )
        if xbe is None:
            (self.stage / "assets").symlink_to(Path("assets").resolve())
        else:
            (self.stage / "assets").mkdir()
            (self.stage / "assets" / "default.xbe").write_bytes(xbe)

    def write_settings(self, settings: str | None, ready_page: bool) -> None:
        if settings is None:
            settings = (
                WINDOW_SETTINGS.format(width=1280, height=960)
                + os.environ.get("URBZ_SETTINGS", "")
                + "\n"
            )
        if ready_page:
            settings += "skip_launcher = true\n"
        (self.data / "settings.toml").write_text(settings)

    def wait_log(self, pattern: str, timeout: float) -> re.Match[str] | None:
        """The first match of the pattern in the log.

        None when the game ended or the time ran out.
        """
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if m := re.search(pattern, self.text()):
                return m
            if self.proc.poll() is not None:
                return None
            time.sleep(0.2)
        return None

    def objects(self) -> list[Path]:
        """The compiled files the first-start build has kept."""
        return sorted(self.work.glob("*.o")) if self.work.is_dir() else []

    def windows(self) -> list[tuple[int, int]]:
        """(width, height) of each window of the game that macOS lists as on screen."""
        quartz = importlib.import_module("Quartz")
        listed = quartz.CGWindowListCopyWindowInfo(
            quartz.kCGWindowListOptionOnScreenOnly, quartz.kCGNullWindowID
        )
        return [
            (int(w["kCGWindowBounds"]["Width"]), int(w["kCGWindowBounds"]["Height"]))
            for w in listed or []
            if w.get("kCGWindowOwnerPID") == self.proc.pid
        ]

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.out.close()

    def text(self) -> str:
        return self.log.read_text(errors="replace")

    def alive(self) -> bool:
        return self.proc.poll() is None and not TRAP_RE.search(self.text())

    def captures(self) -> list[Path]:
        done = (d for d in (self.stage / "cap").iterdir() if (d / "final.bmp").exists())
        return sorted(done, key=written_at)

    def draws(self) -> int:
        """Draw calls of the newest finished capture, or -1 before the first one."""
        done = self.captures()
        # The newest folder can still be in writing, so the one before it is read.
        if len(done) < 2:
            return -1
        return len(DRAW_RE.findall((done[-2] / "frame.txt").read_text(errors="replace")))

    def wait_draws(
        self, want: Callable[[int], bool], timeout: float, press: Callable[[], None] | None = None
    ) -> bool:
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

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.write_text("NONE\n")

    def press(self, token: str, hold: float = 0.6) -> None:
        self.path.write_text(token + "\n")
        time.sleep(hold)
        self.path.write_text("NONE\n")
        time.sleep(0.3)


def frame_ok(bmp: Path, png: Path) -> bool:
    Image.open(bmp).convert("RGB").save(png)
    return picture_lit(png)


def picture_lit(png: Path) -> bool:
    small = Image.open(png).convert("RGB").resize((160, 120))
    raw = small.tobytes()
    px = [tuple(raw[i : i + 3]) for i in range(0, len(raw), 3)]
    lit = sum(1 for r, g, b in px if 0.299 * r + 0.587 * g + 0.114 * b > 24) / len(px)
    colours = len(set(px))
    say(f"  frame {png}: lit {lit:.2f}, {colours} colours")
    return lit >= MIN_LIT_FRACTION and colours >= MIN_COLOURS


def to_title(game: Game, press_start: Callable[[], None]) -> bool:
    if not game.wait_draws(lambda d: MOVIE_MAX_DRAWS < d <= TITLE_MAX_DRAWS, 90, press_start):
        return False
    # The title takes input a few seconds after it appears.
    time.sleep(7)
    return game.alive()


def walk_stopped(game: Game) -> str | None:
    if game.proc.poll() is not None:
        return f"the game exited with code {game.proc.returncode}"
    if m := TRAP_RE.search(game.text()):
        return f"the game log reports a crash: {m.group(0)}"
    return None


def walk_to_scene(game: Game, png: Path, log: Path) -> bool:
    """True when the walk reached the Create-an-Urb room and its frame, saved as png, is lit."""
    if not scene_walk.walk_to_room(game.proc.pid, log, lambda: walk_stopped(game), png):
        return False
    if not game.wait_draws(lambda d: SCENE_MIN_DRAWS <= d < SCENE_BELOW_DRAWS, 10):
        say(
            f"FAIL: the last captured frame has {game.draws()} draws, the Create-an-Urb room has "
            f"{SCENE_MIN_DRAWS} to {SCENE_BELOW_DRAWS - 1}"
        )
        return False
    say(f"PASS: the game draws the room, {game.draws()} draws in the frame")
    if not picture_lit(png):
        say("FAIL: the frame in the Create-an-Urb room is dark or flat")
        return False
    say("PASS: the frame is lit")
    return True


def speed(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence)
    stage = Path(args.stage).resolve()
    panel = stage / "panel.txt"
    env = {
        "URBZ_PANEL": str(panel),
        "XBE_BRIDGE": "1",
        "XBE_PERF": "1",
        "XBE_VIRTUAL_PAD": str(stage / "pad.txt"),
    }
    step = stage / "step.txt"
    env["URBZ_STEP"] = str(step)
    game = Game(args.bin, stage, env)
    walker = Walker(game, step)
    try:
        if walk_to_city(walker, evidence / "speed-walk.log") is None:
            return 1
        walker.pause_captures(True)
        return scene_walk.speed(game.proc.pid, panel, evidence)
    finally:
        game.close()
        if game.log.exists():
            shutil.copy2(game.log, evidence / "speed.log")


def scene(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence)
    panel_file = Path(args.stage).resolve() / "panel.txt"
    env = {"XBE_BRIDGE": "1", "URBZ_PANEL": str(panel_file), "XBE_CAPTURE_PRESENT": "1"}
    game = Game(args.bin, args.stage, env)
    panel = Panel(game, panel_file)
    try:
        (evidence / "panel.png").unlink(missing_ok=True)
        if not walk_to_scene(game, evidence / "scene.png", evidence / "scene-walk.log"):
            return 1
        shot = fresh_present(game) if panel.send("open") else None
        if shot is None:
            say("FAIL: no capture of the window with the settings panel")
        else:
            Image.open(shot).convert("RGB").save(evidence / "panel.png")
            say(f"PASS: wrote {evidence / 'panel.png'}")
        left = cursor_and_quit(game, panel, evidence / "scene-cursor.log")
        return 0 if left and shot is not None else 1
    finally:
        game.close()
        if evidence.exists():
            shutil.copy2(game.log, evidence / "scene.log")


def load(path: Path) -> Picture:
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def count_draws(folder: Path) -> int:
    try:
        return len(DRAW_RE.findall((folder / "frame.txt").read_text(errors="replace")))
    except OSError:
        return 0


class Walker:
    def __init__(self, game: Game, step: Path) -> None:
        self.game = game
        self.step = step
        self.cap = game.stage / "cap"
        self.seen: set[str] = set()
        self.started = time.time()

    def done(self) -> list[Path]:
        return self.game.captures()[:-1]

    def draws(self, last: int = 1) -> list[int]:
        return [count_draws(d) for d in self.done()[-last:]]

    def frame(self) -> Path | None:
        done = self.done()
        return done[-1] / "final.bmp" if done else None

    def pause_captures(self, paused: bool) -> None:
        if paused:
            (self.cap / "pause").write_text("")
        else:
            (self.cap / "pause").unlink(missing_ok=True)

    def press(self, token: str, count: int = 1) -> None:
        self.seen = {d.name for d in self.cap.iterdir() if d.is_dir()}
        self.step.write_text((token if count == 1 else f"{token}x{count}") + "\n")
        time.sleep(0.6 if count == 1 else 0.3 + 0.45 * count)
        self.step.write_text("NONE\n")
        time.sleep(0.3)

    def fresh(self, timeout: float = 8.0) -> Picture | None:
        end = time.time() + timeout
        while time.time() < end and self.game.alive():
            new = [d for d in self.done() if d.name not in self.seen]
            if new:
                self.seen.add(new[-1].name)
                return load(new[-1] / "final.bmp")
            time.sleep(0.2)
        return None

    def fresh_frame(self, timeout: float = 10.0) -> Path | None:
        seen = set(self.done())
        end = time.time() + timeout
        while time.time() < end and self.game.alive():
            new = [d for d in self.done() if d not in seen]
            if new:
                return new[-1]
            time.sleep(0.2)
        return None

    def capture_now(self, timeout: float = 30.0) -> Path | None:
        if not (self.cap / "pause").exists():
            self.pause_captures(True)
            time.sleep(CAPTURE_SETTLE_SECONDS)
        mark = len(self.game.text().splitlines())
        self.pause_captures(False)
        end = time.time() + timeout
        try:
            while not any(
                CAPTURED_RE.search(line) for line in self.game.text().splitlines()[mark:]
            ):
                if time.time() > end or not self.game.alive():
                    return None
                time.sleep(0.1)
        finally:
            self.pause_captures(True)
        time.sleep(CAPTURE_SETTLE_SECONDS)
        taken = [
            m.group(2)
            for line in self.game.text().splitlines()[mark:]
            if (m := CAPTURED_RE.search(line))
        ]
        folder = Path(taken[-1])
        if not (folder / "final.bmp").exists() or not (folder / "frame.txt").exists():
            return None
        return folder

    def wait_draws(self, want: Callable[[int], bool], timeout: float) -> bool:
        end = time.time() + timeout
        while time.time() < end and self.game.alive():
            found = self.draws()
            if found and want(found[-1]):
                return True
            time.sleep(0.5)
        return False


CONTROLS = {
    "Next Menu": (150, 398, 200, 432),
    "Backspace": (478, 274, 580, 294),
    "Enter": (478, 416, 535, 438),
    "Yes": (500, 252, 555, 276),
    "first name": (175, 98, 268, 116),
    "last name": (175, 170, 262, 188),
}


def selected(img: Picture, control: str) -> bool:
    h, w, _ = img.shape
    x0, y0, x1, y1 = CONTROLS[control]
    box = img[y0 * h // 480 : y1 * h // 480, x0 * w // 640 : x1 * w // 640]
    return float(((box[:, :, 0] - box[:, :, 2]) > 60).mean()) > 0.08


def cutscene(img: Picture) -> bool:
    h = img.shape[0]
    band = img[h * 30 // 480 : h * 95 // 480]
    return float((band.sum(axis=2) > 72).mean()) < 0.05


def look(walker: Walker, controls: tuple[str, ...], frames: int = 4) -> str | None:
    for _ in range(frames):
        img = walker.fresh()
        if img is None:
            return None
        for control in controls:
            if selected(img, control):
                return control
    return None


def move_to(walker: Walker, control: str, token: str, count: int) -> bool:
    walker.press(token, count)
    for _ in range(count + 4):
        if look(walker, (control,)):
            return True
        walker.press(token)
    return False


def walk_to_city(walker: Walker, log: Path) -> Path | None:
    game = walker.game

    def keep_last_frame() -> None:
        if path := walker.frame():
            shutil.copy2(path, game.stage / "walk_fail.bmp")

    def fail(text: str) -> None:
        say(f"FAIL: {walk_stopped(game) or text}")
        keep_last_frame()

    def note(text: str) -> None:
        say(f"  [{time.time() - walker.started:6.1f} s] {text}")

    if not scene_walk.walk_to_room(game.proc.pid, log, lambda: walk_stopped(game)):
        return keep_last_frame()
    arrived = {
        "Gender": lambda: walker.wait_draws(lambda d: d < HAIR_MAX_DRAWS, 8),
        "Hair": lambda: look(walker, ("first name",), frames=6) is not None,
    }
    for page, rows in (("Gender", 3), ("Hair", 6)):
        for _ in range(3):
            if not move_to(walker, "Next Menu", "DOWN", rows):
                return fail(f"the cursor did not reach Next Menu on the {page} page")
            walker.press("A")
            if arrived[page]():
                break
        else:
            return fail(f"Next Menu did not leave the {page} page")
        note(f"{page} page done")
    if not move_to(walker, "Backspace", "RIGHT", 10) or not move_to(walker, "Enter", "DOWN", 4):
        return fail("the cursor did not reach Enter on the name keyboard")
    for _ in range(6):
        walker.press("A")
        shown = look(walker, ("Yes", "last name", "first name"))
        if shown == "Yes":
            break
        if shown is None:
            return fail("the name keyboard is gone and the game did not ask to enter the city")
    else:
        return fail("the game did not ask to enter the city")
    note("names done")
    walker.press("A")
    end = time.time() + 120
    while time.time() < end:
        if not game.alive():
            return fail("")
        recent = walker.draws(5)
        if (
            len(recent) == 5
            and min(recent) >= CITY_MIN_DRAWS
            and max(recent) - min(recent) <= 0.02 * min(recent)
            and (last := walker.frame()) is not None
            and not cutscene(load(last))
        ):
            say(f"PASS: the Urb stands in the city, {recent} draws in the last 5 captured frames")
            return walker.frame()
        time.sleep(0.5)
    return fail(
        f"the city did not load and hold still in 120 s (last frames had {walker.draws(5)} draws)"
    )


PERF_FRAME_RE = re.compile(
    r"\[\s*(?P<t>[\d.]+)\] perf: (?P<fps>[\d.]+) fps (?P<frame>[\d.]+) ms/frame \| host "
    r"(?P<host>[\d.]+) \(draw (?P<draw>[\d.]+): assemble (?P<assemble>[\d.]+) bind "
    r"(?P<bind>[\d.]+) \[check (?P<check>[\d.]+), upload (?P<upload>[\d.]+)\] compile "
    r"(?P<compile>[\d.]+); clear (?P<clear>[\d.]+) copy (?P<copy>[\d.]+) sync "
    r"(?P<sync>[\d.]+) present (?P<present>[\d.]+) \[swap (?P<swap>[\d.]+) wait "
    r"(?P<gpu_wait>[\d.]+)\]\)"
)
PERF_TITLE_RE = re.compile(
    r"perf: title thread per frame: recording (?P<recording>[\d.]+) ms \(state "
    r"(?P<state>[\d.]+)\), waiting (?P<waiting>[\d.]+) ms .* next frame "
    r"(?P<next_frame>[\d.]+)\)"
)
PERF_COUNT_RE = re.compile(
    r"perf: per frame (?P<draws>\d+) draws .* \| (?P<shaders>\d+) shaders (?P<psos>\d+) psos "
    r"this second"
)
CAPTURED_RE = re.compile(r"\[\s*([\d.]+)\] \w+: frame captured to (\S+)")
CAPTURE_SETTLE_SECONDS = 0.7
SWITCH_RE = re.compile(
    r"perf: from here XBE_NO_STATE_DIRTY is (on|off) and XBE_NO_DRAW_REUSE is (on|off)"
)
DEVICE_RE = re.compile(r"Vulkan device: (.*)")
DRAW_LINE_RE = re.compile(r"\d+ (draw|clear) ")
STILL_MAX_CHANGE = 0.005
STEADY_MS = 0.2
STEADY_PART = 0.15
PERF_COLUMNS = (
    "frame",
    "recording",
    "state",
    "waiting",
    "host",
    "draw",
    "assemble",
    "bind",
    "present",
    "draws",
)


def perf_samples(lines: list[str]) -> list[PerfSample]:
    samples: list[PerfSample] = []
    cur: PerfSample | None = None
    for line in lines:
        if m := PERF_FRAME_RE.search(line):
            cur = {k: float(v) for k, v in m.groupdict().items()}
        elif cur is not None and (m := PERF_TITLE_RE.search(line)):
            cur.update({k: float(v) for k, v in m.groupdict().items()})
        elif cur is not None and "recording" in cur and (m := PERF_COUNT_RE.search(line)):
            cur.update({k: float(v) for k, v in m.groupdict().items()})
            samples.append(cur)
            cur = None
    return samples


def draw_list(folder: Path) -> list[str]:
    text = (folder / "frame.txt").read_text(errors="replace")
    return [line.rstrip() for line in text.splitlines() if DRAW_LINE_RE.match(line)]


def pause_in_city(walker: Walker) -> bool:
    walker.press("A")
    for _ in range(20):
        time.sleep(3.0)
        walker.press("START")
        time.sleep(2.0)
        one = walker.fresh_frame()
        two = walker.fresh_frame() if one else None
        if one is None or two is None:
            break
        img = load(two / "final.bmp")
        moved = float((np.abs(img - load(one / "final.bmp")).sum(axis=2) > 0).mean())
        still = (
            not cutscene(img)
            and count_draws(two) >= CITY_MIN_DRAWS
            and moved <= STILL_MAX_CHANGE
            and draw_list(one) == draw_list(two)
        )
        if still:
            say(f"the pause menu is open over the rooftop, {count_draws(two)} draws per frame")
            return True
        walker.press("A")
    say("FAIL: the pause menu did not open over the rooftop")
    return False


def switch_line(lines: list[str], want: tuple[str, ...]) -> int | None:
    for index, line in enumerate(lines):
        found = SWITCH_RE.search(line)
        if found and found.groups() == want:
            return index
    return None


def measure_turns(
    walker: Walker, switch: list[str], turns: int, seconds: int
) -> tuple[list[tuple[str, list[PerfSample]]], list[Path]] | None:
    game = walker.game
    windows: list[tuple[str, list[PerfSample]]] = []
    shots: list[Path] = []
    for turn in range(turns):
        old = turn % 2 == 0
        mark = len(game.text().splitlines())
        for name in switch:
            if old:
                (walker.cap / name).write_text("")
            else:
                (walker.cap / name).unlink(missing_ok=True)
        want = tuple(
            "on" if old and name in switch else "off"
            for name in ("no_state_dirty", "no_draw_reuse")
        )
        end = time.time() + 10
        while (switched := switch_line(game.text().splitlines()[mark:], want)) is None:
            if time.time() > end or not game.alive():
                say(
                    f"FAIL: the game did not log the switches as {want[0]} and {want[1]}: "
                    "it stopped, or its SDK is older than this mode"
                )
                return None
            time.sleep(0.2)
        mark += switched
        end = time.time() + 3 * (seconds + 1) + 10
        while len(perf_samples(game.text().splitlines()[mark:])) < 1 + seconds:
            if not game.alive():
                say("FAIL: the game stopped or crashed while it was measured")
                return None
            if time.time() > end:
                found = len(perf_samples(game.text().splitlines()[mark:]))
                say(f"FAIL: the game logged {found} of {1 + seconds} perf seconds in a turn")
                return None
            time.sleep(0.5)
        windows.append(
            (
                "old" if old else "new",
                perf_samples(game.text().splitlines()[mark:])[1 : 1 + seconds],
            )
        )
        shot = walker.capture_now()
        if shot is None:
            say("FAIL: no frame capture after a turn")
            return None
        shots.append(shot)
    return windows, shots


def ab(args: argparse.Namespace) -> int:
    switch = args.switch or ["no_state_dirty", "no_draw_reuse"]
    evidence = Path(args.evidence).resolve()
    step = Path(args.stage).resolve().parent / "step.txt"
    step.write_text("NONE\n")
    (evidence / f"ab-{args.label}.json").unlink(missing_ok=True)
    settings = None
    if args.uncapped:
        capped = WINDOW_SETTINGS.format(width=1280, height=960)
        more = os.environ.get("URBZ_SETTINGS", "")
        if "fps_cap = 60" not in capped or "vsync = true" not in capped or "fps_cap" in more:
            say("FAIL: --uncapped cannot take the frame cap and vsync out of the settings")
            return 1
        settings = (
            capped.replace("fps_cap = 60", "fps_cap = 0").replace("vsync = true", "vsync = false")
            + more
            + "\n"
        )
    env = {"URBZ_STEP": str(step), "XBE_BRIDGE": "1", "XBE_PERF": "1"}
    game = Game(args.bin, args.stage, env, settings=settings)
    walker = Walker(game, step)
    try:
        if walk_to_city(walker, evidence / f"ab-{args.label}-walk.log") is None:
            return 1
        if args.still and not pause_in_city(walker):
            return 1
        first = walker.capture_now()
        if first is None:
            say("FAIL: no frame capture before the measurement")
            return 1
        frame_ok(first / "final.bmp", evidence / f"ab-{args.label}-frame-0.png")
        if args.draws and abs(count_draws(first) - args.draws) > 0.01 * args.draws:
            say(
                f"FAIL: the scene has {count_draws(first)} draws per frame, not {args.draws}: "
                "start the run again"
            )
            return 1
        measured = measure_turns(walker, switch, 2 * args.windows, args.seconds)
        if measured is None:
            return 1
        windows, later = measured
        shots = [first, *later]
        for name in switch:
            (walker.cap / name).unlink(missing_ok=True)
        lit = [
            frame_ok(shot / "final.bmp", evidence / f"ab-{args.label}-frame-{number}.png")
            for number, shot in enumerate(shots)
        ]
        lists = [draw_list(shot) for shot in shots]
        pictures = [load(shot / "final.bmp") for shot in shots]
    finally:
        game.close()
        shutil.copy2(game.log, evidence / f"ab-{args.label}.log")
    failed = False
    rate = ("fps_cap = 0", "vsync = false") if args.uncapped else ("fps_cap = 60", "vsync = true")
    if any(
        not re.search(rf"\]\s+{re.escape(line)}\s*$", game.text(), re.MULTILINE) for line in rate
    ):
        say(f"FAIL: the game did not log {rate[0]} and {rate[1]} at its start")
        failed = True
    device = DEVICE_RE.search(game.text())
    if device is None:
        say("FAIL: the game log does not name the Vulkan device it draws with")
        failed = True
    every = [s for _, samples in windows for s in samples]
    counts = sorted(s["draws"] for s in every)
    if counts[0] < CITY_MIN_DRAWS or counts[-1] - counts[0] > 0.02 * counts[0]:
        say(f"FAIL: the scene did not hold: {counts[0]:.0f} to {counts[-1]:.0f} draws per frame")
        failed = True
    built = sum(s["shaders"] + s["psos"] for s in every)
    if built:
        say(f"FAIL: the game built {built:.0f} shaders or pipelines in the measured seconds")
        failed = True
    captured = [float(m.group(1)) for m in CAPTURED_RE.finditer(game.text())]
    if any(part[0]["t"] - 1.5 <= t <= part[-1]["t"] for _, part in windows for t in captured):
        say("FAIL: the game took a frame capture in a measured second")
        failed = True
    for code in ("old", "new"):
        for column in ("state", "draw"):
            middles = [
                statistics.median(s[column] for s in part) for c, part in windows if c == code
            ]
            low, high = min(middles), max(middles)
            if high - low > max(STEADY_MS, STEADY_PART * low):
                say(
                    f"FAIL: the machine was not quiet: the windows of the {code} code have "
                    f"{column} medians from {low:.2f} to {high:.2f} ms"
                )
                failed = True
    middle = statistics.median(counts)
    if args.draws and abs(middle - args.draws) > 0.01 * args.draws:
        say(
            f"FAIL: the scene has {middle:.0f} draws per frame, not {args.draws}: "
            "another run to compare with drew other frames"
        )
        failed = True
    moved = [
        float((np.abs(picture - pictures[0]).sum(axis=2) > 0).mean()) for picture in pictures[1:]
    ]
    other = [
        sum(a != b for a, b in zip(lists[0], two, strict=False)) + abs(len(lists[0]) - len(two))
        for two in lists[1:]
    ]
    say(
        f"{len(moved)} frames, one after each turn, against the frame before the measurement: "
        f"at most {max(moved):.4f} of the pixels changed, "
        f"at most {max(other)} of {len(lists[0])} draw lines changed"
    )
    if not lit[-1] or len(lists[-1]) < CITY_MIN_DRAWS:
        say("FAIL: the frame after the measurement is not the city")
        failed = True
    if args.still and (max(moved) > STILL_MAX_CHANGE or max(other)):
        say("FAIL: --still: the scene moved while it was measured")
        failed = True
    stats: dict[str, PerfSample] = {}
    for code in ("old", "new"):
        samples = [s for c, part in windows if c == code for s in part]
        stats[code] = {
            name: statistics.median(s[name] for s in samples) for name in sorted(samples[0])
        }
    result = {
        "label": args.label,
        "renderer": "vulkan",
        "device": device.group(1).strip() if device else None,
        "switches": switch,
        "seconds": args.seconds,
        "paused": args.still,
        "uncapped": args.uncapped,
        "passed": not failed,
        "draws": [counts[0], counts[-1]],
        "median": stats,
        "median_of_each_window": [
            {
                "code": code,
                "state": statistics.median(s["state"] for s in samples),
                "draw": statistics.median(s["draw"] for s in samples),
            }
            for code, samples in windows
        ],
        "frames": {
            "captures": len(shots),
            "draw_lines": len(lists[0]),
            "pixels_changed": moved,
            "draw_lines_changed": other,
        },
        "windows": [{"code": code, "samples": samples} for code, samples in windows],
    }
    (evidence / f"ab-{args.label}.json").write_text(json.dumps(result, indent=1))
    say(
        f"ab {args.label}: Vulkan on {result['device']}, {' and '.join(switch)}, "
        f"{args.windows} windows of {args.seconds} s for each code"
    )
    say("  per frame, ms    " + " ".join(f"{c:>9}" for c in PERF_COLUMNS))
    for code in ("old", "new"):
        say(
            f"  {code + ' code, median':<16} "
            + " ".join(f"{stats[code][c]:9.2f}" for c in PERF_COLUMNS)
        )
    say(
        "  frames per second, median: "
        f"old code {stats['old']['fps']:.1f}, new code {stats['new']['fps']:.1f}"
    )
    say(
        f"{'FAIL' if failed else 'PASS'}: ab {args.label}, "
        f"wrote {evidence / f'ab-{args.label}.json'}"
    )
    return 1 if failed else 0


VERIFY_ON = "render thread: XBE_STATE_VERIFY"
UNMARKED = "changed with no mark"
VERIFY_STAY_SECONDS = 20


def verify(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    step = Path(args.stage).resolve().parent / "step.txt"
    step.write_text("NONE\n")
    env = {"URBZ_STEP": str(step), "XBE_BRIDGE": "1", "XBE_STATE_VERIFY": "1"}
    game = Game(args.bin, args.stage, env)
    walker = Walker(game, step)
    try:
        city = walk_to_city(walker, evidence / f"verify-{args.label}-walk.log")
        if city is not None:
            frame_ok(city, evidence / f"verify-{args.label}.png")
            time.sleep(VERIFY_STAY_SECONDS)
        stopped = not game.alive()
    finally:
        game.close()
        shutil.copy2(game.log, evidence / f"verify-{args.label}.log")
    if city is None:
        return 1
    if stopped:
        say("FAIL: the game stopped or its log reports a crash")
        return 1
    lines = game.text().splitlines()
    if not any(VERIFY_ON in line for line in lines):
        say("FAIL: the log does not show that the game read XBE_STATE_VERIFY")
        return 1
    say(f"PASS: log line: {next(line for line in lines if VERIFY_ON in line).strip()}")
    unmarked = [line.strip() for line in lines if UNMARKED in line]
    if unmarked:
        say(f"FAIL: {len(unmarked)} log lines name a change of draw state with no mark:")
        for line in unmarked[:10]:
            say(f"  {line}")
        return 1
    say(
        f"PASS: no line with '{UNMARKED}' in {len(lines)} log lines of a new game walk to the "
        f"rooftop in the city and {VERIFY_STAY_SECONDS} s there"
    )
    say(f"PASS: wrote {evidence / f'verify-{args.label}.log'}")
    return 0


def pad(args: argparse.Namespace) -> int:
    stage = Path(args.stage).resolve()
    state = stage.parent / "virtual_pad.txt"
    state.write_text("seq=0 buttons=\n")
    step = stage.parent / "step.txt"
    walk = StepPad(step)
    game = Game(args.bin, args.stage, {"XBE_VIRTUAL_PAD": str(state), "URBZ_STEP": str(step)})
    seq = 0

    def send(buttons: str) -> bool:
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
        # The scripted pad only skips the boot movies. From the title on, the virtual gamepad is the
        # one input.
        if not to_title(game, lambda: walk.press("START")):
            say("FAIL: the title screen did not appear")
            return 1
        walk.path.write_text("NONE\n")
        time.sleep(1)
        if game.draws() >= MENU_MIN_DRAWS:
            say("FAIL: the main menu opened before the virtual gamepad pressed START")
            return 1

        if other := OTHER_PAD_RE.search(game.text()):
            say(
                f"FAIL: another controller is plugged in ({other.group(1).strip()}), so START "
                "can come from it"
            )
            return 1
        # The title must hold with no input, or the menu could open by itself.
        time.sleep(8)
        if game.draws() >= MENU_MIN_DRAWS:
            say("FAIL: the main menu opened with no input")
            return 1
        sent: list[bool] = []

        def start() -> None:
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


def progress_ok(bmp: Path) -> bool:
    """True when the picture is the first-start window with part of its bar filled."""
    img = Image.open(bmp).convert("RGB")
    raw = img.tobytes()
    px = [tuple(raw[i : i + 3]) for i in range(0, len(raw), 3)]

    def count(colour: tuple[int, int, int]) -> int:
        return sum(1 for p in px if max(abs(p[i] - colour[i]) for i in range(3)) <= 3)

    full, empty = count(BAR_FULL), count(BAR_EMPTY)
    text = sum(1 for r, g, b in px if 0.299 * r + 0.587 * g + 0.114 * b > 170)
    say(
        f"  window {img.width}x{img.height}: {full} filled and {empty} empty bar pixels, {text} "
        "text pixels"
    )
    return full > len(px) * 0.005 and empty > len(px) * 0.005 and text > 200


def compile_log_tail(game: Game, lines: int = 15) -> str:
    try:
        return "\n".join(
            (game.data / "logs" / "compile.log").read_text(errors="replace").splitlines()[-lines:]
        )
    except OSError:
        return ""


def wait_ready(game: Game, timeout: float = 3600) -> bool:
    """True when the first-start build finished. Says why when it did not."""
    if game.wait_log(r"Game code: ready", timeout):
        return True
    say("FAIL: the game code build did not finish")
    say(compile_log_tail(game))
    return False


def firststart(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence)
    stage = Path(args.stage).resolve()
    state = stage.parent / "virtual_pad.txt"
    state.write_text("seq=0 buttons=\n")
    game = Game(
        args.bin,
        args.stage,
        {"XBE_BRIDGE": "1", "XBE_VIRTUAL_PAD": str(state)},
        code="compiler",
        ready_page=True,
    )
    try:
        m = game.wait_log(r"Game code: compiling (\d+) files", 300)
        if not m:
            say("FAIL: the game did not start to build its code")
            say(compile_log_tail(game))
            return 1
        say(
            f"PASS: with no game code library beside it, the game builds one: {m.group(1)} files "
            "to compile"
        )
        sizes = game.windows()
        if not sizes:
            say("FAIL: macOS lists no window of the game on screen while it compiles")
            return 1
        say(
            "PASS: macOS lists a window of the game on screen while it compiles: "
            f"{sizes[0][0]}x{sizes[0][1]}"
        )
        if not wait_ready(game):
            return 1
        took = re.search(r"\[\s*([\d.]+)\] Game code: ready", game.text())
        if not took:
            say("FAIL: the log line of the finished build has no time")
            return 1
        say(f"PASS: the game code was built {took.group(1)} s after the start")
        for stage_name, png in (
            ("compiling_half", "firststart-compiling.png"),
            ("ready", "firststart-ready.png"),
        ):
            bmp = game.stage / "cap" / f"game_code_{stage_name}.bmp"
            if not bmp.exists():
                say(f"FAIL: the window saved no picture of its {stage_name} stage")
                return 1
            Image.open(bmp).convert("RGB").save(evidence / png)
        if not progress_ok(game.stage / "cap" / "game_code_compiling_half.bmp"):
            say("FAIL: the picture of the window halfway through the compile shows no progress bar")
            return 1
        say(
            "PASS: the window showed a progress bar halfway through the compile: "
            f"{evidence / 'firststart-compiling.png'}"
        )
        if not game.library.exists() or not game.stamp.exists():
            say(f"FAIL: the build left no {game.library.name} with its {game.stamp.name}")
            return 1
        say(
            f"PASS: {game.library.name} is beside the executable, {game.library.stat().st_size} "
            "bytes"
        )
        if "Vulkan device" in game.text():
            say("FAIL: the game started before Start was pressed in the window")
            return 1
        state.write_text("seq=1 buttons=a\n")
        if not game.wait_log(r"input: virtual pad seq=1 ", 10):
            say("FAIL: the window did not read the virtual gamepad")
            return 1
        time.sleep(0.3)
        state.write_text("seq=2 buttons=\n")
        if not game.wait_log(r"Vulkan device", 60):
            say("FAIL: A on the gamepad did not start the game from the ready page")
            return 1
        say("PASS: A on the gamepad started the game from the ready page")
        if not walk_to_scene(
            game, evidence / "firststart-scene.png", evidence / "firststart-walk.log"
        ):
            return 1
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "firststart.log")
    game = Game(args.bin, args.stage, {}, keep=True, log="second.log")
    try:
        if not game.wait_log(r"Vulkan device", 60):
            say("FAIL: the second start did not reach the renderer in 60 s")
            return 1
        if "Game code: building" in game.text():
            say("FAIL: the second start built the game code again")
            return 1
        say("PASS: the second start used the library of the first and built nothing")
        return 0
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "firststart-second.log")


# A Mac has no Steam Deck preset. Texture packs work on Windows only, so no preset sets them here.
LAUNCHER_PRESETS = {
    name: {key: value for key, value in settings.items() if key != "custom_textures"}
    for name, settings in windows_drive.LAUNCHER_PRESETS.items()
    if name != "Steam Deck"
}
LAUNCHER_BUILD_SHOT = "wait 1500\nexpect page build\nshot launcher-build\n"
LAUNCHER_PLAY = "wait 800\nexpect play on\npad start\n"
HIDDEN_TOOLS = (
    "/Library/Developer",
    "/Applications/Xcode.app",
    "/opt/homebrew",
    "/usr/local",
)
LAUNCHER_TIME_RE = r"\[\s*([\d.]+)\] launcher: {}\n"


def launcherstart(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence)
    disc = Path(args.stage).resolve() / "assets"
    script = windows_drive.launcher_commands(disc, LAUNCHER_PRESETS) + LAUNCHER_BUILD_SHOT
    shots = [f"{name}.png" for name in re.findall(r"^shot (.+)$", script, re.MULTILINE)]
    for name in (*shots, "launcher-scene.png"):
        (evidence / name).unlink(missing_ok=True)
    game = Game(
        args.bin,
        args.stage,
        {"XBE_BRIDGE": "1"},
        code="compiler",
        launcher_script=script,
    )
    try:
        m = game.wait_log(r"launcher: open, (.*)", 60)
        if not m:
            say("FAIL: the game did not open its launcher")
            return 1
        say(f"PASS: the game opens its launcher: {m.group(1)}")
        began = game.wait_log(LAUNCHER_TIME_RE.format("the game code is built first"), 60)
        if not began:
            windows_drive.launcher_script_passed(game.text().splitlines(), script)
            say("FAIL: PLAY in the launcher did not start to build the game code")
            return 1
        say("PASS: with no game code library beside it, PLAY in the launcher builds one")
        played = game.wait_log(LAUNCHER_TIME_RE.format("PLAY"), 3600)
        if not played:
            say("FAIL: the launcher did not start the game")
            say(compile_log_tail(game))
            return 1
        if not windows_drive.launcher_script_passed(game.text().splitlines(), script):
            return 1
        seconds = float(played.group(1)) - float(began.group(1))
        say(f"PASS: the launcher built the game code in {seconds:.1f} s")
        for name in shots:
            if not (game.stage / name).exists():
                say(f"FAIL: the launcher saved no picture {name}")
                return 1
            shutil.copy2(game.stage / name, evidence / name)
        say(f"PASS: the launcher saved {len(shots)} pictures of its pages in {evidence}")
        if not game.library.exists() or not game.stamp.exists():
            say(f"FAIL: the build left no {game.library.name} with its {game.stamp.name}")
            return 1
        say(f"PASS: {game.library.name} is in the data folder, {game.library.stat().st_size} bytes")
        if not game.wait_log(r"Vulkan device", 60):
            say("FAIL: PLAY did not start the game after the build")
            return 1
        say("PASS: PLAY started the game after the build")
        if not walk_to_scene(game, evidence / "launcher-scene.png", evidence / "launcher-walk.log"):
            return 1
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "launcher.log")
    game = Game(
        args.bin, args.stage, {}, keep=True, log="second.log", launcher_script=LAUNCHER_PLAY
    )
    try:
        if not game.wait_log(LAUNCHER_TIME_RE.format("PLAY"), 120) or not game.wait_log(
            r"Vulkan device", 60
        ):
            say("FAIL: the second PLAY did not reach the renderer")
            return 1
        if "launcher: the game code is built first" in game.text():
            say("FAIL: the second PLAY built the game code again")
            return 1
        say("PASS: the second PLAY used the library of the first and built nothing")
        app = game.stage / f"{game.exe.name}.app"
        signature = ["codesign", "--verify", "--deep", "--strict", str(app)]
        if subprocess.run(signature, check=False).returncode != 0:
            say(f"FAIL: the game wrote into {app.name}, which breaks its signature")
            return 1
        say(f"PASS: the signature of {app.name} is valid after the build and the play")
        return 0
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "launcher-second.log")


def tools(args: argparse.Namespace) -> int:
    """A Mac without Apple's developer tools and Homebrew: the app builds its code and starts."""
    evidence = Path(args.evidence)
    hidden = [f for f in HIDDEN_TOOLS if Path(f).exists()]
    rules = "".join(f'(deny file-read* (subpath "{f}"))' for f in HIDDEN_TOOLS)
    without_tools = ("sandbox-exec", "-p", f"(version 1)(allow default){rules}")
    seen = [
        folder
        for folder in hidden
        if subprocess.run([*without_tools, "ls", folder], capture_output=True, check=False).stdout
    ]
    if seen or not hidden:
        say(f"FAIL: this check hides {hidden} from the app, and it can still read {seen}")
        return 1
    say(f"PASS: the app cannot read {', '.join(hidden)}")
    game = Game(args.bin, args.stage, {}, code="compiler", prefix=without_tools)
    try:
        if not game.wait_log(r"Game code: compiling \d+ files", 300) or not wait_ready(game):
            say("FAIL: without the tools of the Mac, the app did not build the game code")
            return 1
        say("PASS: without the tools of the Mac, the app built the game code")
        if not game.wait_log(r"Vulkan device", 60):
            say("FAIL: without Homebrew, the game did not reach its renderer")
            return 1
        say("PASS: without Homebrew, the game started with the MoltenVK of the app")
        return 0
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "tools.log")


def update(args: argparse.Namespace) -> int:
    """A release unpacked over an older one.

    Its files carry the day they were packed, which can be before the day the player's objects
    were built. The game must still build again what the release changed.
    """
    evidence = Path(args.evidence)
    old = (1577880000, 1577880000)  # 2020, before any object of this run

    def release(*changed: Path) -> None:
        for path in changed:
            with Path(path).open("a", encoding="utf-8") as f:
                f.write("\n// changed by the update check\n")
            os.utime(path, old)

    game = Game(args.bin, args.stage, {}, code="compiler")
    host = game.stage / "compiler" / (game.exe.name + "_host.cpp")
    try:
        m = game.wait_log(r"Game code: compiling (\d+) files", 300)
        if not m or not wait_ready(game):
            say("FAIL: the first start did not build the game code")
            return 1
        total = int(m.group(1))
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "update-first.log")
    # 1. A release with another build of the executable and the same headers and flags.
    release(host)
    game = Game(args.bin, args.stage, {}, keep=True, log="run2.log")
    try:
        m = game.wait_log(r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) != 1 or not wait_ready(game):
            say(
                f"FAIL: after a release that changed only {host.name}: "
                f"{m.group(0) if m else 'no build'}, expected 1 file"
            )
            return 1
        say(
            f"PASS: after a release that changed only {host.name}, the game compiled that file "
            "and linked again"
        )
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "update-host.log")
    # 2. A release that also changed a header of the compiler folder.
    release(host, game.stage / "compiler" / "include" / "cpu" / "x86_ops.h")
    game = Game(args.bin, args.stage, {}, keep=True, log="run3.log")
    try:
        m = game.wait_log(r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) != total:
            say(
                "FAIL: after a release that changed a header: "
                f"{m.group(0) if m else 'no build'}, expected {total} files"
            )
            return 1
        say(
            f"PASS: after a release that changed a header, the game compiles all {total} files "
            "again"
        )
        return 0
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "update-header.log")


def interrupt(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence)
    # 1. The player quits in the middle of the compile.
    game = Game(args.bin, args.stage, {}, code="compiler")
    try:
        m = game.wait_log(r"Game code: compiling (\d+) files", 300)
        if not m or not game.wait_log(r"Game code: compiled \d+ of", 900):
            say("FAIL: the game did not start to compile its code")
            return 1
        total = int(m.group(1))
        game.proc.send_signal(signal.SIGTERM)
        try:
            game.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            say("FAIL: the game did not end within 20 s of a quit in the middle of the compile")
            return 1
        kept = len(game.objects())
        if (
            "Game code: stopped before it was done" not in game.text()
            or game.library.exists()
            or not kept
        ):
            say(
                f"FAIL: after a quit in the middle of the compile: {kept} compiled files kept, "
                f"library present: {game.library.exists()}"
            )
            return 1
        left = subprocess.run(
            ["pgrep", "-f", str(game.work)], capture_output=True, text=True, check=False
        ).stdout.split()
        if left:
            say(f"FAIL: {len(left)} compilers still run after the game ended")
            return 1
        say(
            "PASS: a quit in the middle of the compile ended the game and its compilers, and "
            f"kept {kept} of {total} compiled files"
        )
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "interrupt-quit.log")
    # 2. The next start carries on, and this time the game is killed.
    game = Game(args.bin, args.stage, {}, keep=True, log="run2.log")
    try:
        m = game.wait_log(r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) >= total:
            say(
                f"FAIL: the next start did not carry on: {m.group(0) if m else 'no compile'}, "
                f"the first start had {total} files"
            )
            return 1
        say(f"PASS: the next start carried on with {m.group(1)} of {total} files")
        game.wait_log(r"Game code: compiled \d+ of", 900)
        game.proc.kill()
        game.proc.wait()
        # Nothing of the game is left to end its compilers: they must end on their own.
        end = time.monotonic() + 10
        left = ["?"]
        while left and time.monotonic() < end:
            time.sleep(0.5)
            left = subprocess.run(
                ["pgrep", "-f", str(game.work)], capture_output=True, text=True, check=False
            ).stdout.split()
        if left:
            say(f"FAIL: {len(left)} compilers still run 10 s after the game was killed")
            return 1
        say("PASS: a kill of the game in the middle of the compile ended its compilers too")
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "interrupt-kill.log")
    # 3. The start after a kill finishes the build.
    game = Game(args.bin, args.stage, {}, keep=True, log="run3.log")
    try:
        m = game.wait_log(r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) >= total:
            say(
                "FAIL: the start after a kill did not carry on: "
                f"{m.group(0) if m else 'no compile'}"
            )
            return 1
        if not wait_ready(game):
            return 1
        half_written = [p.name for p in game.work.glob("*.tmp")]
        if not game.library.exists() or half_written:
            say(
                f"FAIL: after the build: library present: {game.library.exists()}, half-written "
                f"files left: {half_written}"
            )
            return 1
        say(
            f"PASS: the start after a kill compiled the last {m.group(1)} of {total} files and "
            f"linked {game.library.name}"
        )
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "interrupt-finish.log")
    # 4. Another release of the game in assets: the game asks, and builds nothing until it has an
    # answer.
    xbe = bytearray((Path("assets") / "default.xbe").read_bytes())
    xbe[-1] ^= 0xFF
    other = Path(args.stage).resolve()
    game = Game(
        args.bin, other.with_name(other.name + "-other-xbe"), {}, code="compiler", xbe=bytes(xbe)
    )
    try:
        if not game.wait_log(r"Game: .* another release", 30):
            say("FAIL: the game did not report a default.xbe that is not the one it was made from")
            return 1
        time.sleep(5)
        if game.proc.poll() is not None or not game.windows():
            say("FAIL: the game shows no question about the different release")
            return 1
        if "Game code:" in game.text() or game.library.exists() or game.work.exists():
            say("FAIL: the game built code from a default.xbe that is not the one it was made from")
            return 1
        say(
            "PASS: with a different default.xbe the game asks before it does anything, and "
            "builds no code"
        )
        return 0
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "interrupt-other-xbe.log")
        shutil.rmtree(game.stage, ignore_errors=True)


def picture_box(setting: str, width: int, height: int) -> tuple[int, int, int, int]:
    wide = width * 2 >= height * 3 if setting == "auto" else setting != "4:3"
    aspect = 16 / 9 if wide else 4 / 3
    w = min(width, height * aspect)
    h = w / aspect
    return round((width - w) / 2), round((height - h) / 2), round(w), round(h)


def lit_box(bmp: Path) -> tuple[int, int, int, int] | None:
    box = Image.open(bmp).convert("L").point(lambda v: 255 if v > 24 else 0).getbbox()
    return (box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None


class Panel:
    def __init__(self, game: Game, path: Path) -> None:
        self.game = game
        self.path = path
        self.sent = 0
        path.write_text("", encoding="utf-8")

    def send(self, *commands: str) -> bool:
        with self.path.open("a", encoding="utf-8") as f:
            f.writelines(c + "\n" for c in commands)
        self.sent += len(commands)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if len(re.findall(r"overlay: panel command ", self.game.text())) >= self.sent:
                return True
            time.sleep(0.1)
        return False


def fresh_present(game: Game, timeout: float = 15) -> Path | None:
    seen = set(game.captures())
    end = time.monotonic() + timeout
    while time.monotonic() < end and game.proc.poll() is None:
        new = [d for d in game.captures() if d not in seen]
        if len(new) >= 3 and (new[1] / "present.bmp").exists():
            return new[1] / "present.bmp"
        time.sleep(0.2)
    return None


def measure(game: Game, setting: str, width: int, height: int, png: Path) -> bool:
    want = picture_box(setting, width, height)
    got = None
    for _ in range(4):
        bmp = fresh_present(game)
        if bmp is None:
            break
        img = Image.open(bmp)
        img.convert("RGB").save(png)
        if img.size != (width, height):
            say(
                f"FAIL: the window picture is {img.size[0]}x{img.size[1]},"
                f" the window was set to {width}x{height}"
            )
            return False
        got = lit_box(bmp)
        if (
            got
            and all(0 <= g - w <= 1 for g, w in zip(got[:2], want[:2], strict=True))
            and all(0 <= w - g <= 1 for g, w in zip(got[2:], want[2:], strict=True))
        ):
            say(
                f"PASS: {width}x{height} window, aspect_ratio {setting}:"
                f" picture {got[2]}x{got[3]} at x={got[0]} y={got[1]}"
                f" (expected {want[2]}x{want[3]} at x={want[0]} y={want[1]})"
            )
            return True
    say(
        f"FAIL: {width}x{height} window, aspect_ratio {setting}:"
        f" picture {got}, expected {want} (x, y, width, height)"
    )
    return False


OLD_KEYS = (
    'aspect_ratio = "21:9"\nultrawide = false\nhdr = "on"\nhdr_paper_white = 250\nhdr_peak = 600\n'
)
DISPLAY_CHANGES = [
    "aspect_ratio=4:3",
    "aspect_ratio=16:10",
    "aspect_ratio=16:9",
    "aspect_ratio=32:9",
    "ultrawide=1",
    "aspect_ratio=auto",
    "resolution=1680x720",
    "ultrawide=0",
    "aspect_ratio=4:3",
    "aspect_ratio=21:9",
    "resolution=1280x960",
    "aspect_ratio=auto",
    "aspect_ratio=16:9",
    "aspect_ratio=4:3",
]


def saved(stage: Path, want: list[str]) -> bool:
    with (stage / "settings.toml").open("rb") as file:
        written = tomllib.load(file)
    expected = tomllib.loads("\n".join(want))
    for key, value in expected.items():
        actual = written.get(key)
        if type(actual) is not type(value) or actual != value:
            say(f"FAIL: settings.toml after Save has {key} = {actual!r}, expected {value!r}")
            return False
    say(f"PASS: Save wrote {', '.join(want)}")
    return True


def launcher_name(key: str, value: str) -> str:
    """The words of RecompLauncher for a value of settings.toml."""
    manifest = Path(__file__).parent / "release" / "recomplauncher-macos.json"
    rows = json.loads(manifest.read_text("utf-8"))["settings"]
    choices = (choice for row in rows for choice in row.get("choices", []))
    return next(choice["label"] for choice in choices if choice["set"] == {key: value})


def display(args: argparse.Namespace) -> int:
    stage = Path(args.stage).resolve()
    evidence = Path(args.evidence) / "display"
    evidence.mkdir(parents=True, exist_ok=True)
    panel_file = stage.parent / "panel.txt"
    env = {"XBE_BRIDGE": "1", "URBZ_PANEL": str(panel_file), "XBE_CAPTURE_PRESENT": "1"}
    width, height, setting, ultrawide = 1280, 720, "21:9", "false"
    game = Game(
        args.bin,
        args.stage,
        env,
        settings=WINDOW_SETTINGS.format(width=width, height=height) + OLD_KEYS,
    )
    panel = Panel(game, panel_file)
    try:
        if not walk_to_scene(game, evidence / "scene.png", evidence / "display-walk.log"):
            return 1
        for line in OLD_KEYS.splitlines():
            logged = line.replace('"', "'")
            if logged not in game.text():
                say(f"FAIL: the log does not show the loaded setting {logged}")
                return 1
        say(f"PASS: the game loaded {', '.join(OLD_KEYS.splitlines())}")
        if not (m := re.search(r"vulkan: hdr = on has no effect.*", game.text())):
            say("FAIL: the log does not say that hdr = on has no effect")
            return 1
        say(f"PASS: log line: {m.group(0)}")
        if not measure(game, setting, width, height, evidence / "01-start.png"):
            return 1

        if not panel.send("open", "fps_cap=1", "apply", "close", "open"):
            say("FAIL: the game did not open the settings panel")
            return 1
        rows = None
        end = time.monotonic() + 5
        while rows is None and time.monotonic() < end:
            rows = re.search(r"overlay: the settings panel draws the rows (.*)", game.text())
            time.sleep(0.2)
        labels = rows.group(1).split(", ") if rows else []
        if "Aspect ratio" not in labels or "Ultrawide" not in labels:
            say(f"FAIL: the settings panel has no Aspect ratio or no Ultrawide row: {labels}")
            return 1
        if hdr := [
            label
            for label in labels
            if "HDR" in label or label in ("Paper white", "Peak brightness")
        ]:
            say(f"FAIL: the settings panel draws HDR rows on macOS: {hdr}")
            return 1
        say(
            "PASS: the settings panel draws Aspect ratio and Ultrawide and no HDR row:"
            f" {', '.join(labels)}"
        )
        named = re.findall(r"overlay: the Frame rate cap row says: (.*)", game.text())
        if not named or named[-1] != launcher_name("fps_cap", "1"):
            say(f"FAIL: RecompLauncher has another name for fps_cap = 1 than the panel: {named}")
            return 1
        say(f"PASS: the settings panel names fps_cap = 1 as RecompLauncher does: {named[-1]}")
        if (shot := fresh_present(game)) is None:
            say("FAIL: no capture of the window with the settings panel")
            return 1
        Image.open(shot).convert("RGB").save(evidence / "02-panel.png")
        say(f"PASS: wrote {evidence / '02-panel.png'}")

        for number, command in enumerate(DISPLAY_CHANGES, 3):
            key, value = command.split("=")
            if key == "aspect_ratio":
                setting = value
            elif key == "ultrawide":
                ultrawide = "true" if value == "1" else "false"
            else:
                width, height = (int(n) for n in value.split("x"))
            if not panel.send("open", command, "apply", "close"):
                say(f"FAIL: the game did not take the panel command {command}")
                return 1
            say(f"  panel: {command}, Apply")
            label = command.replace("=", "-").replace(":", "x")
            if not measure(game, setting, width, height, evidence / f"{number:02d}-{label}.png"):
                return 1

        if not panel.send("open", "save", "close"):
            say("FAIL: the game did not save the settings")
            return 1
        time.sleep(0.5)
        want = [
            f"aspect_ratio = '{setting}'",
            f"ultrawide = {ultrawide}",
            f"width = {width}",
            f"height = {height}",
            "fps_cap = 1",
            "hdr = 'on'",
            "hdr_paper_white = 250",
            "hdr_peak = 600",
        ]
        if not saved(game.data, want):
            return 1
        if not game.alive():
            say("FAIL: the game stopped or its log reports a crash")
            return 1
        return 0
    finally:
        game.close()
        shutil.copy2(game.log, evidence / "display.log")


def cursor_and_quit(game: Game, panel: Panel, log: Path) -> bool:
    with log.open("w", encoding="utf-8") as out:
        bridge = scene_walk.Bridge(game.proc.pid, out, lambda: walk_stopped(game))
        try:
            followed = scene_walk.cursor_follows_panel(
                lambda: bridge.call("status").get("cursor"), panel.send
            )
        except scene_walk.WalkError as failure:
            say(f"FAIL: the mouse cursor: {failure}")
            followed = False
    icon = scene_walk.icon_logged(game.text())
    return scene_walk.quits(game.proc, panel.send, game.text) and followed and icon


def at_least_one(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "mode",
        choices=[
            "scene",
            "speed",
            "pad",
            "firststart",
            "launcherstart",
            "interrupt",
            "tools",
            "update",
            "display",
            "ab",
            "verify",
        ],
        help=(
            "ab: compares the code from before the two speed-ups of XboxXBERecomp#28 with the "
            "code that has them. It walks a new game to the rooftop in the city. Then the files "
            "no_state_dirty and no_draw_reuse in the capture folder turn the old code on and off "
            "in turns, and the mode gives the median of each code from the XBE_PERF lines. It "
            "captures a frame before the measurement and after each turn, and none in a measured "
            "second. verify: walks a new game to the rooftop with XBE_STATE_VERIFY=1 and fails "
            "when the log names a change of draw state that no mark covered."
        ),
    )
    ap.add_argument("--bin", required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--label", default="run", help="ab, verify: the name in the evidence files")
    ap.add_argument(
        "--switch",
        action="append",
        choices=("no_state_dirty", "no_draw_reuse"),
        help="ab: only this speed-up changes (default: both)",
    )
    ap.add_argument("--seconds", type=at_least_one, default=15, help="ab: the length of a turn")
    ap.add_argument("--windows", type=at_least_one, default=2, help="ab: turns for each code")
    ap.add_argument(
        "--still",
        action="store_true",
        help=(
            "ab: go through the talk with the guitar player and open the pause menu, which stops "
            "the rooftop. Fail when a frame after a turn differs from the first in more than 0.5 "
            "percent of its pixels or in one line of its draw list"
        ),
    )
    ap.add_argument(
        "--draws",
        type=int,
        default=0,
        help="ab: fail when the scene is more than 1 percent away from this draw count",
    )
    ap.add_argument(
        "--uncapped",
        action="store_true",
        help="ab: no frame cap and no vsync, to read frames per second",
    )
    args = ap.parse_args()
    if sys.platform != "darwin":
        sys.exit("macos_drive.py drives the macOS build and runs on macOS only")
    Path(args.evidence).mkdir(parents=True, exist_ok=True)
    Path(args.stage).parent.mkdir(parents=True, exist_ok=True)
    modes = {
        "scene": scene,
        "speed": speed,
        "pad": pad,
        "firststart": firststart,
        "launcherstart": launcherstart,
        "interrupt": interrupt,
        "tools": tools,
        "update": update,
        "display": display,
        "ab": ab,
        "verify": verify,
    }
    sys.exit(modes[args.mode](args))


if __name__ == "__main__":
    main()
