# Measurements

Frame rates, draw counts and game speed, each with the build and the machine it was measured
on. A number from the old SDK base says so. [sdk.md](sdk.md) has the two bases.

## Windows, current SDK

PC with a Ryzen 9 3950X and an RTX 3090 Ti, release build, no frame cap and no vsync, measured
with `8027a87:tools/check_windows.sh ab --still --uncapped --draws N` at SDK commit `f6f205a`. The scene
is the rooftop where the game starts, with the pause menu open.

| Renderer | Frames per second | Draws per frame |
| --- | --- | --- |
| Vulkan | 500 | 742 |
| Direct3D 12 | 490 | 738 |

[XboxXBERecomp#28](https://github.com/julian-perge/XboxXBERecomp/issues/28) has the numbers for
each thread. [#11](https://github.com/julian-perge/urbz-recomp/issues/11) compares the MinGW
build with the `windows-cross` build: the first start of the MinGW zip takes longer, and the
game runs at the same speed.

## macOS, current SDK

M2 Pro with macOS 27.2. In the menus a capture of every 120th frame arrived every 2.0 s, which
is 60 frames per second. In the Create-an-Urb room (585 draws per frame) a capture of every
60th frame arrived every 1.05 to 1.1 s, and the write of a capture takes part of that time.

Without captures, measured on 2026-12-07 at SDK commit `bbb84ab` with
`07f2705:tools/check_macos.sh ab --still --draws 743 --windows 3`: the rooftop where the game starts,
with the pause menu open (741 to 742 draws per frame), on Vulkan over MoltenVK. The check runs
the code from before the two speed-ups of
[XboxXBERecomp#28](https://github.com/julian-perge/XboxXBERecomp/issues/28) and the code with
them in turns in one game. The numbers are medians of 3 windows of 15 s for each code, in ms
per frame of the render thread, old code -> new code.

| Run | Frames per second | `state` | `draw` |
| --- | --- | --- | --- |
| Frame cap of 60 and vsync | 60.0 | 0.62 -> 0.33 | 1.36 -> 1.24 |
| No frame cap, no vsync | 120.0 | 0.57 -> 0.29 | 1.08 -> 1.03 |
| No frame cap, no vsync, only the draw reuse switched | 120.0 | 0.31 -> 0.32 | 1.09 -> 1.11 |

- The game holds 60.0 frames per second at the cap. Without the cap and vsync it runs at 120.0,
  the rate of the display: the present waits for the display, so a higher rate does not show
  on this Mac.
- The draw state marks take about 0.3 ms from `state` in every run.
- `draw` shows no clear effect here. It is 0.05 and 0.12 ms shorter with the new code in the
  first two rows, and 0.02 ms longer with the draw reuse alone. Two earlier runs of the same
  check on the same day gave 0.09 and 0.15 ms longer, so the difference is inside the spread of
  this machine while other work runs on it.

[XboxXBERecomp#35](https://github.com/julian-perge/XboxXBERecomp/issues/35) has the numbers of
both games beside those of the Windows PC.

## Windows, old SDK base

Recorded 2026-10-16 to 2026-10-18 by the first port, on a PC with an RTX 5060 Ti.

- Game speed: 1.000 game seconds per real second at a frame cap of 60, at 144 and with no cap.
  The engine counted its frame step in whole 60ths of a second, so before the fix the game ran
  2.4 times too fast at 144 fps.
- A city district at three camera distances, with a frame cap of 60: 60.0 fps at each, where the
  far distance gave 43.4 fps before. With no cap: 183.2 to 278.3 fps, where it was 41.6 to 64.0.
- Most of what a far camera costs is the game's own code. It draws every object in view, 929 draws at the
  far distance and 801 at the near one. With no cap a frame took 1.87 ms longer at the far distance, and
  1.49 ms of that was outside the Direct3D calls.
- The first entry into a district: one frame took 452.8 ms for shader compiles before. With a
  warm shader cache nothing is compiled, and the longest frame took 85.9 ms.

## Linux, old SDK base

PC with an AMD BC-250 (RADV), 2026-10-19: Create-an-Urb drew 528 to 585 draws per frame at
60.0 fps, the default frame cap, with 0 skipped draws.

## The recompiled code

15,942 functions and 910,100 instructions (`generated/game/x86_recomp_stats.txt` after a build).
The macOS executable without the game's translated code is 10.8 MB, and was 19.8 MB with it.
