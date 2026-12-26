#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow"]
# ///
"""Check that the drive scripts take the last written frame capture as the newest.

The game names a capture folder by the clock (HHMMSS), so the frames from after midnight have the
lower names. Runs on every OS and starts no game.
"""

import argparse
import contextlib
import io
import os
import sys
import tempfile
from pathlib import Path

import macos_drive
import windows_drive

OVER_MIDNIGHT = [f"2359{second}" for second in range(45, 60)] + ["000000", "000001", "000002"]


def write_captures(cap: Path) -> None:
    for number, name in enumerate(OVER_MIDNIGHT):
        folder = cap / name
        folder.mkdir(parents=True)
        (folder / "frame.txt").write_text("0001 draw\n", encoding="utf-8")
        (folder / "final.bmp").write_bytes(b"")
        os.utime(folder, (number, number))


def captured(drive: type[macos_drive.Game | windows_drive.Game]) -> list[str]:
    with tempfile.TemporaryDirectory() as stage:
        cap = Path(stage) / "cap"
        write_captures(cap)
        game = object.__new__(drive)
        vars(game).update(stage=cap.parent, cap=cap)
        return [folder.name for folder in game.captures()]


def check_settings() -> bool:
    want = ["hdr = 'on'", "ultrawide = true"]
    cases = [
        ("hdr = 'on'\nultrawide = true", True),
        ('hdr = "on"\nultrawide = true', True),
        ("hdr = 'off'\nultrawide = true", False),
        ("hdr = 'on'\nultrawide = \"true\"", False),
        ("hdr = 'on'\nultrawide = 1", False),
        ("hdr = 'on'", False),
    ]
    passed = True
    with tempfile.TemporaryDirectory() as stage:
        path = Path(stage) / "settings.toml"
        for driver in (windows_drive, macos_drive):
            for text, expected in cases:
                path.write_text(text, encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()):
                    ok = driver.saved(path.parent, want) == expected
                passed &= ok
                print(f"{'PASS' if ok else 'FAIL'}: {driver.__name__}: {text!r}")
    return passed


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    finished = OVER_MIDNIGHT[:-1]
    wanted = {windows_drive.Game: finished[-12:], macos_drive.Game: OVER_MIDNIGHT}
    failed = not check_settings()
    for drive, names in wanted.items():
        found = captured(drive)
        ok = found == names
        failed |= not ok
        print(f"{'PASS' if ok else 'FAIL'}: {drive.__module__}: captures over midnight: {found}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
