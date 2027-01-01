# The SDK

The port is built with the XboxXBERecomp SDK. It is the `sdk` submodule: the recompiler, the
runtime, the Xbox kernel and XDK libraries, the renderers and the launcher.

## The pin

`.gitmodules` names [julian-perge/XboxXBERecomp](https://github.com/julian-perge/XboxXBERecomp),
branch `main`. `git submodule status` prints the pinned commit. To move the pin, check out the
new commit in `sdk/`, build, run the checks of [building.md](building.md#checks), and commit the
`sdk` entry. Merge such a pull request with a merge commit, so the pinned commit stays on a
branch.

## The three repositories

| Repository | What it is |
| --- | --- |
| [TGP482/XboxXBERecomp](https://github.com/TGP482/XboxXBERecomp) | The upstream SDK. It builds Windows games. |
| [julian-perge/XboxXBERecomp](https://github.com/julian-perge/XboxXBERecomp) | The fork this port uses. It is TGP482's `main` with the platform code for Linux and macOS, the launcher, the build of the game code at the first start, and the display settings (`aspect_ratio`, `ultrawide`, `hdr`). |
| [abilliontokens/XboxXBERecomp](https://github.com/abilliontokens/XboxXBERecomp) | The fork that the port used until 2026-12-02 (branch `urbz-port-fixes`). It has its own Vulkan backend. |

## What stands in for the console

The game runs its own code. Each row names a part of the console that the runtime replaces, and what
differs from a real Xbox. [deviations.md](deviations.md) has the changes to the game's own code.

| Part of the console | What stands in for it | What you can notice | The file that shows it |
| --- | --- | --- | --- |
| Graphics chip | The Direct3D functions of the game draw on Direct3D 12, Direct3D 11 or Vulkan, at the size that `render_percent` gives | The picture is sharper. The two filters that softened it for a television do nothing | `SetFlickerFilter` in `sdk/runtime/xdk/d3d8.cpp` |
| Two samples in each pixel | One sample | Edges are as rough as `render_percent` leaves them. There is no anti-aliasing setting ([XboxXBERecomp#193](https://github.com/julian-perge/XboxXBERecomp/issues/193)) | `SetMultiSampleType` in `sdk/runtime/xdk/d3d8.cpp`. The log says `multisample 1121` |
| Points | Drawn with geometry shaders, which a Mac does not have | macOS draws no points | `geometry_` in `sdk/runtime/gpu/vulkan.cpp` |
| The shape of the picture | The game is told that the television is wide, but not for `aspect_ratio = "4:3"`, and not for `auto` on an output narrower than 3:2 | 16:9 or 4:3, with black bars where the window has another shape. The game draws no wider view, so `ultrawide` changes nothing | `Widescreen` and `HostAspect` in `sdk/runtime/app/settings.cpp` |
| The signal at the end of each picture | It comes 60 times a second, at every frame limit and on every display | Code that waits for it does not run faster with more frames | `VerticalBlank` in `sdk/runtime/xdk/d3d8.cpp` |
| Movies | The game's own decoder, recompiled. The SDK has none for XMV | Nothing | `code_sections` in `config/game.toml` |
| Sound chip | A mixer in software. Stereo or mono, and 5.1 on Windows only | Nothing known. The SDK ignores a start time of a sound, and it holds a sound with the flag 4 until `IDirectSound_SynchPlayback`. The three calls of this game (`0x1E7109`, `0x1E711F`, `0x1E71B5`) give the time 0 and no flag 4. The effects image of this game has one effect, the crosstalk, and the mixer plays it: the log says `dsound: effects image, reverb 3, effects 0 crosstalk` | `PlayEx` in `sdk/runtime/xdk/dsound.cpp`, `sdk/runtime/xdk/dsp_image.cpp`, `sdk/runtime/audio/sdl_audio.cpp` |
| Processor | Each thread of the game is a thread of the computer. The game measures time with a counter of 733 MHz, as on the console | Threads really run at the same time. On the console one processor shared them, so a fault in their order can show here only | `x86_rdtsc` in `sdk/runtime/cpu/dispatch.cpp` |
| Controllers | SDL gamepads at the ports 1 to 4 | A new controller reaches the game with a short delay: SDL must report it first, and the runtime looks for a change, waits 250 ms and looks again. A, B, X, Y, black and white are pressed or not, without a pressure between. This game does not ask for the pressure ([input-and-draw-path.md](input-and-draw-path.md#from-the-controller-to-the-game)) | `UpdatePorts` in `sdk/runtime/xdk/xapi.cpp`, `Read` in `sdk/runtime/core/input.cpp` |
| Memory units | None | The game saves only to the hard disk | `XInputOpen` in `sdk/runtime/xdk/xapi.cpp` |
| Hard disk | The folder `hdd` ([settings.md](settings.md#where-the-files-are)) | The game always sees 8 GB free of 16 GB, also on a full disk | `NtQueryVolumeInformationFile` in `sdk/runtime/kernel/files.cpp` |
| The key that signs saves | Zeros, the same on each computer | A save of this port loads on another computer. Nobody has tried one of a real Xbox. Bustin' Out refuses such a save until it is signed again ([XboxXBERecomp#131](https://github.com/julian-perge/XboxXBERecomp/issues/131)) | `XboxSignatureKey` in `sdk/runtime/kernel/xboxkrnl.cpp` |
| The settings of the console | Fixed: English, North America, NTSC with 60 Hz. What the game writes there is lost | The language follows no setting | `ExQueryNonVolatileSetting` and `ExSaveNonVolatileSetting` in `sdk/runtime/kernel/xboxkrnl.cpp` |
| Disc drive | The disc image or a folder. The runtime answers that the disc is genuine | Loading takes the time of your disk | `sdk/runtime/kernel/disc.cpp`, `ScsiPassThrough` in `sdk/runtime/kernel/files.cpp` |
| Dashboard | None | A call that goes back to the dashboard is refused, and one that restarts the console ends the program | `XLaunchNewImageA` in `sdk/runtime/xdk/xapi.cpp`, `HalReturnToFirmware` in `sdk/runtime/kernel/xboxkrnl.cpp` |
| Network | The XBE has no network library, and the names in the config are 0 | The setting `join_ip` changes nothing in this game | `config/game.toml` |
| Kernel | All 124 functions that the game imports, by `blood run recomp.main -- xbe kernel assets/default.xbe` | Nothing | `sdk/runtime/kernel` |

Nobody has compared the sound or the picture with a real Xbox side by side.

## What the SDK adds

- The launcher opens before the game. A game turns it on with `GameInfo::launcher`. The SDK's
  README (`sdk/README.md`, section Launcher) says how a game adds settings, presets and a skin.
- No package holds the game's translated code. The first start builds it from the player's disc
  with the compiler in the package. On Windows and Linux it is in `compiler/` beside the program.
  On macOS it is inside the app in `Contents/Resources/compiler/`.
- Texture packs, texture dumps and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- A frame capture writes `final.bmp` and `frame.txt` into a folder that has the date and the second as its
  name. `XBE_CAPTURE_EVERY=<n>` captures every nth frame, and none while the capture folder holds a file named
  `pause`. Two captures in one second share a folder, and the later one overwrites the files of the earlier one.
  [building.md](building.md#test-switches) lists the switches.

## Names of the game's functions

`config/game.toml` names the XDK functions of the XBE. `xbe_symbols` of the SDK wrote it, and
it was corrected by hand, with a comment at each such line. The game's own functions have their addresses
as names (`sub_XXXXXXXX` in `src/game/`). The comments in `src/game/` and
[input-and-draw-path.md](input-and-draw-path.md) say what the hooked ones do. The XBE has no names of
C++ classes: a search for `?AV` finds nothing.

110 names have the address 0. 41 are functions for Bink movies and the network, which this XBE does not
have. Seven are `crt_atan`, `crt_cos`, `crt_log`, `crt_log10`, `crt_sin`, `crt_sqrt` and `crt_tan`: the C
library in this XBE has no such bodies, because the compiler wrote the instructions into the game's code.
The scan did not find the others. The game runs its own copy of such a function when it has one, and
`sdk/docs/faults.md` says how to find a name that is missing.
