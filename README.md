# The Urbz: Sims in the City - Static Recompilation

<a href="https://recomplauncher.com"><picture><source media="(prefers-color-scheme: dark)" srcset="https://recomplauncher.com/assets/press/launcher/badge-light.svg"><img alt="Get it on RecompLauncher" src="https://recomplauncher.com/assets/press/launcher/badge-dark.svg" height="48"></picture></a>

An unofficial native port of the original Xbox game The Urbz: Sims in the City (USA) to
Windows, Linux and macOS. The game's x86 code is translated to C++ ahead of time with the
[XboxXBERecomp SDK](https://github.com/julian-perge/XboxXBERecomp). The port uses no emulator,
no Wine and no virtual machine.

You need your own copy of the disc. The downloads hold **no game files**: the setup reads your
disc and builds the game's code on your computer.

## Play with RecompLauncher

> [!NOTE]
> These steps need release v0.6.0-jp.3, which is not out yet. For v0.6.0-jp.2, read
> [the README of that release](https://github.com/julian-perge/urbz-recomp/blob/v0.6.0-jp.2/README.md).

[RecompLauncher](https://recomplauncher.com) installs the game on Windows and Linux, sets it up
from your disc and updates it. Steps 1 and 2 need a mouse and a keyboard. To do the rest with a
controller, hold its Menu button for one second before step 3 and let go. That opens Big Picture
mode.

1. Install RecompLauncher and open its **Library**.
2. Choose **Add a Recomp**, paste `https://github.com/julian-perge/urbz-recomp` and choose
   **Next**. Then choose **Add to Library** and **Install**. The launcher can say that this looks
   like a game in the Catalog, with a button **See It**. That is another version of the port, so go
   on with **Add to Library**.

   An empty Library does not show **Add a Recomp**. In that case, add any game from the Catalog to
   the Library first. You do not have to install that game.
3. Choose **Play**, then **Choose File**, and select your
   [disc image](https://github.com/julian-perge/urbz-recomp/blob/master/README.md#the-disc).
4. Choose **Set Up**. The launcher checks the disc, and the game builds its code from it. The
   build took 11 to 26 seconds on the test computers.
5. When the launcher says "Ready to Play", choose **Play**.

Keep the disc image where it is, because the game reads it each time you play.

- **Settings** are under **Game Settings** on the game's page in RecompLauncher. **F1** opens a
  panel with most of them in the game.
- **Saves** are in `recompdata/hdd/E` in the game's folder. To open `recompdata/hdd`, choose
  **Game Settings**, then **Open** in the row **Saves**.
- **To quit with a controller**, save in the game, press both sticks in and hold them for one
  second. Then choose **Quit**. With a keyboard, press Alt+F4.
- **On a GNOME desktop**, such as Ubuntu, RecompLauncher's Big Picture mode can stay hidden when
  the game closes. Press Alt+Tab to bring it back.

To move from release v0.6.0-jp.2, read
[how to keep your saves](https://github.com/julian-perge/urbz-recomp/blob/master/docs/release-notes.md#keep-your-saves-from-v060-jp2).

### The disc

You need the USA release for the original Xbox (EA-096, title ID `0x45410060`). A full disc image
(`.iso`), a trimmed one (XISO) and a folder with all files of the disc work. Only the USA release is
supported.

### What your computer needs

| | Windows | Linux |
| --- | --- | --- |
| System | Windows 10 version 1703 or newer, 64 bit | Linux x64 with glibc 2.35 and the libstdc++ of GCC 12, or newer: Ubuntu 22.04, Debian 12 and newer distributions |
| Processor | 64-bit Intel or AMD processor with SSE4.2 and POPCNT | 64-bit Intel or AMD processor with SSE4.2 and POPCNT |
| Graphics card | Direct3D 11 or 12 with feature level 11_0, or Vulkan 1.3. Tested with a GeForce RTX 3090 Ti | Vulkan 1.3. Tested with a GeForce GTX 1650 |
| Memory | Tested with 8 GB | Tested with 16 GB |
| Free space | 1 GB free after the install, for the setup. A full disc image takes another 7.8 GB | 1 GB free after the install, for the setup. A full disc image takes another 7.8 GB |

Nobody has looked for the slowest computer that runs the game.
[docs/windows.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/windows.md) and
[docs/linux.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/linux.md)
have the details of each package.

## Play without RecompLauncher

1. Download the package for your system from the
   [latest release](https://github.com/julian-perge/urbz-recomp/releases/latest) and unpack it.

   | System | Package |
   | --- | --- |
   | Windows | `Urbz-<version>-windows-x64.zip` |
   | Linux | `Urbz-<version>-linux-x64.tar.zst` |
   | macOS 12 or newer, Apple Silicon | none yet: [build it from source](https://github.com/julian-perge/urbz-recomp/blob/master/docs/macos.md) |

2. Start `Urbz.exe` on Windows or `./Urbz` on Linux. The game's own launcher
   opens.
3. Choose **Change**, then **Disc image...** or **Folder...**, and select your disc. You can also
   drop the disc image on the window, or put it in the `assets` folder of the package before you
   start.
4. Choose a preset (Recommended, Original Xbox or Steam Deck), or change single settings, then
   press **PLAY**.

The first PLAY builds the game code from your disc, and the launcher shows the progress. Windows
and Linux packages hold the compiler for it. On macOS the first start asks macOS to install the
Command Line Tools when they are missing. Later starts build nothing. The launcher asks before it
starts a disc of another release.

Your saves are in `hdd/E` beside the program. To quit on Windows or Linux, press Alt+F4.

## Status

A new game goes through Create-an-Urb to the rooftop where the city starts.

| System | What the checks prove |
| --- | --- |
| Windows | 2026-12-25, Windows 11 with an RTX 3090 Ti. In Windows Sandbox, RecompLauncher installed a test package and set the game up from the disc. A new game was saved, closed and loaded again. |
| Linux | 2026-12-25, Ubuntu 26.04 with a GTX 1650. The same steps worked in Big Picture with controller buttons. The player reached the apartment on 98th Ave. |
| macOS | 2026-12-05, on an M2 Pro: a new game reaches the Create-an-Urb room, and START from a gamepad opens the main menu. |

Those runs used a virtual controller or the keyboard, and the sound was off. Nobody has tested a
real controller, the sound, a long play session, an AMD card or a Steam Deck on this build.

- If the game stops loading after **Create Urb**, close it and start again.
  The [release notes](https://github.com/julian-perge/urbz-recomp/blob/master/docs/release-notes.md#known-limits) have the details.
- A screen wider than 16:9 gets a 16:9 picture with black bars. The game draws no wider view yet.
- Texture packs, texture dumps and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- macOS draws no point sprites.

[docs/performance.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/performance.md)
has the measured frame rates.
[docs/status.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/status.md)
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

The game's page in RecompLauncher and the Controls page of the game's own launcher have two settings
for them. When **Keyboard and mouse** is off, a connected controller alone plays. With no controller
the keyboard always plays. **Mouse camera speed** sets how fast the camera follows the mouse, from
25% to 300%.

## Settings

RecompLauncher shows the settings on the game's page. The game's own launcher does not open then.
Set **HUD** to **Modern** for sharp text and meters or **Original** for the Xbox graphics.
The modern HUD shows Xbox button names in the tutorial. For example, **[A]** means the A button
on a controller or the space bar on a keyboard.

**The game's own launcher** opens when you start the game without RecompLauncher. It has the pages
Display, Graphics, Audio, Game, Controls and Launcher. Three presets set many settings at once.
They are Recommended, Original Xbox and Steam Deck. The Game page turns the modern HUD on or off.
When your disc is chosen, the launcher takes its logo, its background, a loading picture and its
colours from the disc. The repository and the release hold none of them, so the launcher has a
plain look until a disc is chosen.
PLAY saves the settings to `settings.toml` beside the game. Under RecompLauncher that file is in
`recompdata`. To start straight into the game, turn on **Skip the launcher** on the Launcher page.
Hold Shift, or Back on a controller, while the game starts to see the launcher again.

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

[docs/settings.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/settings.md)
lists each key of `settings.toml`, the presets and the folders that the game makes (saves, logs).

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
| Build the game from source on Windows, Linux or macOS | [docs/building.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/building.md) |
| Run the checks: `tools/check_linux.sh`, `tools/check_macos.sh`, `tools/check_windows.sh`, `tools/check_python.sh`, `tools/check_docs.py` | [docs/building.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/building.md#checks) |
| Change the port: hooks, `config/game.toml`, test switches | [docs/building.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/building.md#work-on-the-port) |
| Make a release with `tools/release/release.py` | [tools/release/README.md](https://github.com/julian-perge/urbz-recomp/blob/master/tools/release/README.md) |
| Know the SDK: the forks, the pinned commit, what changed with the move | [docs/sdk.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/sdk.md) |
| Know one platform: packages, limits, what was tested | [docs/windows.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/windows.md), [docs/linux.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/linux.md), [docs/macos.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/macos.md) |
| See the measurements | [docs/performance.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/performance.md) |
| See the toolchain versions and the Windows cross build | [docs/toolchain.md](https://github.com/julian-perge/urbz-recomp/blob/master/docs/toolchain.md) |

Research write-ups. The ones marked "history" at their top were made on the old SDK base:

- The disc and the XBE: [iso-extract](https://github.com/julian-perge/urbz-recomp/blob/master/docs/iso-extract.md),
  [xbe-analysis](https://github.com/julian-perge/urbz-recomp/blob/master/docs/xbe-analysis.md),
  [kernel-coverage](https://github.com/julian-perge/urbz-recomp/blob/master/docs/kernel-coverage.md),
  [gap-analysis](https://github.com/julian-perge/urbz-recomp/blob/master/docs/gap-analysis.md)
- The SDK as it was on 2026-10-11: [sdk-workflow](https://github.com/julian-perge/urbz-recomp/blob/master/docs/sdk-workflow.md)
- Bring-up, frame rate, the modern HUD, the cheats and the Linux target: [status](https://github.com/julian-perge/urbz-recomp/blob/master/docs/status.md)
- Input and the draw path of the game: [input-and-draw-path](https://github.com/julian-perge/urbz-recomp/blob/master/docs/input-and-draw-path.md)

## Legal

Bring your own disc. Do not commit or distribute the XBE, the disc image, extracted assets, or
any key material. `assets/`, `generated/`, `*.iso` and `out/` are ignored by git for that reason.
The SDK is MIT licensed; see `sdk/LICENSE` and `sdk/THIRD_PARTY.txt`.
