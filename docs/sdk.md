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
| [abilliontokens/XboxXBERecomp](https://github.com/abilliontokens/XboxXBERecomp) | The fork that the port used first (branch `urbz-port-fixes`). It has its own Vulkan backend. The port does not use it now. |

## History

- 2026-10-14 to 2026-10-19: the port is made on the abilliontokens fork. The research write-ups
  in `docs/` are from that time, and each one says so at its top.
- 2026-12-02: the port moves to TGP482's `main` with the Linux and macOS platform code
  (commit `2be7fa2`).
- 2026-12-04: the submodule follows `main` of the julian-perge fork (commit `fcab1bc`).

## What changed with the move

- `settings.toml` has the `aspect_ratio`, `ultrawide`, `hdr`, `hdr_paper_white` and `hdr_peak`
  keys again ([XboxXBERecomp#26](https://github.com/julian-perge/XboxXBERecomp/issues/26)), and
  the F1 panel has the aspect ratio and ultrawide rows again. The picture is 16:9, or 4:3 for
  `aspect_ratio = "4:3"`, with black bars where the window has another shape. `hdr` works in the
  Direct3D 12 renderer on Windows.
- The game draws no view wider than 16:9, so the ultrawide row changes nothing yet
  ([#20](https://github.com/julian-perge/urbz-recomp/issues/20)).
- Frame captures use `XBE_CAPTURE_EVERY=<n>` and write one folder for each frame (`final.bmp`,
  `frame.txt`). `XBE_CAPTURE_PROBE` does not exist. [building.md](building.md#test-switches)
  lists the switches of the current SDK.
- No package holds the game's translated code. The first start builds it from the player's disc
  with the compiler in the package. On Windows and Linux it is in `compiler/` beside the program.
  On macOS it is inside the app in `Contents/Resources/compiler/`.
- The launcher opens before the game. A game turns it on with `GameInfo::launcher`. The SDK's
  README (`sdk/README.md`, section Launcher) says how a game adds settings, presets and a skin.
- Point sprites are not drawn on macOS. Texture packs and texture dumps are off outside Windows.
- The SDK has no `sdk/harness` now.
- `tools/kernel_coverage.py` counts all 124 kernel imports of the game as covered by the current
  SDK, and 270 exports in all. [kernel-coverage.md](kernel-coverage.md) is the count on the old
  base (124 of 124, 269 exports).

## Names of the game's functions

`config/game.toml` names the XDK functions of the XBE. `xbe_symbols` of the SDK wrote it, and
it was corrected by hand. The game's own functions have their addresses as names
(`sub_XXXXXXXX` in `src/game/`). [input-and-draw-path.md](input-and-draw-path.md) and
[status.md](status.md) say what the hooked ones do.
