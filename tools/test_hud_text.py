#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Check the dialogue text of the modern HUD: the button names, the coloured words and the marks.

Compiles src/game/hud_text.h with clang++ and gives it texts with the tags of the game. Starts no
game and needs no game files.
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BODY_BYTES = 512  # hud::Chat::body

# text_probe CAP HEX: the text as UTF-16 units of 4 hex digits. Prints the body as hex, then one
# line for each coloured run.
PROBE = r"""
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "game/hud_text.h"

int main(int, char** argv) {
    const int cap = std::atoi(argv[1]);
    const std::string hex = argv[2];
    std::u16string text;
    for (size_t i = 0; i < hex.size(); i += 4)
        text += char16_t(std::stoul(hex.substr(i, 4), nullptr, 16));
    std::vector<char> buf(size_t(cap) + 32, '#');
    hud::Span spans[16];
    int count = 0;
    hud::ParseText(text, buf.data(), cap, spans, &count);
    for (size_t i = size_t(cap); i < buf.size(); i++)
        if (buf[i] != '#') return 3;
    for (const char* c = buf.data(); *c; c++) std::printf("%02x", unsigned(uint8_t(*c)));
    std::printf("\n");
    for (const hud::Span* s = spans; s < spans + count; s++)
        std::printf("%u %u %06x\n", unsigned(s->start), unsigned(s->length), unsigned(s->colour));
}
"""

# The picture that the game draws for each number, by the table that sub_0012DDE0 fills.
BUTTONS = (
    *("A", "B", "Left Stick", "D-pad", "Right Stick", "START", "X", "Y", "White", "White"),
    *("Black", "L", "R", "X", "Y", "X", "Y", "X", "Y", "X"),
)
EFFECTS = (
    *("REVEAL_01", "TIPSY", "BULGE_01", "SEARCHLIGHT_01", "OUTLINE_01", "WAVE_01", "RUMBLE_01"),
    *("PARTICLE_04", "BLINK_3E64", "ROTATE_01", "ROCK_L_5C0A", "PULSE_9601303164", "FONT_96"),
)

type Runs = list[tuple[str, str]]

