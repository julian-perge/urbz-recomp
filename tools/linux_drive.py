#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow"]
# ///
"""Drive the native Linux build of The Urbz for tools/check_linux.sh.

  linux_drive.py scene|speed --bin BIN --stage DIR --evidence DIR

Start a new game with the bridge on and walk it to the Create-an-Urb room.
The walk, draw count and picture test are the same as on macOS, and so are the checks of the F1
panel, the mouse cursor, the icon and the exit.
"""

import argparse
import signal
import sys
from pathlib import Path
from types import FrameType

from macos_drive import scene, speed


def leave(number: int, _frame: FrameType | None) -> None:
    # Let the driver's finally block stop the game even when uv forwards the signal twice.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    sys.exit(128 + number)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("mode", choices=("scene", "speed"))
    parser.add_argument("--bin", required=True)
    parser.add_argument("--stage", required=True, help="a folder inside out/check, which is wiped")
    parser.add_argument("--evidence", required=True)
    args = parser.parse_args()
    if sys.platform != "linux":
        sys.exit("linux_drive.py runs on Linux only")
    signal.signal(signal.SIGTERM, leave)
    signal.signal(signal.SIGHUP, leave)
    evidence = Path(args.evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    if args.mode == "speed":
        return speed(args)
    (evidence / "scene.png").unlink(missing_ok=True)
    return scene(args)


if __name__ == "__main__":
    sys.exit(main())
