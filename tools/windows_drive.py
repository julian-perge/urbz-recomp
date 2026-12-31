#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow", "pycaw"]
# ///
"""Drive the native Windows build for tools/check_windows.sh and judge what it shows.

  windows_drive.py city --bin EXE --stage DIR --evidence DIR --renderer vulkan|d3d12|d3d11
                        [--env NAME=VALUE ...]
  windows_drive.py scene|speed --bin EXE --stage DIR --evidence DIR --renderer R
  windows_drive.py perf --bin EXE --stage DIR --evidence DIR --renderer R
                        [--label NAME] [--settle S] [--seconds S] [--uncapped] [--draws N]
                        [--env NAME=VALUE ...]
  windows_drive.py ab   --bin EXE --stage DIR --evidence DIR --renderer R
                        [--label NAME] [--seconds S] [--windows N] [--still] [--uncapped]
                        [--then-uncapped LABEL] [--draws N]
                        [--switch no_state_dirty|no_draw_reuse ...]
  windows_drive.py launcher --bin EXE --stage DIR --evidence DIR [--env NAME=VALUE ...]
  windows_drive.py frame FILE

city walks a fresh game from the boot movies through Create-an-Urb into the city and tests the frame
it presents there. Up to the Create-an-Urb room the walk goes through the game's bridge
(XBE_BRIDGE=1, tools/scene_walk.py): it waits for the named states of tools/states.toml, or of the
file that URBZ_STATES names, and its calls go to <name>-walk.log in the evidence folder. From the
room on it presses with scripted pad pulses (URBZ_STEP). There the game is its own camera:
XBE_CAPTURE_EVERY writes a folder for a frame (final.bmp, the picture it presents, and frame.txt,
one line per draw). The walk ends on the rooftop where the game starts: the Urb stands there and
the game waits for the player, so every frame from then on draws the same scene, in every run.

scene walks the same way into the Create-an-Urb room and tests the frame that the bridge gives
there.

perf does the walk of city and then reads the perf lines the game logs once a second with XBE_PERF.
The game takes no frame capture while it is measured, because a capture costs frame time: the file
pause in the capture folder stops them.
--env passes a switch to the game, to compare two code paths of one build.
--draws N fails a run whose draw count per frame is more than 1 percent away from N, so that two
runs that are compared drew the same scene. The rooftop has 801. The people on the rooftop move,
so two runs do not draw the same frames.

ab compares the code from before the two speed-ups of XboxXBERecomp#28 with the code that has
them. It does the same walk. Then a file in the capture folder turns the old code on and off while
the game runs (no_state_dirty, no_draw_reuse), for --seconds each time and --windows times each
way, and ab gives the median of each code. Without --switch it is both files in Vulkan and
no_state_dirty alone in the other renderers, which reused the state of the draw before already.
--uncapped turns the frame cap and vsync off after the walk, to read frames per second.
It takes a frame capture before the measurement and after each turn, and no capture in a measured
second. --draws N is the reference draw count, see below.
With --still the walk goes on: A starts the talk with the guitar player, and after that talk START
opens the pause menu, which stops everything on the rooftop (741 to 744 draws per frame). Then
both codes draw the same frames, and --still fails the run when one of the later captures differs
from the first in more than 0.5 percent of its pixels or in one line of its draw list. The pause
lands on another frame in each run, most often one with 741 to 744 draws (728 to 865 were seen).
--draws 743 keeps such a run and also gives the medians of state and draw scaled to 743 draws.
A run more than 20 percent away from N fails: it is another scene. ab prints the PASS lines of
city for the rooftop frame before the talk.

launcher starts the game as a fresh unzip does, with no settings.toml, and works its launcher with
--launcher-script: the disc, each preset with the values it sets, the game's own settings, a
change of five settings, and PLAY from the virtual pad. The launcher saves pictures of its pages
(XBE_LAUNCHER_SHOTS). The home page must change when the disc is taken away, because the art and
the colours of the skin come from the disc, and the launcher folder of the repository must hold
style sheets, fonts and their licence texts only. After PLAY the settings.toml must hold what the
launcher showed, and the walk of scene must reach the Create-an-Urb room.

Each run uses a fresh stage folder inside out/check. The sound is off: the PC's output is muted
until the game's log shows that it read XBE_MUTE.
"""

import argparse
import contextlib
import ctypes
import functools
import importlib
import itertools
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any, NamedTuple, Self, TypedDict

import numpy as np
import scene_walk
from numpy.typing import NDArray
from PIL import Image, ImageGrab

type Picture = NDArray[np.int_]
type PerfSample = dict[str, float]
type Box = tuple[int, int, int, int]


class FrameStats(TypedDict):
    lit: float
    mean: float
    colours: int
    size: str


GAME_LOG = "urbz.log"
STEP_SWITCH = "URBZ_STEP"
SCRUBBED = ("URBZ_AUTOSTART", "URBZ_STEP")

# A frame counts as a picture, not a black or flat screen, when all three hold.
MIN_LIT_FRACTION = 0.60  # share of pixels with luma above 24
MIN_MEAN_LUMA = 30.0
MIN_COLOURS = 4000
MIN_LAUNCHER_COLOURS = 1500
# Draw calls per frame, measured on this build: the style list before Create-an-Urb 528, its Gender
# page 585 to 618, its Hair page 353 to 376 and the rooftop in the city 801.
ROOM_MIN_DRAWS = 570
ROOM_BELOW_DRAWS = 600
HAIR_MAX_DRAWS = 450
CITY_MIN_DRAWS = 700

DRAW_RE = re.compile(r"^\d+ draw ", re.MULTILINE)
TRAP_RE = re.compile(r"guest trap|unhandled exception|failed to start|could not reserve")


def say(text: str) -> None:
    print(text, flush=True)


def load(path: Path) -> Picture:
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def frame_stats(img: Picture) -> FrameStats:
    luma = img[:, :, 0] * 0.299 + img[:, :, 1] * 0.587 + img[:, :, 2] * 0.114
    packed = (img[::2, ::2, 0] << 16) | (img[::2, ::2, 1] << 8) | img[::2, ::2, 2]
    return {
        "lit": float((luma > 24).mean()),
        "mean": float(luma.mean()),
        "colours": len(np.unique(packed)),
        "size": f"{img.shape[1]}x{img.shape[0]}",
    }


def picture_verdict(img: Picture) -> tuple[bool, str]:
    """(True, text) when the frame is a picture, (False, reason) when it is black or flat."""
    s = frame_stats(img)
    text = f"{s['size']}, lit {s['lit']:.2f}, mean luma {s['mean']:.1f}, {s['colours']} colours"
    if s["lit"] < MIN_LIT_FRACTION:
        return False, f"black frame ({text}; lit must be at least {MIN_LIT_FRACTION})"
    if s["mean"] < MIN_MEAN_LUMA:
        return False, f"dark frame ({text}; mean luma must be at least {MIN_MEAN_LUMA})"
    if s["colours"] < MIN_COLOURS:
        return False, f"flat frame ({text}; needs at least {MIN_COLOURS} colours)"
    return True, text


WM_CLOSE = 0x0010
ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2


@functools.cache
def user32() -> ctypes.WinDLL:
    dll = ctypes.WinDLL("user32", use_last_error=True)
    dll.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    dll.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    dll.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    dll.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    dll.MonitorFromWindow.restype = wintypes.HMONITOR
    dll.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    return dll


@functools.cache
def kernel32() -> ctypes.WinDLL:
    return ctypes.WinDLL("kernel32", use_last_error=True)


class Mute:
    """Mutes the default output device and puts its mute state back."""

    def __enter__(self) -> Self:
        self.volume: Any = None
        try:
            pycaw = importlib.import_module("pycaw.pycaw")
            dev = pycaw.AudioUtilities.GetSpeakers()
            try:
                self.volume = dev.EndpointVolume
            except AttributeError:
                context = importlib.import_module("comtypes").CLSCTX_ALL
                interface: type[Any] = pycaw.IAudioEndpointVolume
                self.volume = ctypes.cast(
                    dev.Activate(interface._iid_, context, None), ctypes.POINTER(interface)
                )
            self.was = self.volume.GetMute()
            self.volume.SetMute(1, None)
        except Exception as e:
            # a PC with no output device plays no sound either
            if self.volume is not None or (
                "0x80070490" not in repr(e) and "Element not found" not in repr(e)
            ):
                raise
        return self

    def __exit__(self, *_: object) -> None:
        if self.volume is not None:
            self.volume.SetMute(self.was, None)


def written_at(folder: Path) -> int:
    return folder.stat().st_mtime_ns


def junction(target: Path, link: Path) -> None:
    importlib.import_module("_winapi").CreateJunction(str(target), str(link))


def wipe(stage: Path) -> None:
    """Deletes a stage folder.

    Its links to the game files and the shader cache go first, as links.
    """
    for name in ("assets", "shadercache"):
        link = stage / name
        if link.is_junction():
            link.rmdir()
    if (stage / "assets").exists() or (stage / "shadercache").exists():
        raise SystemExit(
            f"refusing to delete {stage}: assets or shadercache in it is a real folder"
        )
    shutil.rmtree(stage, ignore_errors=True)