CASES: dict[str, tuple[str, str, Runs]] = {
    "a button": ("Press <BUTTON_00> to start", "Press [A] to start", []),
    "a button with an effect in front": ("<PARTICLE_01><BUTTON_0B>!", "[L]!", []),
    "a colour after a button": (
        "Move <BUTTON_02> to the <COLOR_FFBF692A>BAR<COLOR_FFFFFFFF>.",
        "Move [Left Stick] to the BAR.",
        [("BAR", "bf692a")],
    ),
    "a colour that ends at a blank": (
        "Use <COLOR_FFBF692A>STAIRS and <BUTTON_00>, <COLOR_FF33CC33>Rep",
        "Use STAIRS and [A], Rep",
        [("STAIRS", "bf692a"), ("Rep", "33cc33")],
    ),
    "a colour that ends at a line break": (
        "<COLOR_FFBF692A>STYLE\r\nand more",
        "STYLE\nand more",
        [("STYLE", "bf692a")],
    ),
    "a colour that ends at an effect": (
        "from <COLOR_FFFFFF33>Darius<FONT_64>.",
        "from Darius.",
        [("Darius", "ffff33")],
    ),
    "a colour with a blank before its word": (
        "have <COLOR_FFBF692A> MORE fun",
        "have  MORE fun",
        [("MORE", "bf692a")],
    ),
    "a colour that ends at a button": (
        "<COLOR_FFBF692A><BUTTON_02>STAIRS",
        "[Left Stick]STAIRS",
        [("[Left Stick]", "bf692a")],
    ),
    "a star after a word with no blank": (
        "<COLOR_FFFFFF33>REP<COLOR_FFFFFF33>` now",
        "REP now",
        [("REP", "ffff33")],
    ),
    "a star with a comma": (
        "<COLOR_FFFFFF33>REP <COLOR_FFFFFF33>`, now",
        "REP, now",
        [("REP", "ffff33"), (",", "ffff33")],
    ),
    "a star at the end": ("your REP <COLOR_FFFFFF33><FONT_96>`", "your REP", []),
    "a colour that starts at a button": (
        "\u00e9\u2122<COLOR_FFFFFF33><BUTTON_06><COLOR_FFFFFFFF>",
        "\u00e9\u2122[X]",
        [("[X]", "ffff33")],
    ),
    "an unknown tag": ("Press UP on <Dpad>", "Press UP on [Dpad]", []),
    "a button number the game does not have": (
        "<BUTTON_14><BUTTON_1>",
        "[BUTTON_14][BUTTON_1]",
        [],
    ),
    "a cut tag": ("Press <BUTTON_0", "Press [BUTTON_0]", []),
    "an ellipsis in a coloured word": (
        "enough <COLOR_FFBF692A>FUN\u2026. \r\nBored staff get <COLOR_FFDD0000>FIRED",
        "enough FUN.... \nBored staff get FIRED",
        [("FUN....", "bf692a"), ("FIRED", "dd0000")],
    ),
    "curly quotes": (
        'you\u2019re in \u201e<COLOR_FFBF692A>Pulsie". Oto',
        'you\'re in "Pulsie". Oto',
        [('Pulsie".', "bf692a")],
    ),
    # texts of the tutorial, read from the running game
    "tutorial: POWER SOCIAL": (
        (
            "Press <BUTTON_00> to start the <COLOR_FFBF692A><PARTICLE_04>POWER_SOCIAL.  Press "
            "<BUTTON_00> again to set the target zone size, then press <BUTTON_00> to hit the zone."
            "\r\n\r\n1... 2... 3!  Hit the smallest zone you can!"
        ),
        (
            "Press [A] to start the POWER SOCIAL.  Press [A] again to set the target zone size, "
            "then press [A] to hit the zone.\n\n1... 2... 3!  Hit the smallest zone you can!"
        ),
        [("POWER SOCIAL.", "bf692a")],
    ),
    "tutorial: REPUTATION": (
        (
            "Nice\u2026 you could get a <COLOR_FFFFFF33>REPUTATION <COLOR_FFFFFF33><FONT_96>"
            "<ROCK_L_5C19>` in this city!  I'll be checking up on you."
        ),
        "Nice... you could get a REPUTATION in this city!  I'll be checking up on you.",
        [("REPUTATION", "ffff33")],
    ),
    "tutorial: APARTMENT": (
        "pay <COLOR_FFBF692A>RENT on your new <COLOR_FFBF692A><PARTICLE_06>APARTMENT!",
        "pay RENT on your new APARTMENT!",
        [("RENT", "bf692a"), ("APARTMENT!", "bf692a")],
    ),
    "tutorial: Darius": (
        (
            "Hi, I'm <COLOR_FFBF692A>Darius. <COLOR_FFBF692A>Will tells me that you can do a "
            "<COLOR_FFBF692A><PARTICLE_04>POWER_SOCIAL. Let's see it!"
        ),
        "Hi, I'm Darius. Will tells me that you can do a POWER SOCIAL. Let's see it!",
        [("Darius.", "bf692a"), ("Will", "bf692a"), ("POWER SOCIAL.", "bf692a")],
    ),
    **{
        f"button {number:02X}": (f"<BUTTON_{number:02X}>", f"[{name}]", [])
        for number, name in enumerate(BUTTONS)
    },
    **{f"effect {tag}": (f"a<{tag}>b", "ab", []) for tag in EFFECTS},
}


def parse(probe: Path, text: str, cap: int) -> tuple[str, Runs]:
    units = text.encode("utf-16-be").hex()
    done = subprocess.run([probe, str(cap), units], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(f"FAIL: the probe ended with code {done.returncode} for {text!r}")
    body, *runs = done.stdout.splitlines()
    shown = bytes.fromhex(body)
    found: Runs = []
    for run in runs:
        start, length, colour = run.split()
        found.append((shown[int(start) : int(start) + int(length)].decode(), colour))
    return shown.decode(), found


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    failed = 0
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "text_probe.cpp"
        source.write_text(PROBE, encoding="utf-8")
        probe = Path(folder) / "text_probe.exe"
        flags = ["-std=c++20", "-Wall", "-Wextra", "-Werror", "-I", REPO / "src"]
        subprocess.run(["clang++", *flags, source, "-o", probe], check=True)
        for name, (text, body, runs) in CASES.items():
            found = parse(probe, text, BODY_BYTES)
            if found != (body, runs):
                failed += 1
                print(f"FAIL: {name}: {text!r} gives {found}, not {(body, runs)}")
        for cap in range(8, 32):
            for text, body in (
                ("Move <BUTTON_02> now", "Move [Left Stick] now"),
                ("Nice\u2026 or\u2026 not\u2026 at\u2026 all", "Nice... or... not... at... all"),
            ):
                shown, _ = parse(probe, text, cap)
                if len(shown) >= cap or not body.startswith(shown):
                    failed += 1
                    print(f"FAIL: a buffer of {cap} bytes holds {shown!r}")
    if failed:
        return 1
    print(f"PASS: {len(CASES)} texts, and no text leaves its buffer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
