#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["pillow"]
# ///
"""Capture trailer footage from the built game, unattended.

Owns the live session end to end: backs up settings.toml, writes a capture
profile (1920x1080, borderless on a 1920x1080 display and windowed on a larger
one, 60 fps cap, modern HUD), launches Urbz.exe, moves its window (found by
PID, never title) to the bottom-right corner of the primary display's work area
and pins it topmost, then records with ffmpeg gdigrab on the
client-area desktop region. (OBS win-capture/WGC/game-capture/monitor all
returned pure black for this game on this machine while GDI grabs were
bright, so gdigrab under the topmost pin is the working path.) Every take
is gated: two stills must agree with a cropped client-area grab while the
game is foreground, must not be frozen, and the clip must probe as
1920x1080/60 H.264 - a failing take is deleted, never shipped. Then drives
boot -> skip movies -> title -> 1 Player -> Load Game -> the owner's save
-> gameplay, and records each shot as its own clip under out/trailer/raw/,
plus manifest.json (file/what/best_in/best_out/note). Restores
settings.toml and kills the game on exit.

Run:  uv run tools/capture_trailer.py [--only slug,slug] [--raw DIR] [--keep-open]
Requires: out/build/release/Urbz.exe, tools/bin/ffmpeg.exe, PIL, and a save
to load (hdd/E/UDATA/45410060/*/SaveGame beside the exe).
"""

import argparse
import ctypes
import functools
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "out/build/release"
RAW = ROOT / "out/trailer/raw"
DBG = ROOT / "out/trailer/debug"
FF = ROOT / "tools/bin/ffmpeg.exe"
FFP = ROOT / "tools/bin/ffprobe.exe"
SETTINGS = RUN / "settings.toml"
BACKUP = ROOT / "out/trailer/settings.toml.bak"
NO_SETTINGS = ROOT / "out/trailer/settings.toml.none"

sys.path.insert(0, str(ROOT / "tools"))
import drive  # noqa: E402
from PIL import Image, ImageStat  # noqa: E402

VK = drive.VK
RECT = {"x": 0, "y": 0, "w": 1920, "h": 1080}


class ManifestEntry(TypedDict):
    file: str
    what: str
    best_in: float
    best_out: float
    note: str


MANIFEST: list[ManifestEntry] = []  # filled by keep()
REQUIRE_HUD = False  # set once the save is loaded: gameplay takes must show the HUD


def say(msg: str) -> None:
    print(f"[capture] {msg}", flush=True)


# ---------------------------------------------------------------- settings
class MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    )


@functools.cache
def primary_monitor() -> MonitorInfo:
    user32 = drive.user32()
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
    monitor_defaulttoprimary = 1
    user32.GetMonitorInfoW(
        user32.MonitorFromPoint(wintypes.POINT(0, 0), monitor_defaulttoprimary), ctypes.byref(info)
    )
    return info


def display_is_capture_size() -> bool:
    mon = primary_monitor().rcMonitor
    return (mon.right - mon.left, mon.bottom - mon.top) == (1920, 1080)


def capture_origin() -> tuple[int, int]:
    info = primary_monitor()
    area = info.rcMonitor if display_is_capture_size() else info.rcWork
    return max(area.left, area.right - 1920), max(area.top, area.bottom - 1080)


def write_profile() -> None:
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    DBG.mkdir(parents=True, exist_ok=True)
    if SETTINGS.exists() and not BACKUP.exists():
        # Never snapshot a file that is already the capture profile: a previous run that
        # died between write_profile() and restore_settings() would otherwise make the
        # capture profile the "original" and the owner's real settings unrecoverable.
        cur = SETTINGS.read_text()
        if "width = 1920" in cur and "fps_cap = 60" in cur and "modern_hud = true" in cur:
            say(
                "WARNING: settings.toml already looks like the capture profile; not "
                "overwriting the backup. Restore the owner's settings by hand if needed."
            )
        else:
            shutil.copy2(SETTINGS, BACKUP)
    if not SETTINGS.exists():
        NO_SETTINGS.touch()
    lines = SETTINGS.read_text().splitlines() if SETTINGS.exists() else []
    want = {
        "display_mode": '"borderless"' if display_is_capture_size() else '"windowed"',
        "width": "1920",
        "height": "1080",
        "vsync": "false",
        "fps_cap": "60",
        "modern_hud": "true",
    }
    seen: set[str] = set()
    out: list[str] = []
    for ln in lines:
        key = ln.split("=")[0].strip() if "=" in ln else ""
        if key in want:
            out.append(f"{key} = {want[key]}")
            seen.add(key)
        else:
            out.append(ln)
    for k, v in want.items():
        if k not in seen:
            out.append(f"{k} = {v}")
    SETTINGS.write_text("\n".join(out) + "\n")
    say(f"capture profile written (backup {BACKUP})")