class Game:
    """One run of the built game in a stage folder.

    The hard disk of the run is empty, so the game has no save. settings are lines for settings.toml
    after the renderer and the window size.
    """

    def __init__(
        self,
        binary: str | Path,
        stage: str | Path,
        renderer: str,
        extra_env: dict[str, str],
        settings: str = "fps_cap = 60\nvsync = true\n",
        width: int = 1280,
        height: int = 960,
        launcher_script: str | None = None,
        launcher_shots: Path | None = None,
        evidence: Path | None = None,
    ) -> None:
        self.binary = Path(binary).resolve()
        self.stage = Path(stage).resolve()
        self.evidence = evidence
        self.walk_name = self.stage.name
        self.failed_walk: Path | None = None
        repo = Path(__file__).resolve().parent.parent
        allowed = (repo / "out" / "check").resolve()
        if self.stage == allowed or not self.stage.is_relative_to(allowed):
            raise SystemExit(
                f"refusing to wipe a stage folder that is not inside {allowed}: {self.stage}"
            )
        self.seen: set[str] = set()
        self.last_press = 0.0
        self.exe = self.stage / self.binary.name
        wipe(self.stage)
        self.stage.mkdir(parents=True)
        shutil.copy2(self.binary, self.exe)
        code = self.binary.with_suffix(".dll")
        if not code.exists():
            raise SystemExit(f"FAIL: no game code at {code}: run build.bat")
        for dll in self.binary.parent.glob("*.dll"):
            if dll != code:
                shutil.copy2(dll, self.stage)
        # After the executable, with the time of the copy: the game takes build.bat's DLL as
        # current only when it is the newer of the two, and the stage has no compiler folder to
        # build another.
        shutil.copy(code, self.stage)
        junction((repo / "assets").resolve(), self.stage / "assets")
        cache = self.binary.parent / "shadercache"
        cache.mkdir(exist_ok=True)
        junction(cache, self.stage / "shadercache")
        command = [str(self.exe)]
        if launcher_script is None:
            (self.stage / "settings.toml").write_text(
                f'renderer = "{renderer}"\ndisplay_mode = "windowed"\n'
                f"width = {width}\nheight = {height}\n{settings}"
            )
        else:
            script = self.stage / "launcher.txt"
            script.write_text(launcher_script)
            command += ["--launcher-script", str(script)]
        self.step = self.stage / "step.txt"
        self.step.write_text("NONE")
        self.cap = self.stage / "cap"
        self.cap.mkdir()
        self.log = self.stage / "logs" / GAME_LOG
        # Switches from the caller's shell that would press buttons or change what the game draws
        # and logs.
        env = {
            k: v for k, v in os.environ.items() if k not in SCRUBBED and not k.startswith("XBE_")
        }
        env.update(
            {
                "XBE_MUTE": "1",
                "XBE_BRIDGE": "1",
                "XBE_CAPTURE_DIR": str(self.cap),
                "XBE_CAPTURE_EVERY": "60",
                STEP_SWITCH: str(self.step),
            }
        )
        if launcher_script is None:
            env["XBE_SKIP_LAUNCHER"] = "1"
        else:
            env["XBE_LAUNCHER_SHOTS"] = str(launcher_shots or self.stage)
        env.update(extra_env)
        scene_walk.build_client_before_the_game()
        # The owner can be away: keep the display awake so the game keeps presenting.
        kernel32().SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
        with Mute():
            self.proc = subprocess.Popen(
                command,
                cwd=self.stage,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self.started = time.time()
            say(f"launched {self.exe} (pid {self.proc.pid}), log {self.log}")
            end = time.time() + (60 if launcher_script is None else LAUNCHER_SCRIPT_SECONDS)
            while time.time() < end and self.alive() and "XBE_MUTE" not in self.text():
                time.sleep(0.2)
            if "XBE_MUTE" not in self.text():
                self.stop()
                if launcher_script is not None:
                    launcher_script_passed(self.lines(), launcher_script)
                raise SystemExit("FAIL: the game did not log that its sound is off (XBE_MUTE)")

    def alive(self) -> bool:
        return self.proc.poll() is None

    def text(self) -> str:
        try:
            return self.log.read_text(errors="replace")
        except OSError:
            return ""

    def lines(self) -> list[str]:
        return self.text().splitlines()

    def trapped(self) -> str | None:
        for line in self.lines():
            if TRAP_RE.search(line):
                return line
        return None

    def windows(self) -> list[int]:
        """The visible top-level windows of the game."""
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd: int, _: int) -> bool:
            pid = wintypes.DWORD()
            user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self.proc.pid and user32().IsWindowVisible(hwnd):
                found.append(hwnd)
            return True

        user32().EnumWindows(each, 0)
        return found

    def captures(self) -> list[Path]:
        """The capture folders that are completely written, oldest first. Old ones are deleted."""
        dirs = sorted((d for d in self.cap.iterdir() if d.is_dir()), key=written_at)
        # The game writes final.bmp last, so the newest folder can still be in writing.
        done = [d for d in dirs[:-1] if (d / "final.bmp").exists()]
        for old in done[:-12]:
            shutil.rmtree(old, ignore_errors=True)
        return done[-12:]

    def draws(self, last: int = 1) -> list[int]:
        """Draw calls of the newest captured frames, one number per frame."""
        found: list[int] = []
        for d in self.captures()[-last:]:
            with contextlib.suppress(OSError):
                found.append(len(DRAW_RE.findall((d / "frame.txt").read_text(errors="replace"))))
        return found

    def frame(self) -> Path | None:
        """The newest captured picture, or None."""
        done = self.captures()
        return done[-1] / "final.bmp" if done else None

    def pause_captures(self, paused: bool) -> None:
        """The game takes no timed capture while its capture folder holds the file pause."""
        if paused:
            (self.cap / "pause").write_text("")
        else:
            (self.cap / "pause").unlink(missing_ok=True)

    def press(self, token: str, count: int = 1) -> None:
        """One pulse of a button, or count pulses. The game sends them on its own poll clock."""
        self.seen = {d.name for d in self.cap.iterdir() if d.is_dir()}
        self.write_step(token if count == 1 else f"{token}x{count}")
        time.sleep(0.6 if count == 1 else 0.3 + 0.45 * count)
        self.write_step("NONE")
        time.sleep(0.3)
        self.last_press = time.time()

    def fresh(self, timeout: float = 8.0) -> Picture | None:
        """The picture of a frame that the game presented after the last press, or None.

        Each call gives a later frame.
        """
        end = time.time() + timeout
        while time.time() < end and self.alive():
            new = [d for d in self.captures() if d.name not in self.seen]
            if new:
                self.seen.add(new[-1].name)
                return load(new[-1] / "final.bmp")
            time.sleep(0.2)
        return None

    def wait_draws(self, want: Callable[[int], bool], timeout: float) -> bool:
        """Waits until want(draws) holds for the newest captured frame."""
        end = time.time() + timeout
        while time.time() < end and self.alive() and not self.trapped():
            found = self.draws()
            if found and want(found[-1]):
                return True
            time.sleep(0.5)
        return False

    def fresh_frame(self, timeout: float = 10.0) -> Path | None:
        """The folder of a frame capture that the game finished after this call, or None."""
        seen = set(self.captures())
        end = time.time() + timeout
        while time.time() < end and self.alive():
            new = [d for d in self.captures() if d not in seen]
            if new:
                return new[-1]
            time.sleep(0.2)
        return None

    def write_step(self, token: str) -> None:
        # The game opens the file every 50 ms, and Windows refuses a write while it is open.
        for _ in range(20):
            try:
                self.step.write_text(token)
                return
            except OSError:
                time.sleep(0.02)

    def stop(self) -> None:
        if self.alive():
            for hwnd in self.windows():
                user32().PostMessageW(hwnd, WM_CLOSE, 0, 0)
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        kernel32().SetThreadExecutionState(ES_CONTINUOUS)
        if self.failed_walk is not None and self.log.exists():
            shutil.copy2(self.log, self.failed_walk.with_suffix(".log"))
            self.failed_walk = None


# Where the game draws a control in a 640 by 480 frame. It draws the selected control in orange.
CONTROLS = {
    "Next Menu": (150, 398, 200, 432),  # the arrows under a Create-an-Urb page
    "Backspace": (478, 274, 580, 294),  # the first key in the column beside the name keyboard
    "Enter": (478, 416, 535, 438),  # the last key in that column
    "Yes": (500, 252, 555, 276),  # in "Are you ready to enter the City with this Urb?"
}
# The name keyboard writes the name that it asks for in orange: "Enter your Urb's first name."
# and then "last name."
CONTROLS["first name"] = (175, 98, 268, 116)
CONTROLS["last name"] = (175, 170, 262, 188)
NEXT_MENU_PATIENCE = 90.0


