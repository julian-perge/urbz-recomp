# The Urbz: Sims in the City - Static Recompilation

An unofficial native port of the original Xbox game *The Urbz: Sims in the City* (USA) to
Windows, Linux and macOS. The game's x86 code is translated to C++ ahead of time with the
[XboxXBERecomp SDK](https://github.com/julian-perge/XboxXBERecomp). The port uses no emulator,
no Wine and no virtual machine.

You need your own copy of the disc. The downloads hold **no game files**: the first PLAY reads
your disc and builds the game's code on your computer.

## Play

1. Download the package for your system from release [v0.6.0-jp.2](https://github.com/julian-perge/urbz-recomp/releases/tag/v0.6.0-jp.2) and unpack it.

   | System | Package | Details |
   | --- | --- | --- |
   | Windows 10 or newer, 64 bit | `Urbz.zip` | [docs/windows.md](docs/windows.md) |
   | Linux x64: Ubuntu 22.04, Debian 12 or newer | `Urbz-linux-x64.tar.zst` | [docs/linux.md](docs/linux.md) |
   | macOS 12 or newer, Apple Silicon | not in this release: build it from source | [docs/macos.md](docs/macos.md) |

2. Put the disc image (`.iso`) of your game in the `assets` folder of the package. The files
   extracted from the disc work too.
3. Start `Urbz.exe` on Windows or `./Urbz` on Linux. On macOS, build the game first
   and start it as [docs/macos.md](docs/macos.md) says. The launcher opens.
4. Choose a preset (Recommended, Original Xbox or Steam Deck), or change single settings, then
   press **PLAY**.

The first PLAY builds the game code from your disc, and the launcher shows the progress. On
Windows and Linux the package holds the compiler for it. On macOS the first start asks macOS to
install the Command Line Tools when they are missing. Later starts build nothing.

A disc in another folder works too: choose **Change** on the launcher's home page, then
**Disc image...** or **Folder...**. You can also drop the disc image on the window. The port is
made for the USA release (title ID `0x45410060`). The launcher asks before it starts a disc of
another release.

## Status

In progress. The game boots, plays its intro movies, and a new game goes through Create-an-Urb
to the rooftop where the city starts.

| System | What the checks prove |
| --- | --- |
| Windows | 2026-12-04: a new game reaches the rooftop in the Vulkan renderer and in the Direct3D 12 renderer. The release zip built its game code at the first start and reached the title screen in Windows Sandbox. |
| Linux | 2026-12-03: the Linux build built its game code at the first start and reached the title screen in a container with a software Vulkan driver. Play on a Linux PC with a GPU is not tested on the current SDK. |
| macOS | 2026-12-05, on an M2 Pro: a new game reaches the Create-an-Urb room, and START from a gamepad opens the main menu. |

Not tested on the current SDK: play after the rooftop, saving, and long play sessions. Known
gaps:

- A screen wider than 16:9 gets a 16:9 picture with black bars. The game draws no wider view yet.
- Texture packs, texture dumps and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- macOS draws no point sprites, and nobody has tested a real gamepad or the sound there.

[docs/performance.md](docs/performance.md) has the measured frame rates. [docs/status.md](docs/status.md)
is the record of the first bring-up.

## Controls

The game reads an Xbox controller. Up to four controllers work, in the order they are plugged
in. The keyboard and the mouse act as the first controller:

| Keyboard / mouse | Pad | In game |
| --- | --- | --- |
| `W` `A` `S` `D` | left stick | walk; menus that read the stick |
| arrow keys | D-pad | menu and dialog navigation |
| mouse, right button held | right stick | camera: rotate and zoom |
| `Q` / `E` | right stick left/right | rotate the camera |
| `R` / `F` | right stick up/down | zoom the camera in / out |
| mouse wheel | right stick up/down, in pulses | zoom the camera in / out |
| space | A | accept, interact |
| escape, backspace | B | cancel, back |
| `X` / `Y` | X / Y | |
| `Z` / `C` | left / right trigger | |
| `1` / `2` | black / white | |
| enter | Start | "press Start", pause menu |
| tab | Back | |
| shift / ctrl, middle mouse | left / right stick click | |

The camera has no separate tilt: the game turns it on the X axis of the right stick and zooms
on the Y axis. The game reads keys only while its window has focus. While the F1 panel is
open, the panel has the keyboard and the mouse, and the game sees neither.

The Controls page of the launcher has two settings for them. When **Keyboard and mouse**
is off, a connected controller alone plays. With no controller the keyboard always plays. **Mouse
camera speed** sets how fast the camera follows the mouse, from 25% to 300%.

## Settings

**The launcher** opens before the game. It has the pages Display, Graphics, Audio, Game, Controls
and Launcher, and three presets that set many settings at once: Recommended, Original Xbox and
Steam Deck. The Game page turns the modern HUD on or off. When your disc is chosen, the launcher
takes its logo, its background, a loading picture and its colours from the disc. The repository
and the release hold none of them, so the launcher has a plain look until a disc is chosen.
PLAY saves the settings to `settings.toml` beside the game. To start straight into the game,
turn on **Skip the launcher** on the Launcher page. Hold Shift, or Back on a controller, while
the game starts to see the launcher again.

**F1** opens the settings panel in the game. **Apply** uses the rows at once, and **Save** also
writes them to `settings.toml`.

| Section | Row | Values |
| --- | --- | --- |
| Display | Display mode | Fullscreen, Borderless, Windowed |
| | Resolution | Desktop, or 1280 x 720 to 5120 x 1440. Greyed out in Borderless, which has the size of its display |
| | Aspect ratio | auto, 4:3, 16:9, 16:10, 21:9, 32:9. The game draws a 4:3 or a 16:9 picture, and black bars fill the rest. A change between those two is complete after a restart |
| | Ultrawide | no effect in this build: a shape wider than 16:9 gets a 16:9 picture with side bars |
| | Vertical sync | on, off |
| | Frame rate cap | unlimited, 30, 60, 72, 120, 144, 165, 240. The game runs at its real speed at each of them |
| | HDR, Paper white, Peak brightness | Windows only |
| Quality | Render scale | 50% to 200% of the output height |
| | Anisotropic filtering | as the game asks, 2x, 4x, 8x, 16x |
| HUD | Modern HUD | on draws the reputation, clock, mood and motives as vectors at the output's resolution. Off gives the game's 640 x 480 HUD back |
| Cheats | Cheat gnome, Unlock all socials, Acquire skill, Fill all motives, Max physical, Max mental, Max artistic, Power social | each row enters one of the game's own pad codes. They work in the city only, the game clears them at the main menu, and none is saved |
| | Team photo | on the Credits screen: the credits show the photo of the development team |

**F2** shows the frame times.

[docs/settings.md](docs/settings.md) lists each key of `settings.toml`, the presets and the
folders that the game makes beside itself (saves, logs).

## Credits

This port stands on the work of other people:

- [TGP482/XboxXBERecomp](https://github.com/TGP482/XboxXBERecomp) is the SDK: the recompiler, the
  runtime, the Xbox kernel and XDK libraries, and the Direct3D 12, Direct3D 11 and Vulkan
  renderers.
- [abilliontokens/urbz-recomp](https://github.com/abilliontokens/urbz-recomp) is the first port
  of this game, and this repository is a fork of it. With
  [abilliontokens/XboxXBERecomp](https://github.com/abilliontokens/XboxXBERecomp) it brought the
  native Linux build, the frame-rate fixes, the keyboard and mouse controls, the modern HUD, the
  cheats and the research in `docs/`.
- [julian-perge/XboxXBERecomp](https://github.com/julian-perge/XboxXBERecomp) is the SDK fork
  that this port builds on now: TGP482's `main` with the Linux and macOS platform code, the
  launcher and the build of the game code at the first start.
- [GiZcesi/OpenTricky](https://github.com/GiZcesi/OpenTricky) is the model for the launcher.
- The launcher's type is [Fredoka One](https://github.com/hafontia/Fredoka-One) by Milena
  Brandao and [Varela Round](https://fonts.google.com/specimen/Varela+Round) by Joe Prince, both
  under the SIL Open Font License (`launcher/fonts`).
- Libraries and tools: [SDL3](https://github.com/libsdl-org/SDL),
  [MoltenVK](https://github.com/KhronosGroup/MoltenVK), [Vulkan](https://www.vulkan.org/),
  [glslang](https://github.com/KhronosGroup/glslang),
  [SPIRV-Tools](https://github.com/KhronosGroup/SPIRV-Tools),
  [Dear ImGui](https://github.com/ocornut/imgui), [RmlUi](https://github.com/mikke89/RmlUi),
  [FreeType](https://freetype.org), [toml++](https://github.com/marzer/tomlplusplus),
  [clang](https://clang.llvm.org/) and [xwin](https://github.com/Jake-Shadle/xwin).
  `THIRD_PARTY.txt` in each package has the licenses.

## For developers

The files below are in the repository:
[github.com/julian-perge/urbz-recomp](https://github.com/julian-perge/urbz-recomp).

```
assets/        your disc image or the files extracted from it (never committed)
config/        game.toml, the recompiler config: XDK function names, hooks, switches
docs/          build, platform and SDK notes, and the research write-ups
sdk/           the XboxXBERecomp SDK, a submodule
src/common/    host code: game info, the F1 panel, the modern HUD, keyboard and mouse input
src/game/      hooks and overrides for recompiled functions, the cheats, the HUD values
tools/         disc and XBE readers, the check scripts, the release script
generated/     the recompiler's output (never committed)
```

| To do this | Read |
| --- | --- |
| Build the game from source on Windows, Linux or macOS | [docs/building.md](docs/building.md) |
| Run the checks: `tools/check_macos.sh`, `tools/check_windows.sh`, `tools/check_python.sh`, `tools/check_docs.py` | [docs/building.md](docs/building.md#checks) |
| Change the port: hooks, `config/game.toml`, test switches | [docs/building.md](docs/building.md#work-on-the-port) |
| Make a release with `tools/release/release.py` | [tools/release/README.md](tools/release/README.md) |
| Know the SDK: the forks, the pinned commit, what changed with the move | [docs/sdk.md](docs/sdk.md) |
| Know one platform: packages, limits, what was tested | [docs/windows.md](docs/windows.md), [docs/linux.md](docs/linux.md), [docs/macos.md](docs/macos.md) |
| See the measurements | [docs/performance.md](docs/performance.md) |
| See the toolchain versions and the Windows cross build | [docs/toolchain.md](docs/toolchain.md) |

Research write-ups. The ones marked "history" at their top were made on the old SDK base:

- The disc and the XBE: [iso-extract](docs/iso-extract.md), [xbe-analysis](docs/xbe-analysis.md),
  [kernel-coverage](docs/kernel-coverage.md), [gap-analysis](docs/gap-analysis.md)
- The SDK as it was on 2026-10-11: [sdk-workflow](docs/sdk-workflow.md)
- Bring-up, frame rate, the modern HUD, the cheats and the Linux target: [status](docs/status.md)
- Input and the draw path of the game: [input-and-draw-path](docs/input-and-draw-path.md)

## Legal

Bring your own disc. Do not commit or distribute the XBE, the disc image, extracted assets, or
any key material. `assets/`, `generated/`, `*.iso` and `out/` are ignored by git for that reason.
The SDK is MIT licensed; see `sdk/LICENSE` and `sdk/THIRD_PARTY.txt`.
