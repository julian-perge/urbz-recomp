# The Urbz: Sims in the City - Static Recompilation

An unofficial native PC port of the original Xbox release of *The Urbz: Sims in the City* (USA),
produced by statically recompiling the game's x86 XBE with the
[XboxXBERecomp SDK](https://github.com/TGP482/XboxXBERecomp) (vendored in `sdk/`). Its targets are
**Windows** (Direct3D 12 + XAudio2) and **Linux** (Vulkan + SDL3), from the same recompiled
code. This branch also builds natively for **macOS on Apple Silicon** (Vulkan on Metal
through MoltenVK, SDL3), see "Run it on macOS". The macOS build of this branch is tested, and the
Linux build is run to the title screen in a container.

This repository contains **no game code and no game assets**. It holds tooling, configuration and
host-side glue only. You must supply your own legally acquired copy of the disc.

## Run it on Windows

You supply the game: the USA Xbox release, as a disc image or as the files from one.

1. Download `Urbz.zip` from [Releases](https://github.com/abilliontokens/urbz-recomp/releases/latest)
   and unzip it anywhere.
2. Put your disc image in the `assets` folder beside `Urbz.exe`, so you have
   `Urbz.exe` and `assets\<anything>.iso`. A whole-disc dump or a plain xiso both work, and so do
   extracted files (`default.xbe` with its `DATA` and `movies` folders beside it).
3. Run `Urbz.exe`. The launcher opens: choose a preset or change a setting, then press **PLAY**. The
   game mounts the image as the console's `D:` and boots.

You need Windows 10/11 x64 and a Direct3D 12 GPU. Play it with a controller (Xbox, PlayStation and
Switch pads all work, through SDL) or with the keyboard and mouse - see **Controls** below. The first
run writes `settings.toml`, `logs\` and `hdd\` (where saves go) beside the exe. In game, **F1** opens
settings (display mode, resolution, aspect ratio, ultrawide, vsync, frame cap, HDR, render scale,
anisotropic filtering, the modern HUD) and the game's own console cheats, which are off until ticked
and never saved, and **F2** the frame-time graph.

To start straight into the game, turn on **Skip the launcher** on the Launcher page of the launcher
(`skip_launcher` in `settings.toml`). Hold Shift, or Back on a controller, while the game starts to
see the launcher again.

## Run it on Linux

Same deal: you supply the game.

1. Download `Urbz-linux-x64.tar.zst` from
   [Releases](https://github.com/abilliontokens/urbz-recomp/releases/latest) and unpack it
   (`tar --zstd -xf Urbz-linux-x64.tar.zst`).
2. Put your disc image in the `assets` folder beside `Urbz`, exactly as on Windows.
3. Run `./Urbz` and press **PLAY** in the launcher. The first PLAY translates and compiles the
   game's code from your disc with the `clang` in the `compiler` folder, and the launcher shows the
   progress. That happens once.

You need an x86-64 machine with Ubuntu 22.04, Debian 12 or a newer distribution (glibc 2.35 and the
libstdc++ of GCC 12 or newer), a Vulkan 1.3 driver and the Vulkan loader (`vulkan-icd-loader`,
`libvulkan1`); SPIRV-Tools travels in `lib/` beside the binary, and glslang, SDL3 and Dear ImGui are
linked in.
Wayland and X11 both work - the window goes through SDL3. F1 and F2 are the same panels as on
Windows, with one honest difference: **HDR is Windows-only**, and the F1 panel has no HDR rows
here. Everything else - display mode, resolution, aspect ratio,
ultrawide, vsync, frame cap, render scale, anisotropic filtering, the modern HUD, the cheats - is
the same, and `settings.toml`, `logs/`, `hdd/` and `shadercache/` land beside the binary as usual.

HDR is a Windows-only path. It is off by default, and off the picture is exactly what it always was. Auto uses HDR when the
display the window is on has it turned on in Windows, and On asks for it whatever the display reports;
the panel says underneath whether HDR is really on and, if not, why. Paper white is how bright the
game's white is drawn, 100-400 nits. Peak brightness is the most any highlight may reach, and left at
its default it takes the display's own maximum. The game itself is drawn in 8-bit SDR, so HDR does not
add detail: it puts that picture on an HDR display at a sensible brightness instead of washed out.

Any frame rate runs the game at its real speed, including uncapped on a high-refresh display. The
engine quantised its frame step to whole 60ths of a second, which made it run 2.4x fast at 144 fps;
the host replaces that quantiser with the time that really passed (`src/game/hooks.cpp`, measured at
1.000 game seconds per real second at 60, 144 and unlimited).

The city districts hold 60 fps at every camera distance, where they used to fall to 43 fps zoomed
out; uncapped, the same scenes run 183-278 fps. The engine has no level of detail and submits every
visible object as its own draw call, so zooming out simply submits more - the host side of that was
made cheap rather than the view restricted. The Vulkan renderer keeps the shaders it
compiled and its pipeline cache in `shadercache\` beside the exe (julian-perge/XboxXBERecomp#27), so
a second start does not compile them again. The Direct3D 12 renderer compiles each shader when a
draw first needs it and keeps it in memory only, so it compiles them again at each start. The
measured before/after, the 2x2 against the compiler flag and the verification are in `docs/status.md`.

Diagnostics: `XBE_PERF=1` logs frame timing, `XBE_CAPTURE_DIR=<folder>` enables the F3 frame
capture (its `frame.txt` also lists each texture it dumps as `tex_<address>.bmp` as guest memory
held it: how many of its levels are all zero and how it begins, so a black dump tells a texture the
game left zero from one decoded wrong), `XBE_CAPTURE_PROBE=<x>,<y>` (fractions of the picture, e.g.
`0.85,0.45`) makes that capture name every clear and draw that changed the pixel there or reached
it, `XBE_D3D12_DEBUG=1` the Direct3D 12 debug layer (Windows), and `XBE_BIND_SCALE`/`XBE_BIND_LOG`
tune and trace the input binding scale. `XBE_MUTE=1` starts the game with audio silenced.
`XBE_NO_SHADER_CACHE=1` keeps the Vulkan renderer from reading or writing `shadercache/`.
`XBE_STATE_VERIFY=1` logs any draw state that changed without being marked for the render thread,
and `XBE_NO_STATE_DIRTY=1` compares all of it on every draw instead of the marked part.
`XBE_NO_DRAW_REUSE=1` makes the Vulkan and Direct3D 12 renderers set all the state of every draw
again, as before a draw reused what the last one set. The
`URBZ_*` environment variables (`URBZ_NO_STEP`, `URBZ_NO_ZOOM`, `URBZ_NO_REPEAT`, `URBZ_NO_UIGATE`,
`URBZ_NO_IDLECAM`, `URBZ_NO_BINDINGS`, `URBZ_NO_SHOTCAM`, `URBZ_AUTOSTART`, `URBZ_STEP`, set in
`src/game/hooks.cpp` and `src/common/game_info.cpp`) disable individual frame-rate and input fixes
for testing.

If it says the game is missing, the `assets` folder has no image or extracted `default.xbe` in it.
The exe only runs the XBE it was recompiled from - SHA-1 `5712b6a3...`, USA retail; any other build
is offered as a warning you have to confirm, and will not run properly if you take it.

## Run it on macOS

`./release.sh macos` packs `Urbz-macos-arm64.zip`, which holds the executable and a `compiler`
folder and none of the game's translated code. Its `READ_ME_FIRST.txt` has the steps: install
`vulkan-loader` and `molten-vk` from Homebrew, clear the download flag with `xattr`, and put the
game in `assets`. The first PLAY in the launcher then translates and compiles the game's code from
your disc with Apple's Command Line Tools into `Urbz.dylib`, and the launcher shows the progress.
`tools/check_macos.sh` starts the game without the launcher (`XBE_SKIP_LAUNCHER=1`), where the first
start builds the library behind a progress window.

To build it from source on an Apple Silicon Mac:

1. Install the tools: the Xcode command line tools, and
   `brew install cmake ninja vulkan-loader vulkan-headers molten-vk`.
2. Put `default.xbe`, `DATA` and `movies` from your disc in `assets/`
   (`python3 tools/xiso_extract.py extract "<your>.iso" assets`).
3. Run `./build.sh`. It takes the `macos-release` preset and builds a Mach-O arm64 `Urbz`
   into `out/build/macos-release`, with the game's translated code as `Urbz.dylib` beside it.
4. Start the game with `./out/build/macos-release/Urbz`.

The build is native arm64. It uses no Wine, no Rosetta and no virtual machine.

`tools/check_macos.sh` proves these things on the machine it runs on. `build`: `./build.sh`
exits 0 and the binary was made from your XBE, holds no `sub_` symbol of the translated code,
loads no library from Homebrew and is built for macOS 12. `scene`: the game boots, is walked
with scripted pad pulses from the boot movies into the Create-an-Urb room, and the frame there
is a lit 3D scene. `pad`: START from a virtual SDL gamepad opens the main menu. `display`: in
the Create-an-Urb room the aspect ratio, ultrawide and resolution rows of the F1 panel are
changed, and after each change the picture in the window has the place and size that the settings
give it. The panel has no HDR row, and Save writes the rows to `settings.toml`. `firststart`:
the executable with the `compiler` folder and no library builds the library behind its progress
window, starts on A from the gamepad, reaches the Create-an-Urb room, and builds nothing on the
second start. `interrupt`: a quit and a kill in the middle of that build each keep the compiled
files, and the next start carries on. A `default.xbe` of another release makes the game ask and
build nothing. `tools`: with the Mac's compiler hidden from it, the game asks macOS for the
Command Line Tools, waits in its window, and builds once they are there. `package`: the zip of
`./release.sh macos` holds no game files and no game code. Unpacked, it names the `xattr`
command while macOS still marks it as a download. Without the mark it opens its launcher, builds
the game code after PLAY, reaches the Create-an-Urb room, and builds nothing on the second PLAY.

Measured on an M2 Pro with macOS 27.2: in the menus a capture of every 120th frame arrived every
2.0 s, which is 60 frames per second. In the Create-an-Urb room (585 draws per frame) a capture
of every 60th frame arrived every 1.05 to 1.1 s, and writing a capture takes part of that time.

This branch sits on the SDK branch `main` of julian-perge/XboxXBERecomp, which is TGP482's current `main` plus the
macOS and Linux platform code. Compared with the `master` branch of this repository:

- The F1 panel has the Aspect ratio and Ultrawide rows, and on Windows the HDR, Paper white and Peak
  brightness rows. `settings.toml` has the `aspect_ratio`, `ultrawide`, `hdr`, `hdr_paper_white`
  and `hdr_peak` keys (julian-perge/XboxXBERecomp#26): the picture is 16:9, or 4:3 for
  `aspect_ratio = "4:3"`, with black bars where the window has another shape, and `hdr` works in the
  Direct3D 12 renderer on Windows. In borderless mode `auto` takes the shape of the display
  (julian-perge/XboxXBERecomp#54). The game has no wider view, so the Ultrawide row says that it
  changes nothing. `tools/check_windows.sh display` checks the rows on Windows: the picture after
  each change in Vulkan, and the HDR rows in Direct3D 12, with real HDR10 output when a display runs
  in HDR.
- Point sprites are not drawn on macOS, because MoltenVK has no geometry shaders.
- Texture packs and texture dumps are off outside Windows.
- Not tested on macOS: play past the Create-an-Urb room, saving, co-op over the network, and a
  real gamepad.
- The Linux build of this branch builds its game code at first start and reaches the title screen
  in a Fedora arm64 container with a software Vulkan driver. Play on Linux is not tested. On
  Windows the native build of `build.bat` passes `tools/check_windows.sh all`.

## Controls

The game itself only ever reads an Xbox pad, so keyboard and mouse are translated into one on port 0
(`src/common/input_kbm.cpp`). A controller and the keyboard can be used at the same time; neither
takes input away from the other. Up to four controllers are picked up in the order they are plugged
in, and the keyboard is always port 1.

| Keyboard / mouse | Pad | In game |
| --- | --- | --- |
| `W` `A` `S` `D` | left stick | walk; menus that read the stick |
| arrow keys | D-pad | menu and dialog navigation |
| mouse, right button held | right stick | camera, deflected from where you pressed: rotate and zoom |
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

The camera is the right stick and nothing else: the game turns on its X axis and zooms on its Y,
which is also what moves its height and field of view - there is no separate tilt. Rotation
direction follows the game's own invert-camera-rotation option.

Keys are read only while the game window has focus, and are dropped when it loses focus, so an
alt-tabbed game does not walk on by itself. While the F1 settings panel is up it owns the keyboard
and the mouse and the game sees neither.

## Status

| Stage | State |
| --- | --- |
| Disc image read and extracted (`tools/xiso_extract.py`) | done - 44 files, see `docs/iso-extract.md` |
| XBE identified and analysed (`tools/xbe_info.py`) | done - see `docs/xbe-analysis.md` |
| XDK build matched against the SDK's signature set | done - XDK 5849, supported by `sdk/xdk/5849` |
| Toolchain (clang 23.1.3 + ninja + cmake) | done - see `docs/toolchain.md` |
| Repo scaffolded from the SDK template | done |
| `config/game.toml` written by `xbe_symbols` | done - 130 of 238 XDK functions located |
| Recompilation and native build | done - 15,942 functions, `Urbz.exe` boots and opens its window, see `docs/status.md` |
| Kernel import coverage (`tools/kernel_coverage.py`) | 123 of 124 covered, see `docs/kernel-coverage.md` |
| Remaining console-surface gaps | see `docs/gap-analysis.md` |

## The game

| Field | Value |
| --- | --- |
| Title ID | `0x45410060` (EA, serial 96) |
| Region | North America |
| XBE | `default.xbe`, 3,035,136 bytes, SHA-1 `5712b6a3e2eaaacfcae228cf6154ade499a0033c` |
| Linked | 2004-10-07 |
| XDK | 1.0.5849 (XAPILIB, XBOXKRNL, LIBCMT, D3D8, XGRAPHC, DSOUND, XMV) |
| Kernel imports | 124 ordinals |

The build is pinned to this exact XBE. A different region or revision needs its own analysis pass.

## Layout

```
assets/        your disc image and/or the files extracted from it (never committed)
config/        game.toml - the recompiler config written by xbe_symbols, then hand-corrected
docs/          analysis and bring-up notes
sdk/           XboxXBERecomp SDK checkout (recompiler, runtime, XDK HLE, D3D12 and Vulkan renderers)
src/common/    host-side code: game_info.cpp defines app::kGame, input_kbm.cpp the keyboard pad
src/game/      hooks and overrides for recompiled functions (src/game is excluded from the host glob)
tools/         xiso_extract.py (XDVDFS reader), xbe_info.py (XBE reader), env.bat (toolchain PATH)
cmake/         windows-cross.cmake - clang/lld-link toolchain for cross-building the Windows release on Linux
generated/     recompiler output (never committed)
```

`build.bat` / `release.bat` build and package on Windows; `build.sh` / `release.sh` do the same on
Linux and in the MSYS2 UCRT64 shell on Windows, and `release.sh` also packs a cross-built Windows
release when one is there.

## Build it from source

1. Put your disc image in the repository root, or `default.xbe` plus its `DATA` and `movies`
   folders in `assets/`.
2. Extract it:
   ```
   python tools/xiso_extract.py info    "<your>.iso"
   python tools/xiso_extract.py extract "<your>.iso" assets
   ```
3. Check that the XBE is the one this configuration targets:
   ```
   python tools/xbe_info.py assets/default.xbe --json build/xbe_info.json --markdown docs/xbe-analysis.md
   ```
   The SHA-1 must match the table above.
4. Install the toolchain and build.

   Windows:
   ```
   tools\env.bat
   build.bat
   ```
   `build.bat` configures the `release` preset, builds `xbe_symbols`, writes `config/game.toml`
   from the XBE and the SDK's XDK 5849 signatures, then recompiles the XBE and builds `Urbz.exe`
   into `out/build/release`. `tools/check_windows.sh`, run from MSYS2 or Git Bash, proves the
   build on that PC: `build` tests that the exe was made from your XBE, `city vulkan` and
   `city d3d12` walk a new game through Create-an-Urb into the city and test the frame it
   presents, and `perf` reads the frame times there.

   **Windows with MinGW** (the same Direct3D 12 / XAudio2 game, built with nothing from Visual
   Studio). In the MSYS2 UCRT64 shell:
   ```
   pacman -S --needed mingw-w64-ucrt-x86_64-clang mingw-w64-ucrt-x86_64-lld \
       mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja mingw-w64-ucrt-x86_64-7zip
   ./build.sh
   ```
   In that shell `build.sh` takes the `mingw-release` preset and builds `Urbz.exe` into
   `out/build/mingw-release` with the clang, `ld.lld` and `llvm-dlltool` of MSYS2. The exe links
   the C++ runtime statically and imports only DLLs of Windows. `./release.sh mingw` packs
   `Urbz-win64-mingw.zip`: the exe, the DXC DLLs, the README, `THIRD_PARTY.txt`, an empty
   `assets/` folder and the `compiler` folder, without `Urbz.dll`. The compiler folder holds
   `clang.exe` and `ld.lld.exe` of MSYS2 and the MSYS2 DLLs that they load (about 220 MB unpacked,
   most of it libLLVM), and the first start builds the game code with them. The zip needs no
   Visual C++ redistributable. Its first start takes longer than the one of the `windows-cross`
   zip, and the game runs at the same speed (the numbers are on julian-perge/urbz-recomp#11).

   Linux (clang, cmake, ninja, the Vulkan headers and loader, glslang, zlib):
   ```
   ./build.sh
   ```
   Same three steps against the `linux-release` preset, into `out/build/linux-release/Urbz`,
   with the game's translated code as `Urbz.so` beside it.

   macOS (Apple Silicon): `./build.sh` takes the `macos-release` preset, see "Run it on macOS".

   The first build is long either way: it compiles one C++ function per guest function. The
   recompiler's output is platform-neutral, so `generated/` is shared between the two targets.

5. Package a release with `release.bat` (Windows), `./release.sh` (Linux), `./release.sh mingw`
   (the MSYS2 UCRT64 shell) or `./release.sh macos`.
   No package holds the translated code. Each carries the `compiler` folder, and the first start
   builds the code from the player's disc: with `clang` and `ld.lld` of LLVM's release on Windows
   and Linux, and with Apple's Command Line Tools on macOS.

   The Windows release can also be cross-built from Linux: install
   [xwin](https://github.com/Jake-Shadle/xwin) and splat an MSVC/Windows SDK cache, then
   ```
   cmake --preset windows-cross && cmake --build --preset windows-cross
   ./release.sh windows
   ```
   The build lands in `out/build/windows-cross`, and `./release.sh windows` packs it into
   `Urbz.zip` with the same files as the zip of `release.bat`. `docs/toolchain.md` has the
   tools it needs and a container image for them.

6. Publish a release of this fork with
   `uv run tools/release/release.py publish <tag> --windows-zip <zip>`, e.g. `v0.6.0-jp.1`, on a
   Mac. `tools/release/README.md` has the steps. The zip comes from `release.bat` on a Windows
   PC, or from `./release.sh windows` on Linux after a build of the `windows-cross` preset. The
   script runs `tools/check_macos.sh all`, packs the macOS zip, and builds and packs the Linux
   tarball in an amd64 container on the podman machine
   (`tools/release/Containerfile.linux`). With `--no-macos`, the script runs on a Linux x64
   machine instead: it leaves the macOS zip out and builds the Windows zip and the Linux tarball
   there. `--mingw-zip <zip>` adds the zip of `./release.sh mingw` as one more package. No package
   carries translated game code. The script
   checks each package against the lists in `tools/release/` (file list, the XBE SHA-1 in the
   executable, the libraries it loads, no game files), and checks that the macOS and Linux
   executables hold no `sub_` symbol and are below 16 MB. It also checks that no ELF file of the
   Linux tarball asks for a newer glibc or libstdc++ than Ubuntu 22.04 has. Then it tags, pushes
   the tag and
   publishes a GitHub release with the three packages and `SHA256SUMS.txt`. `--dry-run` prints the
   git and gh commands of that last step instead of running them, `package` in place of `publish`
   stops after the checks, and `--record` writes the lists from new packages for review.

## Working on the port

- Never edit anything in `generated/`; it is rewritten on every recompile.
- Behaviour changes go in `src/game/` as `X86_FUNC(sub_XXXXXXXX)` overrides (call
  `__imp__sub_XXXXXXXX` for the original) or as `[[hook]]` entries in `config/game.toml`.
- Analysis mistakes are corrected in `config/game.toml` with `[[function]]`, `[[switch]]` and
  `[xbe] data_ranges`.
- `python sdk/tools/symbols/xbe2pe.py config/game.toml game.exe` writes a flat PE with the
  recompiled functions as exports, for symbol work in Ghidra.

## Legal

Bring your own disc. Do not commit or distribute the XBE, the disc image, extracted assets, or
any key material. `assets/`, `generated/`, `*.iso` and `out/` are ignored by git for that reason.
The SDK is MIT licensed; see `sdk/LICENSE` and `sdk/THIRD_PARTY.txt`.