def selected(img: Picture, control: str) -> bool:
    """True when the control is the selected one."""
    h, w, _ = img.shape
    x0, y0, x1, y1 = CONTROLS[control]
    box = img[y0 * h // 480 : y1 * h // 480, x0 * w // 640 : x1 * w // 640]
    return float(((box[:, :, 0] - box[:, :, 2]) > 60).mean()) > 0.08


def cutscene(img: Picture) -> bool:
    """True for a frame with the black bars that the game puts above and below a cutscene."""
    h = img.shape[0]
    band = img[h * 30 // 480 : h * 95 // 480]
    return float((band.sum(axis=2) > 72).mean()) < 0.05


def look(game: Game, controls: tuple[str, ...], frames: int = 4) -> str | None:
    """The first of the controls that one of the next frames shows selected, or None.

    The game fades the selected control between orange and white, so one frame can show none.
    """
    for _ in range(frames):
        img = game.fresh()
        if img is None:
            return None
        for control in controls:
            if selected(img, control):
                return control
    return None


def move_to(game: Game, control: str, token: str, count: int) -> bool:
    """Moves the cursor to a control.

    It sends count pulses at once, then single ones until a frame shows the control selected.
    """
    game.press(token, count)
    for _ in range(count + 4):
        if look(game, (control,)):
            return True
        game.press(token)
    return False


def save_png(bmp: Path, png: Path) -> tuple[bool, str]:
    png.parent.mkdir(parents=True, exist_ok=True)
    Image.open(bmp).convert("RGB").save(png)
    return picture_verdict(load(png))


def count_draws(folder: Path) -> int:
    try:
        return len(DRAW_RE.findall((folder / "frame.txt").read_text(errors="replace")))
    except OSError:
        return 0


def walk_stopped(game: Game) -> str | None:
    if not game.alive():
        return f"the game exited with code {game.proc.returncode}"
    if line := game.trapped():
        return f"the game log reports a crash: {line.strip()}"
    return None


def keep_failed_walk(game: Game) -> None:
    if path := game.frame():
        shutil.copy2(path, game.stage / "walk_fail.bmp")
    if game.evidence is not None:
        game.evidence.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        game.failed_walk = game.evidence / f"walk-fail-{stamp}-{game.walk_name}.png"
        if path:
            with contextlib.suppress(OSError):
                Image.open(path).convert("RGB").save(game.failed_walk)
        say(
            "  the log and the last frame of this walk stay in "
            f"{game.failed_walk.with_suffix('.log')} and .png"
        )


def walk_fail(game: Game, text: str) -> None:
    keep_failed_walk(game)
    say(f"FAIL: {walk_stopped(game) or text}")


def walk_note(game: Game, text: str) -> None:
    say(f"  [{time.time() - game.started:6.1f} s] {text}")


def walk_to_room(game: Game, frame: Path | None = None) -> bool:
    log = (game.evidence or game.stage) / f"{game.walk_name}-walk.log"
    if scene_walk.walk_to_room(game.proc.pid, log, lambda: walk_stopped(game), frame):
        return True
    keep_failed_walk(game)
    return False


def leave_page(game: Game, rows: int, left: Callable[[], bool]) -> str | None:
    if not move_to(game, "Next Menu", "DOWN", rows):
        return "the cursor did not reach Next Menu"
    end = time.time() + NEXT_MENU_PATIENCE
    while time.time() < end and not walk_stopped(game):
        game.press("A")
        if left():
            return None
        if look(game, ("Next Menu",)) is None:
            if left():
                return None
            if not move_to(game, "Next Menu", "DOWN", 1):
                return "the cursor left Next Menu and did not come back"
    return f"A on Next Menu did not leave the page in {NEXT_MENU_PATIENCE:.0f} s"


def walk_to_city(game: Game) -> Path | None:
    """The frame of the rooftop in the city, or None.

    The walk makes a new game and an Urb with the looks and the names that the game offers.
    """

    def fail(text: str) -> None:
        walk_fail(game, text)

    if not walk_to_room(game):
        return None
    # A press can be lost, so each page is left only when a frame shows the next one. The Hair
    # page has no room behind it, so it has fewer draws than the Gender page.
    left = {
        "Gender": lambda: game.wait_draws(lambda d: d < HAIR_MAX_DRAWS, 5),
        "Hair": lambda: look(game, ("first name",), frames=6) is not None,
    }
    for page, rows in (("Gender", 3), ("Hair", 6)):
        if why := leave_page(game, rows, left[page]):
            return fail(f"{why} on the {page} page")
        walk_note(game, f"{page} page done")
    if not move_to(game, "Backspace", "RIGHT", 10) or not move_to(game, "Enter", "DOWN", 4):
        return fail("the cursor did not reach Enter on the name keyboard")
    # The cursor stays on Enter for the last name, so A takes the first name, then the last name.
    for _ in range(6):
        game.press("A")
        shown = look(game, ("Yes", "last name", "first name"))
        if shown == "Yes":
            break
        if shown is None:
            return fail("the name keyboard is gone and the game did not ask to enter the city")
    else:
        return fail("the game did not ask to enter the city")
    walk_note(game, "names done")
    game.press("A")  # Yes
    end = time.time() + 120
    while time.time() < end:
        if walk_stopped(game):
            return fail("")
        recent = game.draws(5)
        # The game shows the district in a cutscene first, which also holds still for some seconds.
        if (
            len(recent) == 5
            and min(recent) >= CITY_MIN_DRAWS
            and max(recent) - min(recent) <= 0.02 * min(recent)
            and (last := game.frame()) is not None
            and not cutscene(load(last))
        ):
            say(f"PASS: the Urb stands in the city, {recent} draws in the last 5 captured frames")
            return game.frame()
        time.sleep(0.5)
    return fail(
        f"the city did not load and hold still in 120 s (last frames had {game.draws(5)} draws)"
    )


def switches(args: argparse.Namespace) -> dict[str, str]:
    """The --env switches as a dict."""
    pairs = (pair.partition("=") for pair in args.env or [])
    return {name: value for name, _, value in pairs}


def city_frame_passed(game: Game, path: Path, shot: Path, renderer: str) -> bool:
    ok, text = save_png(path, shot)
    if not ok:
        say(f"FAIL: the frame in the city is not a picture: {text}")
        return False
    say(f"PASS: the frame in the city is a picture ({text})")
    say(f"PASS: wrote {shot}")
    return renderer_passed(game, renderer)


def renderer_passed(game: Game, renderer: str) -> bool:
    if not draws_with(game, renderer):
        say(f"FAIL: the game log does not show that it draws with {renderer}")
        return False
    say(f"PASS: the game draws with {renderer}")
    return True


def city(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    shot = evidence / f"city-{args.renderer}.png"
    shot.unlink(missing_ok=True)
    game = Game(args.bin, args.stage, args.renderer, switches(args), evidence=evidence)
    try:
        path = walk_to_city(game)
        if path is None:
            return 1
        return 0 if city_frame_passed(game, path, shot, args.renderer) else 1
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / f"city-{args.renderer}.log")


def room_frame(game: Game, shot: Path) -> bool:
    if not walk_to_room(game, shot):
        return False
    if not game.wait_draws(lambda d: ROOM_MIN_DRAWS <= d < ROOM_BELOW_DRAWS, 10):
        say(
            f"FAIL: the last captured frame has {game.draws()} draws, the Create-an-Urb room has "
            f"{ROOM_MIN_DRAWS} to {ROOM_BELOW_DRAWS - 1}"
        )
        return False
    say(f"PASS: the game draws the Create-an-Urb room, {game.draws()[-1]} draws in the frame")
    picture, text = picture_verdict(load(shot))
    if not picture:
        say(f"FAIL: the frame of the Create-an-Urb room is not a picture: {text}")
        return False
    say(f"PASS: the frame of the Create-an-Urb room is a picture ({text})")
    say(f"PASS: wrote {shot}")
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
    env.update(switches(args))
    game = Game(args.bin, stage, args.renderer, env, evidence=evidence)
    try:
        if walk_to_city(game) is None:
            return 1
        game.pause_captures(True)
        return scene_walk.speed(game.proc.pid, panel, evidence)
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / "speed.log")


def scene(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    shot = evidence / f"scene-{args.renderer}.png"
    shot.unlink(missing_ok=True)
    game = Game(args.bin, args.stage, args.renderer, switches(args), evidence=evidence)
    try:
        return 0 if room_frame(game, shot) and renderer_passed(game, args.renderer) else 1
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / f"scene-{args.renderer}.log")


LAUNCHER_SCRIPT_SECONDS = 120
NO_DISC_WHY = "Choose the game disc first: its disc image, or the folder with its files."
LAUNCHER_PRESETS: dict[str, dict[str, str]] = {
    "Recommended": {
        "display_mode": "borderless",
        "resolution": "desktop",
        "render_percent": "100",
        "fps_cap": "60",
        "vsync": "true",
        "anisotropic_filtering": "16",
        "aspect_ratio": "auto",
        "custom_textures": "true",
        "modern_hud": "true",
        "keyboard_mouse": "true",
    },
    "Original Xbox": {
        "render_percent": "100",
        "fps_cap": "60",
        "vsync": "true",
        "anisotropic_filtering": "0",
        "aspect_ratio": "4:3",
        "custom_textures": "false",
        "hdr": "off",
        "modern_hud": "false",
        "keyboard_mouse": "false",
    },
    "Steam Deck": {
        "display_mode": "fullscreen",
        "resolution": "1280x800",
        "render_percent": "100",
        "fps_cap": "60",
        "vsync": "true",
        "anisotropic_filtering": "4",
        "aspect_ratio": "auto",
        "hdr": "off",
        "modern_hud": "true",
        "keyboard_mouse": "true",
    },
}
LAUNCHER_PICTURES = {"logo": "256x256", "backdrop": "512x256", "hero": "512x256"}
LAUNCHER_SHOTS = (
    "launcher-home.png",
    "launcher-nodisc.png",
    "launcher-preset-original-xbox.png",
    "launcher-preset-steam-deck.png",
    "launcher-preset-recommended.png",
    "launcher-game.png",
    "launcher-controls.png",
    "launcher-display.png",
)
SAVED_BY_PLAY: dict[str, object] = {
    "display_mode": "windowed",
    "width": 1280,
    "height": 720,
    "aspect_ratio": "auto",
    "fps_cap": 60,
    "vsync": True,
    "anisotropic_filtering": 16,
    "render_percent": 100,
    "custom_textures": True,
    "modern_hud": False,
    "keyboard_mouse": True,
    "mouse_camera": 125,
}
SKIN_FILE_KINDS = (".rcss", ".ttf", ".otf", ".txt")
MIN_DISC_LOOK_SHARE = 0.50
LAUNCHER_LINE_RE = re.compile(r"launcher-script: (PASS|FAIL) (.*)")


def preset_expects(settings: dict[str, str]) -> list[str]:
    return [f"expect setting:{key} {value}" for key, value in settings.items()]


def launcher_commands(disc: Path, presets: dict[str, dict[str, str]]) -> str:
    """The script of the launcher check, for macos_drive.py too.

    presets are in the order of the home page, with Recommended first.
    """
    recommended, *others = enumerate(presets)
    lines = [
        "wait 1000",
        "expect page home",
        "expect disc-state ready",
        "expect play on",
        "expect preset Recommended",
        *preset_expects(presets["Recommended"]),
        "expect setting:mouse_camera 100",
        *(f"expect picture:{name} {size}" for name, size in LAUNCHER_PICTURES.items()),
        "expect style disc",
        "wait 300",
        "shot launcher-home",
        "disc none",
        "expect play off",
        f"expect play-why {NO_DISC_WHY}",
        "expect style none",
        "wait 300",
        "shot launcher-nodisc",
        f"disc {disc}",
        "expect disc-state ready",
        "expect play on",
        "expect style disc",
    ]
    for index, name in (*others, recommended):
        lines += [
            f"click #preset:{index}",
            f"expect preset {name}",
            *preset_expects(presets[name]),
            "wait 300",
            f"shot launcher-preset-{name.lower().replace(' ', '-')}",
        ]
    lines += [
        "click #tab:Game",
        "expect page settings:Game",
        "mouse #set:modern_hud",
        "expect focus set:modern_hud",
        "key Right",
        "expect setting:modern_hud false",
        "expect preset Custom",
        "key R",
        "expect setting:modern_hud true",
        "expect preset Recommended",
        "wait 300",
        "shot launcher-game",
        "click #tab:Controls",
        "expect page settings:Controls",
        "mouse #set:keyboard_mouse",
        "expect focus set:keyboard_mouse",
        "key Right",
        "expect setting:keyboard_mouse false",
        "expect preset Custom",
        "key R",
        "expect setting:keyboard_mouse true",
        "expect preset Recommended",
        "mouse #set:mouse_camera",
        "expect focus set:mouse_camera",
        "key Right",
        "expect setting:mouse_camera 125",
        "expect preset Recommended",
        "wait 300",
        "shot launcher-controls",
        "click #tab:Display",
        "expect page settings:Display",
        "mouse #set:display_mode",
        "expect focus set:display_mode",
        "key Right",
        "expect setting:display_mode windowed",
        "mouse #set:resolution",
        "expect focus set:resolution",
        "key Left",
        "expect setting:resolution 1280x720",
        "expect preset Custom",
        "wait 300",
        "shot launcher-display",
        "click #tab:Game",
        "mouse #set:modern_hud",
        "key Right",
        "expect setting:modern_hud false",
        "click #tab:home",
        "expect page home",
        "expect play on",
        "pad start",
    ]
    return "\n".join(lines) + "\n"


def launcher_script_passed(lines: list[str], script: str) -> bool:
    expected = sum(line.startswith("expect ") for line in script.splitlines())
    results = [m.groups() for line in lines if (m := LAUNCHER_LINE_RE.search(line))]
    for verdict, text in results:
        say(f"{verdict}: launcher: {text}")
    passed = sum(verdict == "PASS" for verdict, _ in results)
    finished = any("launcher-script: finished with 0 failures" in line for line in lines)
    if passed != expected or len(results) != expected or not finished:
        say(
            f"FAIL: the launcher script did not pass each of its {expected} checks"
            f" ({passed} passed, {len(results) - passed} failed)"
        )
        return False
    say(f"PASS: the launcher script passed each of its {expected} checks")
    return True


def skin_in_repo(repo: Path) -> bool:
    folder = repo / "launcher"
    if not (folder / "skin.rcss").is_file():
        say("FAIL: the repository has no skin at launcher/skin.rcss")
        return False
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    other = [str(p.relative_to(repo)) for p in files if p.suffix.lower() not in SKIN_FILE_KINDS]
    if other:
        say(f"FAIL: launcher/ holds files that are no style sheet, font or licence text: {other}")
        return False
    say(
        f"PASS: launcher/ holds style sheets, fonts and their licence texts only"
        f" ({len(files)} files), so the repository gives the launcher no picture"
    )
    return True


def disc_look_share(with_disc: Path, without_disc: Path) -> float | None:
    a, b = load(with_disc), load(without_disc)
    if a.shape != b.shape:
        return None
    return float((np.abs(a - b).max(axis=2) > 24).mean())


def skin_drawn_from_disc(lines: list[str]) -> bool:
    text = "\n".join(lines)
    wanted = ["launcher skin: colours from the disc:"] + [
        f"launcher: picture disc:{name}, {size.replace('x', ' by ')}"
        for name, size in LAUNCHER_PICTURES.items()
    ]
    missing = [line for line in wanted if line not in text]
    if missing:
        say(f"FAIL: the log lacks the lines of a skin that draws from the disc: {missing}")
        return False
    say(
        "PASS: the log shows the colours measured from the disc and the pictures"
        f" {sorted(LAUNCHER_PICTURES)} loaded for the page"
    )
    return True


def shots_are_pictures(evidence: Path) -> bool:
    ok = True
    for name in LAUNCHER_SHOTS:
        colours = frame_stats(load(evidence / name))["colours"]
        if colours < MIN_LAUNCHER_COLOURS:
            say(
                f"FAIL: {name} is flat: {colours} colours,"
                f" a page has at least {MIN_LAUNCHER_COLOURS}"
            )
            ok = False
    if ok:
        say(
            f"PASS: each of the {len(LAUNCHER_SHOTS)} pictures shows a page: none has fewer than"
            f" {MIN_LAUNCHER_COLOURS} colours"
        )
    return ok


def saved_by_play(game: Game) -> bool:
    try:
        written = tomllib.loads((game.stage / "settings.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        say(f"FAIL: PLAY left no settings.toml that can be read: {e}")
        return False
    wrong = {k: written.get(k) for k, value in SAVED_BY_PLAY.items() if written.get(k) != value}
    disc = written.get("disc", "")
    try:
        same_disc = bool(disc) and Path(disc).samefile(game.stage / "assets")
    except OSError:
        same_disc = False
    if not same_disc:
        wrong["disc"] = disc
    if wrong:
        say(f"FAIL: settings.toml after PLAY has other values than the launcher showed: {wrong}")
        return False
    say(f"PASS: PLAY wrote settings.toml with {SAVED_BY_PLAY} and the disc {disc}")
    return True


def launcher(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    room_shot = evidence / "launcher-room.png"
    log_copy = evidence / "launcher.log"
    for name in (*LAUNCHER_SHOTS, room_shot.name, log_copy.name):
        (evidence / name).unlink(missing_ok=True)
    ok = skin_in_repo(Path(__file__).resolve().parent.parent)
    stage = Path(args.stage).resolve()
    script = launcher_commands(stage / "assets", LAUNCHER_PRESETS)
    try:
        game = Game(
            args.bin,
            stage,
            "",
            switches(args),
            launcher_script=script,
            launcher_shots=evidence,
            evidence=evidence,
        )
    except SystemExit:
        with contextlib.suppress(OSError):
            shutil.copy2(stage / "logs" / GAME_LOG, log_copy)
        raise
    try:
        lines = game.lines()
        opened = re.search(r"launcher: open, (.*)", game.text())
        if opened:
            say(f"PASS: a start with no settings.toml opens the launcher: {opened.group(1)}")
        else:
            say("FAIL: the game did not open its launcher")
            ok = False
        ok = launcher_script_passed(lines, script) and ok
        ok = skin_drawn_from_disc(lines) and ok
        broken = [line.strip() for line in lines if "launcher: rmlui:" in line]
        if broken:
            say(f"FAIL: RmlUi warns about the pages or the style of the launcher: {broken[:5]}")
            ok = False
        else:
            say("PASS: RmlUi logs no warning and no error about the pages or the style")
        missing = [name for name in LAUNCHER_SHOTS if not (evidence / name).exists()]
        if missing:
            say(f"FAIL: the launcher saved no picture {missing}")
            ok = False
        else:
            say(
                f"PASS: the launcher saved {len(LAUNCHER_SHOTS)} pictures of its pages"
                f" in {evidence}"
            )
            ok = shots_are_pictures(evidence) and ok
            share = disc_look_share(evidence / LAUNCHER_SHOTS[0], evidence / LAUNCHER_SHOTS[1])
            if share is None:
                say("FAIL: the home page with the disc and without it have different sizes")
                ok = False
            elif share >= MIN_DISC_LOOK_SHARE:
                say(
                    f"PASS: the launcher takes its look from the disc: {share:.0%} of the home"
                    f" page changes when the disc is taken away (at least"
                    f" {MIN_DISC_LOOK_SHARE:.0%})"
                )
            else:
                say(
                    f"FAIL: the launcher does not take its look from the disc: {share:.0%} of the"
                    f" home page changes when the disc is taken away (at least"
                    f" {MIN_DISC_LOOK_SHARE:.0%})"
                )
                ok = False
        if any(line.rstrip().endswith("launcher: PLAY") for line in lines):
            say("PASS: PLAY in the launcher started the game")
        else:
            say("FAIL: PLAY in the launcher did not start the game")
            ok = False
        ok = saved_by_play(game) and ok
        ok = room_frame(game, room_shot) and ok
        return 0 if ok else 1
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, log_copy)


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


def perf_samples(lines: list[str]) -> list[PerfSample]:
    """One dict for each second the game logged: the three perf lines of that second together."""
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


CAPTURED_RE = re.compile(r"\[\s*([\d.]+)\] \w+: frame captured to")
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


def perf(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    extra = {"XBE_PERF": "1", **switches(args)}
    game = Game(args.bin, args.stage, args.renderer, extra, evidence=evidence)
    game.walk_name = f"perf-{args.label}"
    try:
        if walk_to_city(game) is None or (args.uncapped and not turn_uncapped(game)):
            return 1
        game.pause_captures(True)
        start = len(perf_samples(game.lines())) + args.settle
        end = start + args.seconds
        say(f"measuring perf seconds {start} to {end - 1}")
        while len(perf_samples(game.lines())) < end:
            if not game.alive() or game.trapped():
                say("FAIL: the game stopped or crashed while it was measured")
                return 1
            time.sleep(1.0)
        samples = perf_samples(game.lines())
        window = samples[start:end]
        pressed_at = game.last_press - game.started
        old = set(game.captures())
        game.pause_captures(False)
        shown = time.time() + 30
        while time.time() < shown and not set(game.captures()) - old:
            time.sleep(0.5)
        new = [d for d in game.captures() if d not in old]
        folder = new[-1] if new else None
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / f"perf-{args.label}.log")
    if not draws_with(game, args.renderer):
        say(f"FAIL: the game log does not show that it draws with {args.renderer}")
        return 1
    result: dict[str, object] = {
        "label": args.label,
        "renderer": args.renderer,
        "uncapped": args.uncapped,
        "env": extra,
        "first_second": start,
        "settle": args.settle,
        "seconds": args.seconds,
        "frames": round(sum(s["fps"] for s in window)),
        "samples": window,
    }
    failed = False
    if any(s["draws"] < CITY_MIN_DRAWS for s in window):
        say("FAIL: a measured second is not in the city")
        failed = True
    counts = sorted(s["draws"] for s in window)
    if counts[-1] - counts[0] > 0.02 * counts[0]:
        say(
            "FAIL: the scene did not hold still: "
            f"{counts[0]:.0f} to {counts[-1]:.0f} draws per frame"
        )
        failed = True
    middle = statistics.median(counts)
    if args.draws and abs(middle - args.draws) > 0.01 * args.draws:
        say(
            f"FAIL: the scene has {middle:.0f} draws per frame, not {args.draws}: "
            "another run to compare with drew other frames"
        )
        failed = True
    built = sum(s["shaders"] + s["psos"] for s in window)
    if built:
        say(
            f"FAIL: the game built {built:.0f} shaders or pipelines in the measured seconds: "
            "use a longer --settle"
        )
        failed = True
    if samples[start]["t"] <= pressed_at:
        say("FAIL: the walk still pressed buttons in the measured seconds: use a longer --settle")
        failed = True
    # A second holds the frames before its perf line, so a capture up to a second before the first
    # line counts.
    captured = [float(m.group(1)) for m in CAPTURED_RE.finditer(game.text())]
    if any(samples[start]["t"] - 1.5 <= t <= samples[end - 1]["t"] for t in captured):
        say("FAIL: the game took a frame capture in the measured seconds: use a longer --settle")
        failed = True
    if folder is None:
        say("FAIL: no frame capture after the measurement")
        failed = True
    else:
        ok, text = save_png(folder / "final.bmp", evidence / f"perf-{args.label}.png")
        draws = count_draws(folder)
        result["end_frame_draws"] = draws
        if not ok or draws < CITY_MIN_DRAWS:
            say(f"FAIL: the frame after the measurement is not the city ({text}, {draws} draws)")
            failed = True
    stats: dict[str, dict[str, float]] = {}
    for name in sorted(window[0]):
        values = [s[name] for s in window]
        stats[name] = {
            "median": statistics.median(values),
            "mean": statistics.fmean(values),
            "min": min(values),
            "max": max(values),
        }
    result["stats"] = stats
    (evidence / f"perf-{args.label}.json").write_text(json.dumps(result, indent=1))
    say(
        f"perf {args.label}: {args.renderer}, {len(window)} s, {result['frames']} frames, "
        f"{stats['fps']['median']:.1f} fps median"
    )
    say("  per frame, ms    " + " ".join(f"{c:>9}" for c in PERF_COLUMNS))
    for row in ("median", "min", "max"):
        say(f"  {row:<16} " + " ".join(f"{stats[c][row]:9.2f}" for c in PERF_COLUMNS))
    say(
        f"{'FAIL' if failed else 'PASS'}: perf {args.label}, "
        f"wrote {evidence / f'perf-{args.label}.json'}"
    )
    return 1 if failed else 0


SWITCH_RE = re.compile(
    r"perf: from here XBE_NO_STATE_DIRTY is (on|off) and XBE_NO_DRAW_REUSE is (on|off)"
)
DRAW_LINE_RE = re.compile(r"\d+ (draw|clear) ")
DRAWS_MAX_OFF = 0.20
PER_DRAW_COLUMNS = ("state", "draw")


def draws_near(draws: float, reference: int) -> bool:
    return abs(draws - reference) <= DRAWS_MAX_OFF * reference


STILL_MAX_CHANGE = 0.005


def draw_list(folder: Path) -> list[str]:
    """The clear and draw lines of a captured frame.

    A line names the target, the shaders, the textures, the vertex count and the render states of
    one draw, so two frames with the same list ask the same work of the renderer.
    """
    text = (folder / "frame.txt").read_text(errors="replace")
    return [line.rstrip() for line in text.splitlines() if DRAW_LINE_RE.match(line)]


def pause_in_city(game: Game) -> bool:
    """True when the pause menu is open over the rooftop.

    The game opens no pause menu before the talk with the guitar player ends. A starts that talk
    and moves it on, so the walk presses START and then A until two frames in a row are the same
    picture.
    """
    game.press("A")
    for _ in range(20):
        time.sleep(3.0)
        game.press("START")
        time.sleep(2.0)
        one = game.fresh_frame()
        two = game.fresh_frame() if one else None
        if one is None or two is None:
            break
        img = load(two / "final.bmp")
        moved = float((np.abs(img - load(one / "final.bmp")).sum(axis=2) > 0).mean())
        if (
            not cutscene(img)
            and count_draws(two) >= CITY_MIN_DRAWS
            and moved <= STILL_MAX_CHANGE
            and draw_list(one) == draw_list(two)
        ):
            say(f"the pause menu is open over the rooftop, {count_draws(two)} draws per frame")
            return True
        game.press("A")
    say("FAIL: the pause menu did not open over the rooftop")
    return False


class Measured(NamedTuple):
    windows: list[tuple[str, list[PerfSample]]]
    shots: list[Path]


UNCAPPED_LINE = "perf: from here the frame cap is 0 and vsync is off"


def measured_turns(game: Game, args: argparse.Namespace) -> Measured | None:
    first = game.fresh_frame()
    if first is None:
        say("FAIL: no frame capture before the measurement")
        return None
    if args.draws and not draws_near(count_draws(first), args.draws):
        say(
            f"FAIL: the scene has {count_draws(first)} draws per frame, more than "
            f"{DRAWS_MAX_OFF:.0%} away from {args.draws}: it is another scene"
        )
        return None
    shots = [first]
    windows: list[tuple[str, list[PerfSample]]] = []
    game.pause_captures(True)
    for turn in range(2 * args.windows):
        old = turn % 2 == 0
        mark = len(game.lines())
        for name in args.switch:
            if old:
                (game.cap / name).write_text("")
            else:
                (game.cap / name).unlink(missing_ok=True)
        # The game looks for the files once a second and logs each change. The seconds after
        # that line ran one way.
        end = time.time() + 10
        while not any(SWITCH_RE.search(line) for line in game.lines()[mark:]):
            if time.time() > end or not game.alive():
                say(
                    "FAIL: the game did not log that it changed the switches: "
                    "its SDK is older than this mode"
                )
                return None
            time.sleep(0.2)
        mark += next(i for i, line in enumerate(game.lines()[mark:]) if SWITCH_RE.search(line))
        while len(perf_samples(game.lines()[mark:])) < 1 + args.seconds:
            if not game.alive() or game.trapped():
                say("FAIL: the game stopped or crashed while it was measured")
                return None
            time.sleep(0.5)
        windows.append(
            ("old" if old else "new", perf_samples(game.lines()[mark:])[1 : 1 + args.seconds])
        )
        # A capture after each turn shows that the turn drew the frame from before the
        # measurement.
        game.pause_captures(False)
        shot = game.fresh_frame(30.0)
        game.pause_captures(True)
        if shot is None:
            say("FAIL: no frame capture after a turn")
            return None
        shots.append(shot)
    for name in args.switch:
        (game.cap / name).unlink(missing_ok=True)
    return Measured(windows, shots)


def turn_uncapped(game: Game) -> bool:
    mark = len(game.lines())
    (game.cap / "uncapped").write_text("")
    end = time.time() + 10
    while not any(UNCAPPED_LINE in line for line in game.lines()[mark:]):
        if time.time() > end or not game.alive():
            say(
                "FAIL: the game did not log that it turned the frame cap and vsync off: "
                "its SDK is older than --then-uncapped"
            )
            return False
        time.sleep(0.2)
    return True


def ab_report(
    game: Game,
    args: argparse.Namespace,
    label: str,
    uncapped: bool,
    measured: Measured,
    failed: bool,
) -> bool:
    evidence = Path(args.evidence).resolve()
    windows, shots = measured
    every = [s for _, samples in windows for s in samples]
    counts = sorted(s["draws"] for s in every)
    if counts[0] < CITY_MIN_DRAWS or counts[-1] - counts[0] > 0.02 * counts[0]:
        say(f"FAIL: the scene did not hold: {counts[0]:.0f} to {counts[-1]:.0f} draws per frame")
        failed = True
    built = sum(s["shaders"] + s["psos"] for s in every)
    if built:
        say(f"FAIL: the game built {built:.0f} shaders or pipelines in the measured seconds")
        failed = True
    result: dict[str, object] = {
        "label": label,
        "renderer": args.renderer,
        "switches": args.switch,
        "seconds": args.seconds,
        "uncapped": uncapped,
        "draws": [counts[0], counts[-1]],
        "windows": [{"code": code, "samples": samples} for code, samples in windows],
    }
    captured = [float(m.group(1)) for m in CAPTURED_RE.finditer(game.text())]
    if any(part[0]["t"] - 1.5 <= t <= part[-1]["t"] for _, part in windows for t in captured):
        say("FAIL: the game took a frame capture in a measured second")
        failed = True
    middle = statistics.median(counts)
    if args.draws and not draws_near(middle, args.draws):
        say(
            f"FAIL: the scene has {middle:.0f} draws per frame, more than "
            f"{DRAWS_MAX_OFF:.0%} away from {args.draws}: it is another scene"
        )
        failed = True
    save_png(shots[0] / "final.bmp", evidence / f"ab-{label}-first.png")
    ok, text = save_png(shots[-1] / "final.bmp", evidence / f"ab-{label}-last.png")
    base, one = load(shots[0] / "final.bmp"), draw_list(shots[0])
    moved: list[float] = []
    other: list[int] = []
    for shot in shots[1:]:
        two = draw_list(shot)
        moved.append(float((np.abs(load(shot / "final.bmp") - base).sum(axis=2) > 0).mean()))
        other.append(sum(a != b for a, b in zip(one, two, strict=False)) + abs(len(one) - len(two)))
    result["frames"] = {
        "captures": len(shots),
        "draw_lines": len(one),
        "pixels_changed": moved,
        "draw_lines_changed": other,
    }
    say(
        f"{len(moved)} frames, one after each turn, against the frame before the measurement: "
        f"at most {max(moved):.4f} of the pixels changed, "
        f"at most {max(other)} of {len(one)} draw lines changed"
    )
    if not ok or len(draw_list(shots[-1])) < CITY_MIN_DRAWS:
        say(f"FAIL: the frame after the measurement is not the city ({text})")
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
    result["median"] = stats
    result["passed"] = not failed
    scaled: dict[str, PerfSample] = {}
    if args.draws and middle:
        scaled = {
            code: {name: stats[code][name] * args.draws / middle for name in PER_DRAW_COLUMNS}
            for code in ("old", "new")
        }
        result["reference_draws"] = args.draws
        result["median_at_reference_draws"] = scaled
    (evidence / f"ab-{label}.json").write_text(json.dumps(result, indent=1))
    say(
        f"ab {label}: {args.renderer}, {' and '.join(args.switch)}, "
        f"{args.windows} windows of {args.seconds} s for each code"
    )
    say("  per frame, ms    " + " ".join(f"{c:>9}" for c in PERF_COLUMNS))
    for code in ("old", "new"):
        say(
            f"  {code + ' code, median':<16} "
            + " ".join(f"{stats[code][c]:9.2f}" for c in PERF_COLUMNS)
        )
    if scaled and middle != args.draws:
        say(
            f"  scaled from {middle:g} to {args.draws} draws per frame:"
            + "".join(
                f" {name} {scaled['old'][name]:.2f} -> {scaled['new'][name]:.2f},"
                for name in PER_DRAW_COLUMNS
            ).rstrip(",")
        )
    say(
        "  frames per second, median: "
        f"old code {stats['old']['fps']:.1f}, new code {stats['new']['fps']:.1f}"
    )
    say(f"{'FAIL' if failed else 'PASS'}: ab {label}, wrote {evidence / f'ab-{label}.json'}")
    return not failed


def ab(args: argparse.Namespace) -> int:
    """The old code and the new code in one run of the game, in turns, on one scene.

    The files no_state_dirty and no_draw_reuse in the capture folder turn the old code on while
    the game runs. A frame is captured before the measurement and after each turn. With --still
    the game is paused first, which stops the people on the rooftop, and the check fails when one
    of the later frames is not the first frame. Then both codes drew the same frames.
    With --then-uncapped LABEL the same game then turns the frame cap and vsync off with the file
    uncapped in the capture folder and measures both codes again, for LABEL.
    """
    # Only the Vulkan renderer set all the state of every draw before the change. Direct3D 12
    # reused it already.
    args.switch = args.switch or ["no_state_dirty"] + (
        ["no_draw_reuse"] if args.renderer == "vulkan" else []
    )
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    if args.then_uncapped and (args.uncapped or args.then_uncapped == args.label):
        say("FAIL: --then-uncapped needs a run with the frame cap and a label of its own")
        return 1
    game = Game(args.bin, args.stage, args.renderer, {"XBE_PERF": "1"}, evidence=evidence)
    game.walk_name = f"ab-{args.label}"
    runs: list[tuple[str, bool, Measured]] = []
    finished = False
    try:
        city_shot = evidence / f"ab-{args.label}-city.png"
        city_shot.unlink(missing_ok=True)
        path = walk_to_city(game)
        if path is None or not city_frame_passed(game, path, city_shot, args.renderer):
            return 1
        if args.still and not pause_in_city(game):
            return 1
        if args.uncapped and not turn_uncapped(game):
            return 1
        measured = measured_turns(game, args)
        if measured is None:
            return 1
        runs.append((args.label, args.uncapped, measured))
        finished = not args.then_uncapped
        if args.then_uncapped and turn_uncapped(game):
            game.pause_captures(False)
            again = measured_turns(game, args)
            if again is not None:
                shots = [measured.shots[0], *again.shots]
                runs.append((args.then_uncapped, True, Measured(again.windows, shots)))
                finished = True
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / f"ab-{args.label}.log")
    failed = not finished
    if not draws_with(game, args.renderer):
        say(f"FAIL: the game log does not show that it draws with {args.renderer}")
        failed = True
    passed = [ab_report(game, args, *run, failed=failed) for run in runs]
    if args.then_uncapped:
        parts = [
            f"{run[0]} {'PASS' if ok else 'FAIL'}" for run, ok in zip(runs, passed, strict=True)
        ]
        if not finished:
            parts.append(f"{args.then_uncapped} not measured")
        say(f"{'PASS' if finished and all(passed) else 'FAIL'}: ab {', '.join(parts)}")
    return 0 if finished and all(passed) else 1


WINDOW_W, WINDOW_H = 1280, 960
START_KEYS = (
    'aspect_ratio = "auto"\nultrawide = false\nhdr = "on"\nhdr_paper_white = 250\nhdr_peak = 600\n'
    "fps_cap = 60\nvsync = true\n"
)
HDR_ROWS = ("HDR", "Paper white", "Peak brightness")
DISPLAY_ROWS = ("Aspect ratio", "Ultrawide", *HDR_ROWS)
ASPECTS = {"4:3": 4 / 3, "16:9": 16 / 9, "16:10": 16 / 10, "21:9": 21 / 9, "32:9": 32 / 9}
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
    "aspect_ratio=auto",
    "display_mode=Borderless",
    "display_mode=Windowed",
]
NO_UI_EFFECT = "No effect in this build"
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10


def picture_box(setting: str, wider: bool, width: int, height: int) -> Box:
    shape = width / height if setting == "auto" else ASPECTS[setting]
    aspect = 16 / 9 if shape >= 1.5 else 4 / 3
    if wider and shape > 16 / 9 * 1.01:
        aspect = min(shape, 16 / 9 * 4)
    w = min(width, height * aspect)
    h = w / aspect
    return round((width - w) / 2), round((height - h) / 2), round(w), round(h)


def lit_box(bmp: Path) -> Box | None:
    box = Image.open(bmp).convert("L").point(lambda v: 255 if v > 24 else 0).getbbox()
    return (box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None


def box_matches(got: Box | None, want: Box) -> bool:
    return (
        got is not None
        and all(0 <= g - w <= 1 for g, w in zip(got[:2], want[:2], strict=False))
        and all(0 <= w - g <= 1 for g, w in zip(got[2:], want[2:], strict=False))
    )


def desktop(game: Game) -> tuple[int, int]:
    hwnds = game.windows()
    handle = user32().MonitorFromWindow(hwnds[0] if hwnds else None, MONITOR_DEFAULTTOPRIMARY)
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    user32().GetMonitorInfoW(handle, ctypes.byref(info))
    r = info.monitor
    return r.right - r.left, r.bottom - r.top


class Panel:
    def __init__(self, game: Game) -> None:
        self.game = game
        self.path = game.stage / "panel.txt"
        self.path.write_text("")
        self.sent = 0

    def send(self, *commands: str) -> bool:
        for _ in range(50):
            try:
                with Path(self.path).open("a", encoding="utf-8") as f:
                    f.write("".join(c + "\n" for c in commands))
                break
            except OSError:
                time.sleep(0.02)
        self.sent += len(commands)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if len(re.findall(r"overlay: panel command ", self.game.text())) >= self.sent:
                return True
            time.sleep(0.1)
        return False

    def open(self) -> tuple[list[str], dict[str, str]] | None:
        mark = len(self.game.lines())
        if not self.send("open"):
            return None
        end = time.monotonic() + 5
        while time.monotonic() < end:
            text = "\n".join(self.game.lines()[mark:])
            if rows := re.search(r"overlay: the settings panel draws the rows (.*)", text):
                says = dict(re.findall(r"overlay: the (\w+) row says: (.*)", text))
                return rows.group(1).strip().split(", "), says
            time.sleep(0.2)
        return None


def fresh_present(game: Game, timeout: float = 15) -> Path | None:
    seen = set(game.captures())
    end = time.monotonic() + timeout
    while time.monotonic() < end and game.alive():
        new = [d for d in game.captures() if d not in seen]
        if len(new) >= 3 and (new[1] / "present.bmp").exists():
            return new[1] / "present.bmp"
        time.sleep(0.2)
    return None


def measure(
    game: Game, label: str, want: Box, width: int, height: int, png: Path, tries: int = 4
) -> bool:
    got = None
    for _ in range(tries):
        bmp = fresh_present(game)
        if bmp is None:
            break
        img = Image.open(bmp)
        img.convert("RGB").save(png)
        if img.size != (width, height):
            say(
                f"FAIL: {label}: the window picture is {img.size[0]}x{img.size[1]}, expected "
                f"{width}x{height}"
            )
            return False
        got = lit_box(bmp)
        if got is not None and box_matches(got, want):
            say(
                f"PASS: {label}: picture {got[2]}x{got[3]} at x={got[0]} y={got[1]}"
                f" (expected {want[2]}x{want[3]} at x={want[0]} y={want[1]})"
            )
            return True
    say(f"FAIL: {label}: picture {got}, expected {want} (x, y, width, height)")
    return False


def wait_line(game: Game, pattern: str, since: int, timeout: float = 10) -> re.Match[str] | None:
    end = time.monotonic() + timeout
    while time.monotonic() < end and game.alive():
        if m := re.search(pattern, "\n".join(game.lines()[since:])):
            return m
        time.sleep(0.2)
    return None


def keep_on_top(hwnd: int, on: bool) -> None:
    flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    user32().SetWindowPos(hwnd, HWND_TOPMOST if on else HWND_NOTOPMOST, 0, 0, 0, 0, flags)


def window_shot(game: Game, png: Path) -> Picture | None:
    hwnds = game.windows()
    if not hwnds:
        return None
    hwnd = hwnds[0]
    keep_on_top(hwnd, True)
    try:
        time.sleep(1.0)
        rect, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        user32().GetClientRect(hwnd, ctypes.byref(rect))
        user32().ClientToScreen(hwnd, ctypes.byref(origin))
        shot = ImageGrab.grab(
            bbox=(origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom),
            all_screens=True,
        ).convert("RGB")
    finally:
        keep_on_top(hwnd, False)
    shot.save(png)
    return np.asarray(shot).astype(int)


def panel_seen(img: Picture) -> tuple[bool, str]:
    h, w, _ = img.shape
    middle = img[int(h * 0.3) : int(h * 0.7), int(w * 0.4) : int(w * 0.6)].reshape(-1, 3)
    median = np.median(middle, axis=0)
    even = float((np.abs(middle - median).max(axis=1) <= 20).mean())
    dark = median @ np.array([0.299, 0.587, 0.114]) < 100 and median.max() - median.min() <= 40
    text = (
        f"the middle of the window is {even:.2f} one colour, median {median.astype(int).tolist()}"
    )
    return dark and even >= 0.6, text


def check_rows(labels: list[str], says: dict[str, str], renderer: str) -> bool:
    if missing := [row for row in DISPLAY_ROWS if row not in labels]:
        say(f"FAIL: {renderer}: the settings panel has no row {missing}: it draws {labels}")
        return False
    say(f"PASS: {renderer}: the settings panel draws {', '.join(DISPLAY_ROWS)}")
    for row in ("Ultrawide", "HDR"):
        if row not in says:
            say(f"FAIL: {renderer}: the log does not say what the {row} row says")
            return False
    return True


def loaded_keys(game: Game, renderer: str) -> bool:
    for line in START_KEYS.splitlines()[:5]:
        if line.replace('"', "'") not in game.text():
            say(f"FAIL: {renderer}: the log does not show the loaded setting {line}")
            return False
    say(f"PASS: {renderer}: the game loaded {', '.join(START_KEYS.splitlines()[:5])}")
    return True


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


def display_vulkan(game: Game, evidence: Path) -> bool:
    width, height, setting, ultrawide = WINDOW_W, WINDOW_H, "auto", False
    if not loaded_keys(game, "vulkan"):
        return False
    if not (m := re.search(r"vulkan: hdr = on has no effect.*", game.text())):
        say("FAIL: vulkan: the log does not say that hdr = on has no effect")
        return False
    say(f"PASS: log line: {m.group(0)}")
    if not measure(
        game,
        f"city, {width}x{height} window, aspect_ratio auto",
        picture_box(setting, False, width, height),
        width,
        height,
        evidence / "01-start.png",
    ):
        return False
    panel = Panel(game)
    if (opened := panel.open()) is None:
        say("FAIL: vulkan: the game did not open the settings panel")
        return False
    labels, says = opened
    if not check_rows(labels, says, "vulkan"):
        return False
    hdr_says = "HDR is off: the hdr setting needs the Direct3D 12 renderer."
    if says["HDR"] != hdr_says:
        say(f"FAIL: vulkan: the HDR row says {says['HDR']!r}, expected {hdr_says!r}")
        return False
    say(f"PASS: vulkan: the HDR row says {says['HDR']!r}")
    wider = NO_UI_EFFECT not in says["Ultrawide"]
    say(
        f"  the Ultrawide row says {says['Ultrawide']!r}: the check expects "
        f"{'a wider picture' if wider else 'a 16:9 picture with side bars'} on a shape wider than "
        "16:9"
    )
    if (shot := fresh_present(game)) is None:
        say("FAIL: vulkan: no capture of the window with the settings panel")
        return False
    Image.open(shot).convert("RGB").save(evidence / "02-panel-vulkan.png")
    say(f"PASS: wrote {evidence / '02-panel-vulkan.png'}")
    if not panel.send("close"):
        return False

    for number, command in enumerate(DISPLAY_CHANGES, 3):
        key, value = command.split("=")
        if key == "aspect_ratio":
            setting = value
        elif key == "ultrawide":
            ultrawide = value == "1"
        elif key == "resolution":
            width, height = (int(n) for n in value.split("x"))
        if not panel.send("open", command, "apply", "close"):
            say(f"FAIL: the game did not take the panel command {command}")
            return False
        size = desktop(game) if command == "display_mode=Borderless" else (width, height)
        mode = "borderless on the display" if size != (width, height) else "window"
        label = (
            f"{command}: {size[0]}x{size[1]} {mode}, aspect_ratio {setting}, ultrawide "
            f"{'on' if ultrawide else 'off'}"
        )
        name = command.replace("=", "-").replace(":", "x")
        if not measure(
            game,
            label,
            picture_box(setting, ultrawide and wider, *size),
            *size,
            evidence / f"{number:02d}-{name}.png",
            tries=8,
        ):
            return False

    if not panel.send("open", "save", "close"):
        say("FAIL: the game did not save the settings")
        return False
    time.sleep(0.5)
    want = [
        f"aspect_ratio = '{setting}'",
        f"ultrawide = {'true' if ultrawide else 'false'}",
        f"width = {width}",
        f"height = {height}",
        "hdr = 'on'",
        "hdr_paper_white = 250",
        "hdr_peak = 600",
    ]
    return saved(game.stage, want)


class LUID(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]


class PathSource(ctypes.Structure):
    _fields_ = [
        ("adapter", LUID),
        ("id", wintypes.UINT),
        ("mode", wintypes.UINT),
        ("status", wintypes.UINT),
    ]


class PathTarget(ctypes.Structure):
    _fields_ = [
        ("adapter", LUID),
        ("id", wintypes.UINT),
        ("mode", wintypes.UINT),
        ("technology", wintypes.UINT),
        ("rotation", wintypes.UINT),
        ("scaling", wintypes.UINT),
        ("refresh_num", wintypes.UINT),
        ("refresh_den", wintypes.UINT),
        ("scan_line", wintypes.UINT),
        ("available", wintypes.BOOL),
        ("status", wintypes.UINT),
    ]


class PathInfo(ctypes.Structure):
    _fields_ = [("source", PathSource), ("target", PathTarget), ("flags", wintypes.UINT)]


class ModeInfo(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.UINT),
        ("id", wintypes.UINT),
        ("adapter", LUID),
        ("data", ctypes.c_byte * 48),
    ]


class InfoHeader(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.UINT),
        ("size", wintypes.UINT),
        ("adapter", LUID),
        ("id", wintypes.UINT),
    ]


