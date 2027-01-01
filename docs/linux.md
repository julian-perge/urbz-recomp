# Linux

## What you need

Start with the [system requirements](../README.md#what-your-computer-needs). On Linux you also need
the following items.

- A Vulkan driver and the Vulkan loader.
- `zstd` to unpack the tarball without RecompLauncher. Run `tar --zstd -xf` with the name of the
  file that you downloaded.
- Your own disc image of the game.

The build is native: Vulkan and SDL3, no Wine. Wayland and X11 both go through SDL3.

## The package

The Linux file of the
[latest release](https://github.com/julian-perge/urbz-recomp/releases/latest) unpacks to the
folder `Urbz-linux-x64`. From v0.6.0-jp.3 on, its name is `Urbz-<version>-linux-x64.tar.zst`. In
v0.6.0-jp.2 it is `Urbz-linux-x64.tar.zst`. The folder of v0.6.0-jp.3 and newer contains these
files.

- `Urbz`, the game without its translated code
- `assets/`, the folder for your disc image or the extracted disc files
- `compiler/`, with `clang` and `ld.lld` of LLVM's Linux release. The setup in RecompLauncher, or
  the first PLAY without it, translates the game's code from your disc and compiles it with them
- `lib/`, with the SPIRV-Tools libraries that the shader compiler of the game loads
- `recomplauncher.json`, which tells RecompLauncher how to set the game up
- `README.md` and `THIRD_PARTY.txt`

## The glibc floor

The floor comes from the `compiler` folder. Its `clang` and `ld.lld` ask for glibc 2.34 and
`GLIBCXX_3.4.30`, so a system with the libstdc++ of GCC 11 or older cannot build the game code.
Ubuntu 20.04, Debian 11 and Red Hat Enterprise Linux 9 are such systems. The release script
refuses a package that asks for more than the floor.
[tools/release/README.md](../tools/release/README.md#the-floor-of-the-linux-package) has the
versions that each file asks for.

## What was tested

The checks on 2026-12-25 ran on Ubuntu 26.04 with a Ryzen 9 5950X and a GTX 1650.

- RecompLauncher 0.95 Beta 2 installed test packages in Big Picture and set the game up from a full
  disc image, with controller buttons. A new game reached the apartment on 98th Ave. The player
  saved, closed the game and loaded that save again.
- On both new installs of v0.6.0-jp.2, the first start ended with code 139 after the build.
  Pressing **Play** again worked. Six fresh starts with the newer SDK all passed that point.
  The cause is unknown.

The game ran in a 1920x1080 window on a GNOME Wayland desktop. The logs do not say whether the
window used native Wayland or Xwayland.

Not tested: a real controller, the sound, an AMD or Intel card on the current SDK, a Steam Deck, and
long play sessions.

On 2026-10-19, with the SDK that the port used first, the Linux build was walked from the title into
Create-an-Urb on a PC with an AMD GPU, on Wayland and on Xwayland. That is no evidence for the renderer
of now.
