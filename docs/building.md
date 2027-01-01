# Build, check and release

How to build the port from source, check it and change it. The player steps are in the
[README](../README.md).

## The disc

| Field | Value |
| --- | --- |
| Title ID | `0x45410060` (EA, serial 96) |
| Region | North America |
| XBE | `default.xbe`, 3,035,136 bytes, SHA-1 `5712b6a3e2eaaacfcae228cf6154ade499a0033c` |
| Linked | 2004-10-07 |
| XDK | 5849 (XAPILIB, XBOXKRNL, LIBCMT, D3D8, XGRAPHC, DSOUND, XMV) |
| Kernel imports | 124 |
| Files | 44, with 1,594,049,853 bytes |

`config/game.toml` is written for this XBE, and the check scripts expect its SHA-1. Another
region or revision needs its own analysis. The build hashes the XBE that it finds in `assets/`.
The launcher asks before it starts an XBE that the build does not know, and that XBE will most
likely crash.

## Build

You supply the game: the USA Xbox release, in one of two shapes:

- the whole disc image (`.iso`) on its own in `assets/`, or
- the extracted files in `assets/`: `default.xbe` with its `DATA` and `movies` folders.

The build itself needs `assets/default.xbe`, to hash and recompile it. Extract all files with it: a start
without a chosen disc takes `default.xbe` in `assets/` before a disc image there, and then the game finds no
data (`FindGame` in `sdk/runtime/app/game_files.cpp`).

1. Clone with the SDK: `git clone --recurse-submodules https://github.com/julian-perge/urbz-recomp`.
2. Extract your disc image:
   ```
   blood run recomp.main -- disc info    "<your>.iso"
   blood run recomp.main -- disc extract "<your>.iso" assets
   ```
3. Check that the XBE has the SHA-1 of the table above:
   ```
   blood run recomp.main -- xbe info assets/default.xbe
   ```
4. Build for your platform.

The first build is long: it compiles one C++ function for each function of the game (15,942 of
them, `generated/game/x86_recomp_stats.txt`). `config/game.toml` is committed for this XBE, so
the build does not write it again.