class AdvancedColor(ctypes.Structure):
    _fields_ = [
        ("header", InfoHeader),
        ("value", wintypes.UINT),
        ("encoding", wintypes.UINT),
        ("bits", wintypes.UINT),
    ]


class SourceName(ctypes.Structure):
    _fields_ = [("header", InfoHeader), ("gdi_name", wintypes.WCHAR * 32)]


class MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
        ("device", wintypes.WCHAR * 32),
    ]


MONITOR_DEFAULTTOPRIMARY = 1
QDC_ONLY_ACTIVE_PATHS = 2
GET_SOURCE_NAME, GET_ADVANCED_COLOR_INFO = 1, 9
ADVANCED_COLOR_ENABLED = 2


def hdr_displays() -> list[str]:
    paths, modes = wintypes.UINT(), wintypes.UINT()
    user32().GetDisplayConfigBufferSizes(
        QDC_ONLY_ACTIVE_PATHS, ctypes.byref(paths), ctypes.byref(modes)
    )
    path = (PathInfo * paths.value)()
    mode = (ModeInfo * modes.value)()
    user32().QueryDisplayConfig(
        QDC_ONLY_ACTIVE_PATHS, ctypes.byref(paths), path, ctypes.byref(modes), mode, None
    )
    found: list[str] = []
    for p in path[: paths.value]:
        colour = AdvancedColor()
        colour.header = InfoHeader(
            GET_ADVANCED_COLOR_INFO, ctypes.sizeof(colour), p.target.adapter, p.target.id
        )
        name = SourceName()
        name.header = InfoHeader(
            GET_SOURCE_NAME, ctypes.sizeof(name), p.source.adapter, p.source.id
        )
        if (
            user32().DisplayConfigGetDeviceInfo(ctypes.byref(colour)) == 0
            and colour.value & ADVANCED_COLOR_ENABLED
            and user32().DisplayConfigGetDeviceInfo(ctypes.byref(name)) == 0
        ):
            found.append(name.gdi_name)
    return found


