#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["pillow"]
# ///
"""Drive the built game from the host: launch, send keys, grab frames, match menu states.

Timing-blind key sequences desync whenever a load takes longer than the sleep, so every step here
waits for the screen to settle and matches it against a reference frame before deciding what to
press. Reference frames live in out/shots/ref/ and are captured from a real run.
"""

import ctypes
import functools
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageGrab

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "out/build/release"
SHOTS = ROOT / "out/shots"
REF = SHOTS / "ref"

VK = {
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "SPACE": 0x20,
    "TAB": 0x09,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "F1": 0x70,
    "F2": 0x71,
    **{c: ord(c) for c in "WASDQERFZXCV"},
}

WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x100, 0x101, 0x102


@functools.cache
def user32() -> ctypes.WinDLL:
    return ctypes.WinDLL("user32", use_last_error=True)


def launch() -> subprocess.Popen[bytes]:
    """Start the game detached so it outlives this call."""
    return subprocess.Popen(
        [str(RUN / "Urbz.exe")],
        cwd=str(RUN),
        env=dict(os.environ, XBE_SKIP_LAUNCHER="1"),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=0x8 | 0x200,
    )


def running() -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Urbz.exe"], capture_output=True, text=True, check=False
    ).stdout
    return "Urbz.exe" in out


def kill() -> None:
    subprocess.run(["taskkill", "/F", "/IM", "Urbz.exe"], capture_output=True, check=False)
    time.sleep(2)


def _game_pids() -> set[int]:
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Urbz.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    pids: set[int] = set()
    for ln in out.splitlines():
        parts = [p.strip('"') for p in ln.split('","')]
        if len(parts) > 1 and parts[1].isdigit():
            pids.add(int(parts[1]))
    return pids


def window() -> int:
    """Top-level window of the running game, or 0.

    Matched by owning process (Urbz.exe PID), never by title: a terminal
    tab titled "...Urbz..." otherwise wins the title match and every
    focus/key/capture silently targets the wrong window.
    """
    pids = _game_pids()
    if not pids:
        return 0
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd: int, _: int) -> bool:
        pid = wintypes.DWORD()
        user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32().IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32().EnumWindows(each, 0)
    return found[0] if found else 0


def focus(hwnd: int | None = None, verify: bool = True) -> int:
    """Really take the foreground.

    The game drops every key unless its window has focus (input_kbm gates on WM_SETFOCUS /
    WM_ACTIVATE), and a bare SetForegroundWindow from a background process is ignored by the
    Windows foreground lock - which is exactly how a whole drive run silently pressed nothing.
    Attaching to the window's input queue first lifts that restriction.
    """
    hwnd = hwnd or window()
    if not hwnd:
        return 0
    sw_restore = 9
    me = ctypes.windll.kernel32.GetCurrentThreadId()
    u32 = user32()
    other = u32.GetWindowThreadProcessId(hwnd, None)
    u32.ShowWindow(hwnd, sw_restore)
    u32.AttachThreadInput(me, other, True)
    u32.BringWindowToTop(hwnd)
    u32.SetForegroundWindow(hwnd)
    u32.SetActiveWindow(hwnd)
    u32.SetFocus(hwnd)
    u32.AttachThreadInput(me, other, False)
    if verify and u32.GetForegroundWindow() != hwnd:
        time.sleep(0.3)
        u32.SetForegroundWindow(hwnd)
    return hwnd


def tap(vk: int, after: float = 0.4, hold: float = 0.06, hwnd: int | None = None) -> bool:
    """Post a keystroke to the game window (it reads host keyboard messages)."""
    hwnd = hwnd or window()
    if not hwnd:
        return False
    user32().PostMessageW(hwnd, WM_KEYDOWN, vk, 0x00000001)
    time.sleep(hold)
    user32().PostMessageW(hwnd, WM_KEYUP, vk, 0xC0000001)
    time.sleep(after)
    return True


def grab() -> Image.Image:
    return ImageGrab.grab()


def shot(name: str) -> str:
    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / f"{name}.png"
    grab().resize((1280, 720)).save(path)
    return str(path)


def _sig(img: Image.Image, n: int = 24) -> list[int]:
    """Small grayscale signature used for frame comparison."""
    return list(img.convert("L").resize((n, n), Image.Resampling.BILINEAR).tobytes())


def _dist(a: list[int], b: list[int]) -> float:
    return sum(abs(x - y) for x, y in zip(a, b, strict=False)) / len(a)


def settled(
    timeout: float = 90, quiet: float = 1.6, poll: float = 0.5, tol: float = 4.0
) -> Image.Image:
    """Wait until consecutive frames stop changing; returns the settled frame."""
    last: list[int] | None = None
    stable_since: float | None = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        img = grab()
        sig = _sig(img)
        if last is not None and _dist(sig, last) < tol:
            if stable_since is None:
                stable_since = time.time()
            elif time.time() - stable_since >= quiet:
                return img
        else:
            stable_since = None
        last = sig
        time.sleep(poll)
    return grab()


def save_ref(name: str, img: Image.Image | None = None) -> None:
    REF.mkdir(parents=True, exist_ok=True)
    (img or grab()).resize((1280, 720)).save(REF / f"{name}.png")


def match(img: Image.Image | None = None, tol: float = 14.0) -> tuple[str | None, float]:
    """Nearest reference frame for the current screen, or None."""
    img = img or grab()
    sig = _sig(img)
    best: str | None = None
    best_d = 1e9
    for p in sorted(REF.glob("*.png")):
        d = _dist(sig, _sig(Image.open(p)))
        if d < best_d:
            best, best_d = p.stem, d
    return (best, round(best_d, 1)) if best_d <= tol else (None, round(best_d, 1))


def log_path() -> Path:
    return sorted((RUN / "logs").glob("urbz_*.log"), key=lambda f: f.stat().st_mtime)[-1]  # noqa: FURB192


def log_lines(*needles: str, limit: int = 40, strip: bool = True) -> list[str]:
    txt = log_path().read_text(errors="ignore")
    out = [line for line in txt.splitlines() if any(n in line for n in needles)]
    if strip:
        out = [line.split("] ")[-1] for line in out]
    return out[:limit]