def restore_settings() -> None:
    if BACKUP.exists():
        shutil.copy2(BACKUP, SETTINGS)
        BACKUP.unlink()
        say("settings.toml restored")
    elif NO_SETTINGS.exists():
        SETTINGS.unlink(missing_ok=True)
        NO_SETTINGS.unlink()
        say("settings.toml removed: the game had none before the capture")
    else:
        say(
            "WARNING: no settings backup to restore - settings.toml still holds the "
            "capture profile (1920x1080, 60 fps cap)"
        )


# ------------------------------------------------------------------ window
def client_rect(hwnd: int) -> tuple[int, int, int, int]:
    pt = wintypes.POINT(0, 0)
    rc = wintypes.RECT()
    drive.user32().GetClientRect(hwnd, ctypes.byref(rc))
    drive.user32().ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, rc.right - rc.left, rc.bottom - rc.top


def place_window() -> int:
    user32 = drive.user32()
    hwnd = 0
    for _ in range(60):
        hwnd = drive.window()
        if hwnd:
            break
        time.sleep(1)
    if not hwnd:
        raise RuntimeError("game window never appeared")
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    cx, cy = capture_origin()
    for _ in range(10):
        wr = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(wr))
        x, y, cw, ch = client_rect(hwnd)
        ow = (wr.right - wr.left) - cw + 1920
        oh = (wr.bottom - wr.top) - ch + 1080
        # outer position so the client area lands exactly at (cx, cy)
        user32.SetWindowPos(
            hwnd, 0, cx - (x - wr.left), cy - (y - wr.top), ow, oh, 0x0004
        )  # SWP_NOZORDER
        time.sleep(0.4)
        x, y, cw, ch = client_rect(hwnd)
        if (x, y, cw, ch) == (cx, cy, 1920, 1080):
            break
    RECT.update(x=x, y=y, w=cw, h=ch)
    drive.focus(hwnd)
    say(f"client rect {RECT}")
    if (RECT["w"], RECT["h"]) != (1920, 1080):
        raise RuntimeError(f"client area is {RECT['w']}x{RECT['h']}, not 1920x1080")
    return hwnd


def pin_topmost() -> int:
    """Keep the game above every other window (incl. this session's terminal)."""
    hwnd = drive.window()
    if not hwnd:
        return 0
    user32 = drive.user32()
    x, y, w, h = client_rect(hwnd)
    if (w, h) != (1920, 1080):
        place_window()
        x, y, w, h = client_rect(hwnd)
    RECT.update(x=x, y=y, w=w, h=h)
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # TOPMOST, no size/move... keep pos
    # SetWindowPos above with NOSIZE|NOMOVE keeps geometry; ensure client at its place.
    drive.focus(hwnd)
    return hwnd


# ----------------------------------------------------------------- capture