def monitor_rects() -> dict[str, Box]:
    rects: dict[str, Box] = {}

    @ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )
    def each(handle: int, _dc: int, _rect: object, _param: int) -> bool:
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        user32().GetMonitorInfoW(handle, ctypes.byref(info))
        r = info.monitor
        rects[info.device] = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        return True

    user32().EnumDisplayMonitors(None, None, each, 0)
    return rects


def move_to_display(game: Game, rect: Box) -> bool:
    end = time.monotonic() + 30
    while not game.windows() and time.monotonic() < end and game.alive():
        time.sleep(0.2)
    if not game.windows():
        return False
    hwnd = game.windows()[0]
    box = wintypes.RECT()
    user32().GetWindowRect(hwnd, ctypes.byref(box))
    w, h = box.right - box.left, box.bottom - box.top
    x, y = rect[0] + max((rect[2] - w) // 2, 0), rect[1] + max((rect[3] - h) // 2, 0)
    return bool(
        user32().SetWindowPos(hwnd, None, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)
    )


def hdr_state(
    game: Game,
    panel: Panel,
    evidence: Path,
    name: str | None,
    commands: list[str],
    want_log: str,
    want_says: str,
) -> bool:
    mark = len(game.lines()) if commands else 0
    if commands and not panel.send("open", *commands, "apply", "close"):
        say(f"FAIL: d3d12: the game did not take the panel commands {commands}")
        return False
    step = ", ".join(commands) if commands else "the move to the display"
    if not (m := wait_line(game, want_log, mark)):
        say(f"FAIL: d3d12: after {step} the log has no line {want_log!r}")
        return False
    say(f"PASS: d3d12: after {step}: {m.group(0)}")
    if name is None:
        return True
    time.sleep(1.0)
    if (opened := panel.open()) is None:
        say("FAIL: d3d12: the game did not open the settings panel")
        return False
    labels, says = opened
    if not check_rows(labels, says, "d3d12"):
        return False
    if not re.fullmatch(want_says, says["HDR"]):
        say(f"FAIL: d3d12: the HDR row says {says['HDR']!r}, expected {want_says!r}")
        return False
    say(f"PASS: d3d12: the HDR row says {says['HDR']!r}")
    time.sleep(1.0)
    png = evidence / name
    if (img := window_shot(game, png)) is None:
        say("FAIL: d3d12: no game window to take a picture of")
        return False
    seen, text = panel_seen(img)
    if not seen:
        say(f"FAIL: d3d12: {png.name} does not show the settings panel: {text}")
        return False
    say(f"PASS: d3d12: wrote {png}, it shows the settings panel: {text}")
    return panel.send("close")


def display_d3d12(game: Game, panel: Panel, evidence: Path, hdr_display: bool) -> bool:
    if not loaded_keys(game, "d3d12"):
        return False
    before = window_shot(game, evidence / "20-city-d3d12.png")
    if before is None or panel_seen(before)[0]:
        say(
            "FAIL: d3d12: the window before the panel opened is missing or already looks like the "
            "panel"
        )
        return False
    hdr10 = (
        r"d3d12: hdr = {mode}, swap chain HDR10 \(R10G10B10A2, ST\.2084, BT\.2020\), display HDR "
        r"{display}.*"
        r"white at {white} nits.*"
    )
    sdr = r"d3d12: hdr = off, swap chain SDR \(B8G8R8A8\).*: hdr is off in the settings"
    off_says = r"HDR is off: hdr is off in the settings\."
    if hdr_display:
        on_says = r"HDR is on: this display (peaks at \d+ nits|does not report its peak)\."
        steps = [
            ("21-f1-hdr-on.png", [], hdr10.format(mode="on", display="on", white=250), on_says),
            ("22-f1-hdr-off.png", ["hdr=off"], sdr, off_says),
            (
                "23-f1-hdr-auto.png",
                ["hdr=auto"],
                hdr10.format(mode="auto", display="on", white=250),
                on_says,
            ),
            (
                None,
                ["paper_white=300"],
                hdr10.format(mode="auto", display="on", white=300),
                on_says,
            ),
            (None, ["peak=200"], hdr10.format(mode="auto", display="on", white=200), on_says),
            (
                "24-f1-hdr.png",
                ["hdr=on", "paper_white=300", "peak=800"],
                hdr10.format(mode="on", display="on", white=300),
                on_says,
            ),
        ]
    else:
        say(
            "  no display runs in HDR: hdr = on is forced on this SDR display, and Paper white and "
            "Peak brightness "
            "cannot change the picture here"
        )
        on_says = r"HDR is on: forced on, but Windows runs this display in SDR\."
        steps = [
            ("21-f1-hdr-on.png", [], hdr10.format(mode="on", display="off", white=80), on_says),
            ("22-f1-hdr-off.png", ["hdr=off"], sdr, off_says),
            (
                "24-f1-hdr.png",
                ["hdr=on", "paper_white=300", "peak=800"],
                hdr10.format(mode="on", display="off", white=80),
                on_says,
            ),
        ]
    for name, commands, want_log, want_says in steps:
        if not hdr_state(game, panel, evidence, name, commands, want_log, want_says):
            return False
    if not panel.send("open", "save", "close"):
        say("FAIL: the game did not save the settings")
        return False
    time.sleep(0.5)
    return saved(game.stage, ["hdr = 'on'", "hdr_paper_white = 300", "hdr_peak = 800"])


class CursorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("cursor", wintypes.HANDLE),
        ("at", wintypes.POINT),
    ]