`build.sh` and `build.bat` only name the game. `build.sh` and `build.bat` of the SDK do the work, so
a clone without the submodule `sdk` does not build. The build needs no
[Blood](https://github.com/anomalyco/blood), but the tools and the checks need Blood 0.0.28 on `PATH`.
The build scripts write the compiler to `built_with.txt` in the build folder, and build everything again when
that file is missing or names another compiler.

### Windows

Direct3D 12, Direct3D 11 and Vulkan, with XAudio2. On a Windows PC with Visual Studio (the C++
workload and "C++ CMake tools for Windows"):

```
.\build.bat
```

`build.bat` takes the clang of Visual Studio, else the first `clang++` on `PATH` for `x86_64-pc-windows-msvc`.
It names the compiler, or offers to install one, configures the `release` preset, then recompiles the XBE and builds `Urbz.exe` into
`out/build/release`. `blood run recomp.main -- release pack windows` packs that exe with the README, the
SDK's `THIRD_PARTY.txt`, the `compiler` folder and an empty `assets/` folder into `Urbz.zip`.

The release zip is built on Linux with the `windows-cross` preset (clang and xwin).
[toolchain.md](toolchain.md#windows-target-cross-compiled-from-linux) has the commands.

After the build, `build.bat` asks "Play now?" when its input is a console and `CI` is not set. No answer in
10 minutes counts as no.

### Windows with MinGW

The same game, built with nothing from Visual Studio. In the MSYS2 UCRT64 shell:

```
pacman -S --needed mingw-w64-ucrt-x86_64-clang mingw-w64-ucrt-x86_64-lld \
    mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja mingw-w64-ucrt-x86_64-7zip
./build.sh
```

In that shell `build.sh` takes the `mingw-release` preset and builds `Urbz.exe` into
`out/build/mingw-release` with the clang, `ld.lld` and `llvm-dlltool` of MSYS2. The exe links
the C++ runtime statically and imports only DLLs of Windows. `blood run recomp.main -- release pack mingw`
packs `Urbz-win64-mingw.zip`: the exe, the DXC DLLs, the README, `THIRD_PARTY.txt`, an empty
`assets/` folder and the `compiler` folder, without `Urbz.dll`. The compiler folder holds
`clang.exe` and `ld.lld.exe` of MSYS2 and the MSYS2 DLLs that they load (about 220 MB unpacked,
most of it libLLVM), and the first start builds the game code with them. The zip needs no
Visual C++ redistributable. Its first start takes longer than the one of the `windows-cross`
zip, and the game runs at the same speed
([#11](https://github.com/julian-perge/urbz-recomp/issues/11) has the numbers).

### Linux

Vulkan and SDL3, no Wine:

```
./build.sh
```

`build.sh` takes the `linux-release` preset and builds `Urbz` into `out/build/linux-release`.
Pass a preset name to override it. You need clang, cmake and ninja on `PATH`, plus the Vulkan
headers and loader, glslang and zlib of your distribution. `blood run recomp.main -- release pack linux`
packs the binary with the README, the SDK's `THIRD_PARTY.txt` and an `assets/` folder that holds only
`PUT_YOUR_GAME_HERE.txt` into `Urbz-linux-x64.tar.zst`. The build also makes `Urbz.so`, the game's translated code. The
tarball leaves it out and carries the `compiler` folder, with `clang` and `ld.lld` of LLVM's
Linux release, and the first start builds the library from the player's disc.

### macOS

Apple Silicon, native arm64, Vulkan on Metal through MoltenVK, and SDL3:

```
brew install cmake ninja vulkan-loader vulkan-headers molten-vk
./build.sh
```

On macOS `build.sh` takes the `macos-release` preset and builds `Urbz` and `Urbz.dylib` into
`out/build/macos-release`. clang comes from the Xcode command line tools. Start the game with
`./out/build/macos-release/Urbz`. `blood run recomp.main -- release pack macos --tag <tag>` packs
`Urbz-<tag>-macos-arm64.zip`: the app with its own compiler and MoltenVK, without the library. The
first run builds that compiler, which takes about 10 minutes. [macos.md](macos.md) has the details.

## Checks

Each check prints PASS or FAIL lines and exits 0 only when every criterion passed. The game
checks start the game muted (`XBE_MUTE=1`) and write their evidence to `out/evidence`.

A limit stands only in [tools/game/limits.blood](../tools/game/limits.blood), with who accepted it. This
page gives the name of a limit in capitals, such as `QUIT_S`, and not its number. A check prints the number
beside each value that it measured.

Run `speed` separately on macOS, Windows or Linux. A release needs its pass on each system
([tools/release/README.md](../tools/release/README.md#one-release)). It walks a new game to the city once and sets the
seven frame rate limits in the F1 panel. At each limit it checks three clocks. The rate of the HUD
clock must stay near its rate at 60 fps (`HUD_RATE`), and the log must show one game second per real
second (`GAME_SPEED`). The sound scripts must step at the measured frame rate, or at 60 a second
above 60 fps (`SOUND_RATE`). Julian accepted this limit on 2026-12-30
([#119](https://github.com/julian-perge/urbz-recomp/issues/119)). At 60, 144 and 240 fps it also
measures the camera's zoom and turn and the repeats of the pause menu.

### recomp check

`recomp check` of the SDK runs every mode on Linux, macOS and Windows. Commit first, and start a mode in
the root of this repository with Blood 0.0.28:

```
blood run recomp.main -- check build
blood run recomp.main -- check scene
blood run recomp.main -- check speed
blood run recomp.main -- check all
```

- `build`: `./build.sh` or `build.bat` exits 0, and the program was built from the XBE in `assets/`. On
  Linux it is an x86-64 ELF executable that holds no `sub_` symbol, and its link takes no object file
  of the translated code. [The modes on macOS](#the-modes-on-macos) and
  [the modes on Windows](#the-modes-on-windows) have the rules of the other two.
- `scene`, on Linux with a desktop session: the game starts with an empty Xbox hard disk, plays its boot
  movies until one picture fills the window (`display/00-intro.png`), and then walks through the bridge to
  the Create-an-Urb room. EA GAMES and MAXIS do not fill the window, so that picture is one of the intro
  movie behind them. It must come within `INTRO_S` seconds, pass the picture rule and keep to `MOVIE_DRAWS`.
  When it does not, the check ends before the walk. Within `ROOM_DRAWS_S` seconds the room must have the draws
  of `ROOM_DRAWS` and `ROOM_DRAWS_BELOW_THE_CITY`, and its frame is a lit 3D scene (`scene.png`). The F1
  panel must open within `PANEL_S` seconds, and its picture must follow within `PANEL_PICTURE_S`. The mouse
  cursor, the icon and the exit are checked as in `scene`
  on macOS. The icon also passes when the log says that the desktop does
  not support `xdg_toplevel_icon_v1`, as GNOME on Wayland does not
  ([bustinout-recomp#191](https://github.com/julian-perge/bustinout-recomp/issues/191)).
- `speed`, on Linux with a desktop session: the measurements at the top of this section. The game must
  also keep each of the frame limits 30, 60, 120, 144 and 240 (`CAP_RATE`). `--package FOLDER` takes the
  program of an unpacked release package.
- `camera --pid N`, on Linux: measures the zoom, the turn and the pause menu of `speed` in a game that
  already runs, with `XBE_BRIDGE=1` and `XBE_VIRTUAL_PAD=<file>`, and stands in the city. `--out FILE`
  writes the numbers. `--base FILE` compares them with the numbers of a run at 60 fps. It is no part of
  `all`, and it writes no record and no line in the ledger.
- `all`: `build` and `scene` on Linux. It walks into the room at most `WALKS_ON_LINUX` times.

`check --list` prints every mode in the table of this system. On Linux it lacks `camera`,
which uses the rows of `speed`.

Each criterion prints a line with the measured value and its limit, such as
`PASS Urbz scene.quit_time: 0.40 s (at most 8 s)`. The last line starts with `VERDICT`. The exit code tells
what happened:

| Exit code | Meaning |
| --- | --- |
| 0 | every criterion passed, now or earlier in the ledger |
| 1 | a criterion failed, or the check stopped at the problem that it prints |
| 2 | wrong command line |
| 3 | could not be judged: a value is missing, or a compiler or another game ran during a measurement |
| 4 | nothing ran |

After a 3, remove the cause that the line names and start the mode again.

A wrong program does not start: its row fails, and the rows about the game are `could not judge`. After
a black picture of the room the visit goes on, so one run names every wrong row. After a wrong picture of
the boot movies it ends, because the walk would not show more about them.

Each run writes a new folder `out/evidence/<mode>-<date>` with the pictures, the game log `run.log` and
the measured values `record.json`. `--evidence FOLDER` or `URBZ_EVIDENCE_DIR` names another folder.
`check scene --replay FOLDER` judges such a folder again and starts no game. `URBZ_SETTINGS` adds
lines to `settings.toml`, and `URBZ_STATES` names another file of states. `check build` refuses
`URBZ_BIN`, because it judges the program that it builds.

#### The ledger of passes

A mode runs once per commit and computer. A pass goes into the ledger `passes.jsonl`, and the next start
of the mode on that commit prints the old verdict with `(from the ledger, <date>)`, ends with 0 and
starts no game. `--again "<reason>"` runs the mode anyway, and the reason goes into the ledger.

- Only a pass of a clean checkout counts, with a program that `build.sh` or `build.bat` built from that
  commit. Run `check build` before the other modes. When a pass does not count, the check says why.
- A failure and a verdict that could not be judged are not kept, so the mode runs again. After an
  earlier pass they withdraw it.
- A commit that changes only documents keeps the passes of the commit before it.

The ledger lies in one folder for each user of a computer: `~/Library/Application Support/recomp` on macOS,
`%LOCALAPPDATA%\recomp` on Windows, and `~/.local/state/recomp` on Linux (`$XDG_STATE_HOME/recomp` when that
is set). The lock `turn` beside it lets one check run at a time, for both games. A second check waits, and says once a minute which check has the turn.

### The modes on macOS

`blood run recomp.main -- check [build|scene|speed|pad|display|firststart|interrupt|update|tools|package|ab|verify|all]`.
Every mode but `build` starts the game for some minutes. The checks start the game
without the launcher (`XBE_SKIP_LAUNCHER=1`), except `package`. The first start of `firststart`
skips it with `skip_launcher = true` in `settings.toml`, so the page that asks whether to start the
game still shows after the build. `--package FOLDER` or `URBZ_BIN` takes another program, such as the one
in the app of a release.

Each walk into the Create-an-Urb room presses buttons through the game's bridge (`XBE_BRIDGE=1`) until the
game's memory holds a named state of `tools/states.toml`, or of the file that `URBZ_STATES` names. When a
state does not match, the FAIL line names it. `record.json` in the evidence folder holds the bridge calls
of each walk.

- `build`: `./build.sh` exits 0 and the binary is a Mach-O executable built from the XBE in
  `assets/`. It holds no `sub_` symbol of the translated code, loads no library from Homebrew and
  is built for the oldest macOS of `MACOS_FLOOR`.
- `scene`: the game boots and plays its boot movies until one picture fills the window, with the same
  rules as `scene` on Linux ([recomp check](#recomp-check)). Then it is walked through its bridge into the
  Create-an-Urb room, and the frame there is a lit 3D scene. The check saves it as `scene.png`.
  Then the F1 panel opens, and `panel.png` shows it with its Quit game button. The `cursor` field of
  `recomp bridge status` is false while the panel is closed, true while it is open and false after it
  closes. The log has the line `icon: title image 128x128`. Last, the panel
  command `quit` ends the game within `QUIT_S` seconds, with exit code 0 and the log line `Exit (0)`
  ([bustinout-recomp#176](https://github.com/julian-perge/bustinout-recomp/issues/176)). It does what
  the Quit button does after its question. The check does not click the button.
- `pad`: START from a virtual SDL gamepad takes the game from the title to the main menu.
- `display`: the boot movies are judged as in `scene`, here in a window of 1280x720 with the aspect ratio
  21:9. Then in the Create-an-Urb room the aspect ratio, ultrawide and resolution rows of the F1
  panel are changed, and after each change the picture in the window has the place and size that
  the settings give it. The panel has no HDR row and names `fps_cap = 1` as RecompLauncher does,
  and Save writes the rows to `settings.toml`.
- `firststart`: the executable with the `compiler` folder and no library builds the library
  behind its progress window, starts on A from the gamepad, reaches the Create-an-Urb room, and
  builds nothing on the second start.
- `interrupt`: a quit and a kill in the middle of that build each keep the compiled files, and
  the next start carries on. A `default.xbe` of another release makes the game ask and build
  nothing.
- `update`: after a first start, files of the compiler folder are changed, as when a newer
  release is unpacked over the game. The game compiles one file again for a new build of the
  executable, and every file for a changed header.
- `tools`: with Apple's developer tools and Homebrew hidden from it, the app of
  `recomp release pack macos` builds the game code with its own compiler and starts the game with its
  own MoltenVK.
- `package`: `recomp release check` accepts the zip of `recomp release pack macos`. Unpacked, the app
  opens its launcher, where a script clicks through the pages. After PLAY it builds the game code and
  reaches the Create-an-Urb room. The second PLAY builds nothing, and the signature of the app is still
  valid.
- `all`: `build`, `pad`, `display`, `firststart`, `interrupt`, `update`, `tools` and `package`. `display`
  also judges each row of `scene`, so the round walks into the room at most `WALKS_ON_MACOS` times.

Two more modes measure and are not part of `all`. `check ab --help` and `check verify --help` list their
options, and `--evidence FOLDER` names their folder.

- `ab`: a new game is walked through Create-an-Urb to the rooftop in the city. Then the code from
  before the two speed-ups of
  [XboxXBERecomp#28](https://github.com/julian-perge/XboxXBERecomp/issues/28) and the code with
  them run in turns in that one game. The evidence has a frame from before the measurement, one from
  after each turn and the game log. With `--still` the walk goes through the talk with the guitar
  player and opens the pause menu, which stops the rooftop, so both codes draw the same frames.
  The run then fails when the draw list of a later frame differs from the first, or more of its
  pixels do than `STILL_PIXELS` allows. `--draws N` fails a run whose scene is too far from N
  draws per frame (`DRAWS_FROM_REFERENCE`). The Urb stops at one of two places after the talk, and the pause menu then
  has about 725 or about 743 draws: start a run that fails on `--draws` again. A run also fails
  when the windows of one code do not agree (their medians of `state` or `draw` differ by more
  than `STEADY_MS` and `STEADY_PART`): other work on the machine was in the numbers.
- `verify`: the same walk with `XBE_STATE_VERIFY=1`. It fails when the log names a change of draw
  state that no mark covered.

### The modes on Windows

`blood run recomp.main -- check [build|city|scene|display|launcher|speed|perf|ab|firststart|all]`, from
any shell after `build.bat`. [recomp check](#recomp-check) has the exit codes, the evidence and the
ledger. A check mutes the output device of Windows while its game runs, and puts the old state back.

A failed start that compiled shaders starts once more by itself. The verdict then has the number of
shaders and the result of the second start, and the first start decides the exit code.

- `build`: `out/build/release/Urbz.exe` exists, was made from `assets/default.xbe` and has its
  game code DLL beside it.
- `city`: in Vulkan and then in Direct3D 12, the game boots, is walked
  from the boot movies through Create-an-Urb into the city, and the frame it presents on the rooftop
  where the game starts is not black. `--renderer NAME` makes one start, in `vulkan`, `d3d12` or `d3d11`.
  Up to the Create-an-Urb room the walk goes through the bridge, as on macOS, with the same
  `URBZ_STATES`. From the room to the city it uses scripted pad pulses (`URBZ_STEP`).
- `scene`: the walk of `city` up to the Create-an-Urb room, with the same `--renderer NAME`. The frame
  there must be a picture. It is not part of `all`,
  because `display` and `launcher` walk the same path.
- `display`: the walk and the frame test of `city`, in Vulkan and then in Direct3D 12, each
  followed by the display rows. The game starts in a 1280x960 window. In Vulkan the boot movies are judged
  before the walk, with the same rules as in `scene` on Linux ([recomp check](#recomp-check)). Then the city
  must fill the window, and the Aspect ratio, Ultrawide, Resolution and Display mode rows of the F1 panel are changed. After
  each change the presented picture must have the place and size that the settings give it. What
  the Ultrawide row says decides what a shape wider than 16:9 must show. Then in Direct3D 12, on a
  display that Windows runs in HDR when there is one, the HDR rows are changed: the log and the HDR
  row must follow each change, and on an HDR display the white level in the log must follow Paper
  white and Peak brightness. Save must write the rows to `settings.toml`. The Direct3D 12 start ends
  with three more checks. Windows must show the mouse cursor over the game window only while the
  panel is open. The check moves the real pointer to the middle of the window for some seconds and
  then puts it back, so do not move the mouse then. The log must have the line
  `icon: title image 128x128`, and the window must have a small and a big icon. The panel command
  `quit` must end the game as in `scene` on macOS.
- `launcher`: the game starts as a fresh unzip does, with no `settings.toml`, and opens its
  launcher. A script (`--launcher-script`) takes the disc away and chooses it again, picks each
  preset and expects the values it sets, changes the settings of the Game and the Controls page
  and the window settings, and presses PLAY on the virtual controller. The logo, the background
  and the loading picture must come from the disc, the home page must change when the disc is
  taken away, and `launcher/` must hold style sheets, fonts and their licence texts only. After
  PLAY the `settings.toml` must hold what the launcher showed, and the game is walked into the
  Create-an-Urb room.
- `speed`: the measurements at the top of this section.
- `perf --renderer NAME --label NAME`: the walk of `city`. The Urb stands on the rooftop, and the check
  reads the `perf:` lines of the log and prints their median, lowest and highest value.
- `ab --renderer NAME --label NAME`: the walk of `city`. It judges the rows of `city` for the rooftop
  frame, so a measurement round needs no `city` run. Two versions of the
  draw code then run in turns in that one game. With `--still` the walk opens the pause menu, so
  both draw the same frames. The pause lands on a frame with 728 to 865 draws, most often 741 to
  744. `--draws 743` keeps a run on another frame and also gives its medians of `state` and
  `draw` scaled to 743 draws, and it fails a run too far from 743 (`DRAWS_FROM_REFERENCE_WINDOWS_AB`).
  `--then-uncapped LABEL` then turns the frame cap and vsync off in the same game and measures
  again for LABEL, so one walk gives the numbers with and without them.
- `firststart`: the game builds its code at the first start, starts the next time without a build, and
  builds again after a changed program or a changed header, but not after a new time of the program.
  Without its compiler folder it starts only when nothing has to be built. It builds the game code
  three times.
- `all`: `build`, then `display`, then `launcher`. `city` is not part of it, because `display`
  walks to the same rooftop in both renderers and judges the same frame.

`check perf --help` and `check ab --help` list the other options. `recomp round` of the SDK runs the modes
of both games in one round.

### tools/game

`tools/game/values.blood` holds what the shared tools of the SDK must know about this game: its names,
the SHA-1 of its XBE, its modes, and each place that repeats one of these values.
`tools/game/limits.blood` holds each limit of the checks, with who accepted it and where. Start the
tools in the root of this repository with Blood 0.0.28:

- `blood run recomp.main -- facts --check` fails when a place says something else than the values.
  `--write` writes the values into the places. With the real `assets/default.xbe` it also takes the
  SHA-1 from the file itself.
- `blood run recomp.main -- pins` fails when `workspace.blood` or `package.lock` is not the copy that
  the `sdk` pin needs. After a move of the pin, copy `sdk/templates/game/workspace.blood` and
  `sdk/package.lock` to the root.
- `blood run recomp.main -- rules` fails when a commit changes or removes a limit without a new quote
  and a line `Accepted: <place>, <date>` in its message.
- `blood test` runs the tests of the tools.

### recomp docs

`blood run recomp.main -- docs` checks each link of `README.md`, `docs/` and `tools/`: the file
exists, and the heading of an `#anchor` exists. It also checks that `README.md` is ASCII, and
that [deviations.md](deviations.md) names each function that a file in `src/game` replaces. With
`--external` it also asks each outside link for its status. GitHub runs it without `--external` in
each pull request, also in one that changes only documents.

### Merge gate

A pull request merges into `master` only when `recomp-build/windows` and `recomp-build/linux` are green on its head. [build.yml](../.github/workflows/build.yml) builds both on GitHub, and it builds `master` again after each merge. A pull request that changes only documents skips the builds.

GitHub has no file of the game. The build steps come from the `sdk` submodule, and `recomp xbe stand-in` of the SDK writes a stand-in for `default.xbe` from `config` and `src`. So a green build does not show that a hook sits at the start of a function, or that `xbe_recomp` translates the real game. When you change `src/game`, `config` or the `sdk` submodule, also run the checks of your system on a computer that has the game.

`gh pr merge --auto --merge <number>` merges the pull request when both are green. Wait for it with `gh pr checks <number> --watch --fail-fast`.

## Release

`blood run recomp.main -- release publish <tag> --windows-zip <zip>` checks, packs and publishes a
release of this fork. No package carries translated game code: each executable builds it from
the player's disc at the first start. The tool checks each package against the lists in
`tools/release/` (the file list, the XBE SHA-1 in the executable, the libraries it loads, no game
files), and checks that the macOS and Linux executables hold no `sub_` symbol and are below
`EXECUTABLE_BYTES`. [tools/release/README.md](../tools/release/README.md) has the steps, the Linux glibc
floor and the MinGW zip.

## Work on the port

- Never edit anything in `generated/`. Each recompile writes it again.
- Behaviour changes go in `src/game/` as `X86_FUNC(sub_XXXXXXXX)` overrides (call
  `__imp__sub_XXXXXXXX` for the original) or as `[[hook]]` entries in `config/game.toml`.
- Analysis mistakes are corrected in `config/game.toml` with `[[function]]`, `[[switch]]` and
  `[xbe] data_ranges`.
- `blood run recomp.main -- xbe to-pe config/game.toml game.exe` writes a flat PE with the
  recompiled functions as exports, for symbol work in Ghidra.
- [sdk.md](sdk.md) says which SDK the port uses and how to move the pin.

### Test switches

Environment variables for test runs. Unset is the normal path.

| Variable | Effect |
| --- | --- |
| `XBE_MUTE=1` | no sound output |
| `XBE_SKIP_LAUNCHER=1` | starts the game without the launcher, and at once when the first-start build is done |
| `XBE_PERF=1` | `perf:` lines in the log once a second: the frame times of the render thread and the title thread, and the counts (draws, shaders and pipelines built, stand-in draws and waits for a pipeline). Also a `perf: late frame` line for each frame whose guest work and present take more than 1.5 frames of the frame cap (25 ms with no cap) |
| `XBE_BRIDGE=1` | the game listens for `recomp bridge` of the SDK, which reads its memory and holds its pad |
| `XBE_CAPTURE_DIR=<folder>` | F3 saves one frame capture into a new subfolder of the folder, named by the date and the time, such as `20261217-061102`: `final.bmp` and `frame.txt`, the list of the frame's draws. A relative path is taken from the executable's folder |
| `XBE_CAPTURE_EVERY=<n>` | captures every nth frame without a key press, until the capture folder holds a file named `pause` |
| `XBE_CAPTURE_PRESENT=1` | each capture of the Vulkan renderer also holds `present.bmp`, the picture as the window gets it, with the bars and the F1 panel |
| `XBE_VIRTUAL_PAD=<file>` | SDL attaches a virtual gamepad. The first line of the file sets its state, and the game applies it again each time its `seq=` number changes |
| `XBE_VIRTUAL_PAD2=<file>` | SDL attaches a second virtual gamepad. Set `XBE_VIRTUAL_PAD` too and use a separate file in the same format for each pad. |
| `XBE_PAD_TRACE=1` | logs each change of the XINPUT state that the game reads |
| `XBE_NO_SHADER_CACHE=1` | the Vulkan and Direct3D 12 renderers neither read nor write `shadercache/` beside the executable |
| `XBE_NO_STATE_DIRTY=1`, `XBE_NO_DRAW_REUSE=1` | each turns one speed-up of the renderer off, to measure it |
| `XBE_STATE_VERIFY=1` | logs a draw state write that the first speed-up would miss |
| `XBE_D3D12_DEBUG=1` | the Direct3D 12 debug layer |
| `XBE_DEVELOPER_DIR=<folder>` | macOS: the first-start build looks for the compiler in this folder alone |
| `XBE_LAUNCHER_SCRIPT=<file>`, `XBE_LAUNCHER_SHOTS=<folder>` | the test mode of the launcher: one command a line, and the folder for its screenshots |
| `XBE_BIND_LOG=1` | logs each handler that the game's input binding executor calls, once |
| `XBE_BIND_SCALE=<addresses>` | the guest addresses of the handlers whose stick input the host scales to the frame time (`src/game/hooks.cpp`) |
| `URBZ_STEP=<file>` | each token written to the file is one burst of presses on controller 1 (`START`, `A`, `UPx3`). The checks walk from the Create-an-Urb room to the city with it, and `check pad` skips the boot movies with it |
| `URBZ_PANEL=<file>` | each line written to the file is a command for the F1 panel. `check display` changes the rows with it, and `quit` ends the game |
| `URBZ_AUTOSTART=1` | a scripted controller that repeats Start, Up, A |
| `URBZ_NO_STEP=1` | turns the frame-step fix of `src/game/hooks.cpp` off: the game speed follows the frame rate again |
| `URBZ_NO_ZOOM=1`, `URBZ_NO_REPEAT=1`, `URBZ_NO_UIGATE=1`, `URBZ_NO_IDLECAM=1`, `URBZ_NO_BINDINGS=1`, `URBZ_NO_SHOTCAM=1` | each turns one more frame-rate fix off: the camera zoom, the menu repeat, the menu cursor, the idle camera, the stick bindings, the shot camera |
| `URBZ_NO_CONSOLE_RATE=1` | the sound scripts and fades, the interaction menu, the action queue, the camera that follows the Urb and the height of the selection cursor run once a frame again, so they run faster above 60 fps ([frame-rate.md](frame-rate.md#code-that-counts-frames-2026-12-29)) |
| `URBZ_NO_HUDHIDE=1`, `URBZ_NO_HUDREFRESH=1` | the modern HUD: the first leaves the game's own HUD drawing, the second stops the host reading the motive values |
| `URBZ_UNLOCK_DISTRICTS=1` | opens the nine districts on the subway |

The comment at each function in `src/game/hooks.cpp` says why it is there. The SDK's README (`sdk/README.md`) has
the commands of the launcher's test mode.