def record(slug: str, seconds: float, action: Callable[[], object] | None = None) -> Path | None:
    """One gdigrab take of the client rect (game pinned topmost + foreground).

    OBS win-capture/WGC/game-capture/monitor all returned pure black for
    this game on this machine (Notepad WGC worked; client grabs were
    bright), so the recorder is ffmpeg gdigrab on the desktop region -
    safe now that the game window is PID-matched and pinned topmost.
    """
    pin_topmost()
    out = RAW / f"{slug}.mp4"
    log = (DBG / f"ffmpeg_{slug}.log").open("wb")
    p = subprocess.Popen(
        [
            str(FF),
            "-y",
            "-f",
            "gdigrab",
            "-framerate",
            "60",
            "-draw_mouse",
            "0",
            "-offset_x",
            str(RECT["x"]),
            "-offset_y",
            str(RECT["y"]),
            "-video_size",
            f"{RECT['w']}x{RECT['h']}",
            "-i",
            "desktop",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "60",
            str(out),
        ],
        stdin=subprocess.PIPE,
        stdout=log,
        stderr=log,
    )
    time.sleep(0.6)
    t0 = time.time()
    if action:
        action()
    left = seconds - (time.time() - t0)
    if left > 0:
        time.sleep(left)
    try:
        p.communicate(b"q", timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    log.close()
    say(f"recorded {slug} -> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out if gate_take(slug, out) else None


def key_hold(
    vk: int, seconds: float, pulses: tuple[int, float, float] | None = None
) -> Callable[[], None]:
    hwnd = drive.window()
    user32 = drive.user32()

    def go() -> None:
        if pulses:
            n, on, off = pulses
            for _ in range(n):
                user32.PostMessageW(hwnd, 0x100, vk, 1)
                time.sleep(on)
                user32.PostMessageW(hwnd, 0x101, vk, 0xC0000001)
                time.sleep(off)
        else:
            user32.PostMessageW(hwnd, 0x100, vk, 1)
            time.sleep(seconds)
            user32.PostMessageW(hwnd, 0x101, vk, 0xC0000001)

    return go


def probe(path: Path, at: float = 1.0) -> Path:
    out = DBG / f"probe_{path.stem}_{at}.png"
    subprocess.run(
        [str(FF), "-y", "-ss", str(at), "-i", str(path), "-frames:v", "1", str(out)],
        capture_output=True,
        check=False,
    )
    return out


def frame_stats(img_path: Path) -> tuple[float, float, int]:
    im = Image.open(img_path).convert("L")
    stat = ImageStat.Stat(im)
    px = im.resize((64, 36))
    colours = len(set(px.tobytes()))
    return stat.mean[0], stat.stddev[0], colours


def client_grab() -> Image.Image:
    """Screenshot cropped to the game client area (what gdigrab should see)."""
    full = drive.grab()
    return full.crop((RECT["x"], RECT["y"], RECT["x"] + RECT["w"], RECT["y"] + RECT["h"]))


def gate_take(slug: str, path: Path) -> bool:
    """A take ships only if it is verifiably the game. Failure deletes it."""
    s1, s2 = probe(path, 1.0), probe(path, 2.5)
    ok = s1.exists() and s2.exists()
    if ok:
        pin_topmost()
        mean, std, colours = frame_stats(s1)
        grab_d = drive._dist(drive._sig(Image.open(s1)), drive._sig(client_grab()))
        frozen = drive._dist(drive._sig(Image.open(s1)), drive._sig(Image.open(s2)))
        pr = subprocess.run(
            [
                str(FFP),
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,r_frame_rate,codec_name",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        say(
            f"gate {slug}: mean={mean:.1f} std={std:.1f} colours={colours} "
            f"grab_diff={grab_d:.1f} motion={frozen:.2f} probe={pr}"
        )
        ok = (
            mean >= 12
            and std >= 4
            and colours >= 24
            and grab_d <= 55
            and (frozen >= 0.15 or grab_d <= 10)
            and "1920,1080" in pr
            and "h264" in pr
        )
        if ok and REQUIRE_HUD:
            hud_ok, n = hud_present(Image.open(s1))
            if not hud_ok:
                hud_ok, n = hud_present(Image.open(s2))
            say(f"gate {slug}: HUD bars={n} px -> {'gameplay' if hud_ok else 'MENU FRAME'}")
            ok = hud_ok
    if not ok:
        Path(path).unlink(missing_ok=True)
        say(f"GATE FAILED for {slug}: deleted, not shipped")
        return False
    return True


def hud_present(img: Image.Image, min_px: int = 300) -> tuple[bool, int]:
    """True when the modern HUD's motive bars are on screen.

    The bars are the one thing no menu or dialog draws: measured 883-2621 bright-green
    pixels in the bottom-left band on gameplay frames and exactly 0 on the title screen
    and on the blue save/operation dialogs. That makes it the honest "am I in the game"
    test - screen motion is not, because a static establishing shot has none.
    """
    im = img.convert("RGB")
    w, h = im.size
    band = im.crop((int(w * 0.02), int(h * 0.88), int(w * 0.40), int(h * 0.98)))
    raw = band.tobytes()
    n = sum(
        1
        for r, g, b in zip(raw[0::3], raw[1::3], raw[2::3], strict=True)
        if g > 110 and g > r * 1.25 and g > b * 1.6
    )
    return n >= min_px, n


def wait_for_gameplay(timeout: float = 150) -> bool:
    """Block until the HUD says we are actually in the world."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        ok, n = hud_present(client_grab())
        if ok:
            say(f"in gameplay (HUD bars: {n} px)")
            return True
        time.sleep(2)
    return False


def validity_gate() -> None:
    say("validity gate: probe take")
    for attempt in range(3):
        p = record("__probe", 4)
        if p is not None:
            p.unlink(missing_ok=True)
            say("validity gate PASSED")
            return
        if attempt == 2:
            raise RuntimeError("VALIDITY GATE FAILED after 3 probes")
        say("probe failed (likely static boot splash); waiting 6 s and retrying")
        time.sleep(6)


# ------------------------------------------------------------------ driving
def snap(name: str) -> str:
    img = client_grab().resize((1280, 720))
    p = DBG / f"{name}.png"
    img.save(p)
    m = drive.match(img)
    say(f"  [{name}] match={m}")
    return str(p)


def press(key: str | int, after: float = 0.8) -> None:
    pin_topmost()
    drive.tap(VK[key] if isinstance(key, str) else key, after=after)
    drive.settled(timeout=25)


def keep(slug: str, what: str, best_in: float, best_out: float, note: str) -> None:
    if not (RAW / f"{slug}.mp4").exists():
        say(f"skip {slug}: no gated clip on disk")
        return
    MANIFEST.append(
        {
            "file": f"{slug}.mp4",
            "what": what,
            "best_in": best_in,
            "best_out": best_out,
            "note": note,
        }
    )
    say(f"keep {slug} [{best_in}-{best_out}] {note}")


def main() -> None:
    global RAW, REQUIRE_HUD  # noqa: PLW0603
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--only", metavar="LIST", help="record these shots only: slug,slug")
    ap.add_argument("--raw", metavar="PATH", type=Path, help="folder that gets the clips")
    ap.add_argument("--keep-open", action="store_true", help="leave the game running at the end")
    args = ap.parse_args()
    if sys.platform != "win32":
        sys.exit("capture_trailer.py records the Windows build and runs on Windows only")
    only: set[str] | None = None
    if args.only is not None:
        only = set(args.only.split(","))
    if args.raw is not None:
        # a verification run must not clobber footage a trailer is already cut from
        RAW = args.raw
        RAW.mkdir(parents=True, exist_ok=True)

    def want(slug: str) -> bool:
        return only is None or slug in only

    crashes_before: set[str] = set()
    cd = Path.home() / "AppData/Local/CrashDumps"
    if cd.exists():
        crashes_before = {p.name for p in cd.glob("Urbz*")}

    def boot() -> int:
        if drive.running():
            drive.kill()
        drive.launch()
        hwnd = place_window()
        drive.focus(hwnd)
        time.sleep(6)  # boot splash -> movies begin
        return hwnd

    def to_menu() -> None:
        """Skip movies, land on the main menu (1/2 Player, Credits)."""
        for _ in range(4):
            if drive.match(client_grab().resize((1280, 720)))[0] == "title":
                break
            press("ENTER", after=1.0)
        drive.settled(timeout=30)

    write_profile()
    try:
        # ================= session 1: movie, title, creation ============
        boot()
        validity_gate()
        if want("intro_movie"):
            record("intro_movie", 8)
            keep(
                "intro_movie",
                "intro movie playing (gamma-bypass movie path)",
                0.8,
                7.2,
                "movie frames, check stills",
            )
        to_menu()
        snap("title")
        if want("title"):
            record("title", 6)
            keep("title", "title / attract screen", 0.8, 5.2, "logo screen, steady")
        press("ENTER", after=1.2)  # main menu -> (already there) / start
        snap("menu")
        press("SPACE", after=1.2)  # A on "1 Player" (highlighted)
        snap("playermenu")
        drive.kill()
        time.sleep(2)

        # ================= session 2: load the save -> city =============
        boot()
        to_menu()
        press("ENTER", after=1.2)
        press("SPACE", after=1.2)  # 1 Player
        snap("playermenu2")
        pin_topmost()
        drive.tap(VK["DOWN"], after=0.5)  # New Game -> Load Game
        # The save/operation dialogs all look alike to a 24x24 signature, so advance on
        # the one thing that cannot be confused: SPACE until the HUD says we are in the
        # world. Each press is one "A" on a default-highlighted button (Load Game ->
        # the Urb -> Start), and a wrong extra press lands on a dialog that SPACE
        # dismisses, so the loop converges instead of wandering off like a blind
        # fixed-length sequence did.
        for attempt in range(8):
            press("SPACE", after=1.6)
            snap(f"load_step{attempt}")
            if hud_present(client_grab())[0]:
                break
            say(f"  load step {attempt}: not in the world yet, waiting")
            drive.settled(timeout=45, quiet=2.0)
            if hud_present(client_grab())[0]:
                break
        if not wait_for_gameplay(150):
            raise RuntimeError("never reached gameplay: the save did not load")
        REQUIRE_HUD = True
        snap("city_free")

        if want("station_establish"):
            record("station_establish", 7)
            keep(
                "station_establish",
                "wide still view of the platform",
                1.0,
                6.0,
                "static establish; verify framing in stills",
            )
        if want("station_orbit"):
            record("station_orbit", 9, action=key_hold(VK["E"], 0, pulses=(7, 0.7, 0.35)))
            keep(
                "station_orbit",
                "slow camera rotation over the platform",
                1.0,
                8.0,
                "E pulses; smooth slow orbit",
            )
        if want("camera_zoom"):

            def zoom() -> None:
                key_hold(VK["F"], 3.2)()
                time.sleep(0.4)
                key_hold(VK["R"], 3.2)()

            record("camera_zoom", 9, action=zoom)
            keep(
                "camera_zoom",
                "slow zoom out to the overhead reveal, then in",
                0.8,
                8.2,
                "F out, R in",
            )
        if want("walk"):
            record("walk", 8, action=key_hold(VK["W"], 5.5))
            keep("walk", "the sim walking (WASD)", 1.0, 6.5, "W held")
        if want("hud_motives"):
            record("hud_motives", 7)
            keep(
                "hud_motives",
                "modern HUD: motive bars, reputation/clock, bottom-right task",
                1.0,
                6.0,
                "verify HUD regions in stills",
            )
        if want("pie_menu"):
            # walk a touch toward something/NPC then A to open interactions
            key_hold(VK["W"], 1.2)()
            record(
                "pie_menu",
                8,
                action=lambda: (time.sleep(1.0), press("SPACE", after=0.2), time.sleep(4)),
            )
            keep(
                "pie_menu",
                "interaction pie menu opening",
                1.5,
                7.0,
                "A near object/NPC; verify pie in stills, skip if absent",
            )
            press("ESC", after=0.6)
        if want("dialogue"):
            record(
                "dialogue",
                8,
                action=lambda: (time.sleep(1.0), press("SPACE", after=0.2), time.sleep(4)),
            )
            keep(
                "dialogue",
                "NPC dialogue card",
                1.5,
                7.0,
                "attempt only; verify card in stills, skip if absent",
            )
            press("ESC", after=0.6)
        if want("fps_graph"):
            drive.focus()
            drive.tap(VK["F2"], after=0.8)
            record("fps_graph", 7, action=key_hold(VK["E"], 0, pulses=(4, 0.6, 0.4)))
            keep(
                "fps_graph",
                "F2 frame-time graph over gameplay",
                1.0,
                6.0,
                "graph overlay visible; verify in stills",
            )
            drive.focus()
            drive.tap(VK["F2"], after=0.5)

        snap("final")
    finally:
        (RAW / "manifest.json").write_text(json.dumps(MANIFEST, indent=2))
        say(f"manifest: {len(MANIFEST)} entries")
        if not args.keep_open:
            drive.kill()
        restore_settings()
        cd = Path.home() / "AppData/Local/CrashDumps"
        new = {p.name for p in cd.glob("Urbz*")} - crashes_before if cd.exists() else set()
        say(f"new CrashDumps entries: {new or 'none'}; game running: {drive.running()}")


if __name__ == "__main__":
    main()