CURSOR_SHOWING = 1
WM_GETICON, SMTO_ABORTIFHUNG = 0x7F, 2


def icons_set(hwnd: int) -> bool:
    missing = []
    for kind, name in enumerate(("small", "big")):
        icon = ctypes.c_size_t()
        user32().SendMessageTimeoutW(
            hwnd, WM_GETICON, kind, 0, SMTO_ABORTIFHUNG, 5000, ctypes.byref(icon)
        )
        if not icon.value:
            missing.append(name)
    if missing:
        say(f"FAIL: the game window has no {' and no '.join(missing)} icon")
        return False
    say("PASS: the game window has a small and a big icon")
    return True


def cursor_and_quit(game: Game, panel: Panel) -> bool:
    if not (hwnds := game.windows()):
        say("FAIL: no game window for the checks of the mouse cursor and the icon")
        return False
    hwnd = hwnds[0]
    before, rect = wintypes.POINT(), wintypes.RECT()
    user32().GetCursorPos(ctypes.byref(before))
    user32().GetClientRect(hwnd, ctypes.byref(rect))
    middle = wintypes.POINT(rect.right // 2, rect.bottom // 2)
    user32().ClientToScreen(hwnd, ctypes.byref(middle))
    nudge = itertools.cycle((0, 1))

    def shown() -> bool:
        user32().SetCursorPos(middle.x + next(nudge), middle.y)
        time.sleep(0.1)
        info = CursorInfo()
        info.size = ctypes.sizeof(info)
        user32().GetCursorInfo(ctypes.byref(info))
        return bool(info.flags & CURSOR_SHOWING and info.cursor)

    keep_on_top(hwnd, True)
    try:
        followed = scene_walk.cursor_follows_panel(shown, panel.send)
    finally:
        keep_on_top(hwnd, False)
        user32().SetCursorPos(before.x, before.y)
    icon = scene_walk.icon_logged(game.text())
    icon = icons_set(hwnd) and icon
    return scene_walk.quits(game.proc, panel.send, game.text) and followed and icon


def display(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve() / "display"
    shutil.rmtree(evidence, ignore_errors=True)
    evidence.mkdir(parents=True)
    env = {"URBZ_PANEL": "panel.txt", "XBE_CAPTURE_PRESENT": "1", **switches(args)}
    say("--- vulkan: the city ---")
    stage = Path(args.stage).resolve()
    game = Game(
        args.bin,
        stage / "vulkan",
        "vulkan",
        env,
        settings=START_KEYS,
        width=WINDOW_W,
        height=WINDOW_H,
        evidence=evidence.parent,
    )
    try:
        path = walk_to_city(game)
        ok = (
            path is not None
            and city_frame_passed(game, path, evidence / "city-vulkan.png", "vulkan")
            and display_vulkan(game, evidence)
        )
        ok = ok and game.alive() and not game.trapped()
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / "display-vulkan.log")
    if not ok:
        say("FAIL: display in vulkan")
        return 1
    hdr = hdr_displays()
    rects = monitor_rects()
    target = next((name for name in hdr if name in rects), None)
    say(
        "--- d3d12: the city, on "
        f"{target + ', which Windows runs in HDR' if target else 'the main display'} ---"
    )
    game = Game(
        args.bin,
        stage / "d3d12",
        "d3d12",
        env,
        settings=START_KEYS,
        width=WINDOW_W,
        height=WINDOW_H,
        evidence=evidence.parent,
    )
    panel = Panel(game)
    try:
        ok = True
        if target and not move_to_display(game, rects[target]):
            say(f"FAIL: d3d12: the game window could not be moved to {target}")
            ok = False
        path = walk_to_city(game) if ok else None
        ok = (
            path is not None
            and city_frame_passed(game, path, evidence / "city-d3d12.png", "d3d12")
            and display_d3d12(game, panel, evidence, target is not None)
        )
        ok = ok and game.alive() and not game.trapped()
        ok = ok and cursor_and_quit(game, panel)
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / "display-d3d12.log")
    if not ok:
        say("FAIL: display in d3d12")
        return 1
    say("PASS: display")
    return 0


