# Frame rate and game speed

On Linux, the city clock advanced 0.7926 to 0.7942 game minutes per real second
with the [test package at 20462af](https://github.com/julian-perge/urbz-recomp/commit/20462afc9118a3b614ff44598e70ca53c42ea30d).
The test covered 30, 60, 120, 144 and 240 fps, **Your display's rate** and **No limit**.
Without a limit the game reached 1171 fps.

The camera rows of [`recomp check speed`](building.md#recomp-check) come from a script that held the right stick for 0.12 seconds to zoom
and 0.5 seconds to turn. Each number is the mean of five holds.

| Limit (fps) | Zoom (game units) | Turn (degrees) |
| --- | --- | --- |
| 60 | 9.22 | 49.89 |
| 144 | 9.10 | 49.95 |
| 240 | 9.31 | 49.97 |

[deviations.md](deviations.md) has the rules for frame rates above 60 fps, and the list of what the
port changes in the original game.

## Code that counts frames (2026-12-29)

Nine functions of the game count frames or move by a fixed share in each frame, so they ran faster
above 60 fps ([#119](https://github.com/julian-perge/urbz-recomp/issues/119)). `src/game/hooks.cpp`
wraps them. The frame step hook `sub_0018E360` gives the wrappers two values in each frame:

- `g_console_frames` is the frame time divided by the console's frame time.
- `g_console_frame_due` is true in the frames in which a frame of the console is due. The hook adds
  up the frame times. A frame is due when the sum is above the console's frame time less 1.5 ms. The
  hook then takes one console frame from the sum, and keeps at most one more. The 1.5 ms lets each
  frame count at 60 fps when the frame times vary a little.

The console's frame time is the tick size that the game's constructor left at `[0x2F024C]`. The hook
reads it once, before it writes its own tick size there.

| Wrapper | What it does |
| --- | --- |
| `sub_000FB840`, the update of the sound scripts | When no console frame is due, skips the call. The clocks at `+0x34` and `+0x10` and the scripts wait for the next one |
| `sub_000B3B90`, the update of the sound manager | When no console frame is due, puts the clock at `[this+0xC]+4` back after the call added 1 (`0xB3BAF`) |
| `sub_0012F2D0`, the interaction menu | When no console frame is due, skips the call in the states 2, 3, 5 and 6 at `+0x69`. These open, close and scroll the menu by the count at `+0x64`. The other states read the buttons, so a skipped call could lose a press |
| `sub_001302E0` and `sub_00130640`, the action queue | When no console frame is due, adds 1 to the countdown at `+0x30A` before the call takes 1. The call then draws the same count and still reads the buttons |
| `sub_00020880`, the camera that follows the Urb | Replaces the share 0.3 at `[0x2E4DCC]` for the call by `1 - 0.7^n`, where `n` is `g_console_frames` |
| `sub_0017E400` and `sub_0017C1E0`, the height of a selection cursor | The same for the share 0.3 at `[0x2E4D44]` |
| `sub_000BD250`, the fades of sounds and music | When no console frame is due, adds 1 to each count above 1 before the call, and then puts the volume of each such sound at `+0x2C` back. The volume steps of the music at `[0x2D2EA0]` and `[0x2D2A00]` are multiplied by `g_console_frames` for the call, up to 1. A count of 1 means "now" and stays |

One Mac run on 2026-12-29 measured the wrappers without a window. It used a local probe build of the
same hooks with a file that turned them off while the game ran, so both columns at 240 fps come from
one walk. Each time is in milliseconds:

| What was measured | At 60 fps | At 240 fps without the wrappers | At 240 fps with them |
| --- | --- | --- | --- |
| Clock of the sound scripts, steps a second | 59.8 to 60.0 | 240.0 | 60.0 |
| Interaction menu opens and closes | 133 | 33 | 125 and 129 |
| Interaction menu scrolls | 83 | 21 | 71 to 83 |
| Entry of the action queue moves | 165 to 167 | 41 to 58 | 154 to 167 |
| Camera has settled by 90% after the Urb stops | 114 to 134 | 29 to 33 | 108 to 125 |
| Cursor height has settled by 90% | 98 to 101 | 25 | 104 |
| A sound fades over a count of 90 | 1466 | 367 | 1475 |

The probe forced the last two and the scroll, because the walk did not reach them. It lifted the
cursor by 1 unit each second, gave a changed volume a count of 90, and started a scroll in a menu
with one entry. In play the walk saw sound counts of 1 only. No run reached `sub_0017C1E0`, a fade of
the music, or a fade that the game itself asked for.

The `speed` check reads the clock of the sound scripts at each limit
([building.md](building.md#checks)).