# A line that only this renderer logs when it starts.
RENDERER_LINES = {"vulkan": "Vulkan device:", "d3d12": "D3D12 adapter:", "d3d11": "D3D11 adapter:"}


def draws_with(game: Game, renderer: str) -> bool:
    """True when the log shows that this renderer started and that no other one took its place."""
    text = game.text()
    return RENDERER_LINES[renderer] in text and not re.search(r"\] (error: )?Renderer: ", text)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in ("city", "scene", "speed", "perf"):
        p = sub.add_parser(mode)
        p.add_argument("--bin", required=True)
        p.add_argument("--stage", required=True)
        p.add_argument("--evidence", required=True)
        p.add_argument("--renderer", required=True, choices=sorted(RENDERER_LINES))
        p.add_argument("--env", action="append")
        if mode == "perf":
            p.add_argument("--label", default="run")
            p.add_argument("--settle", type=int, default=5)
            p.add_argument("--seconds", type=int, default=30)
            p.add_argument("--uncapped", action="store_true")
            p.add_argument("--draws", type=int, default=0)
    for mode in ("display", "launcher"):
        d = sub.add_parser(mode)
        d.add_argument("--bin", required=True)
        d.add_argument("--stage", required=True)
        d.add_argument("--evidence", required=True)
        d.add_argument("--env", action="append")
    a = sub.add_parser("ab")
    a.add_argument("--bin", required=True)
    a.add_argument("--stage", required=True)
    a.add_argument("--evidence", required=True)
    a.add_argument("--renderer", required=True, choices=sorted(RENDERER_LINES))
    a.add_argument("--switch", action="append", choices=("no_state_dirty", "no_draw_reuse"))
    a.add_argument("--label", default="run")
    a.add_argument("--seconds", type=int, default=15)
    a.add_argument("--windows", type=int, default=2)
    a.add_argument("--still", action="store_true")
    a.add_argument("--uncapped", action="store_true")
    a.add_argument("--then-uncapped", metavar="LABEL")
    a.add_argument("--draws", type=int, default=0)
    f = sub.add_parser("frame")
    f.add_argument("file")
    args = ap.parse_args()
    if args.mode == "frame":
        ok, text = picture_verdict(load(Path(args.file)))
        say(f"{'picture' if ok else 'NOT a picture'} ({text})")
        return 0 if ok else 1
    if sys.platform != "win32":
        sys.exit(f"windows_drive.py: the {args.mode} mode runs on Windows only")
    Path(args.evidence).mkdir(parents=True, exist_ok=True)
    modes = {
        "city": city,
        "scene": scene,
        "speed": speed,
        "perf": perf,
        "ab": ab,
        "display": display,
        "launcher": launcher,
    }
    return modes[args.mode](args)


if __name__ == "__main__":
    sys.exit(main())
