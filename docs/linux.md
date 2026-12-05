# Linux

## What you need

- An x64 system with glibc 2.35 and the libstdc++ of GCC 12, or newer: Ubuntu 22.04, Debian 12
  and newer distributions.
- A Vulkan driver and the Vulkan loader.
- `zstd`, to unpack the tarball: `tar --zstd -xf Urbz-linux-x64.tar.zst`.
- Your own disc image of the game.

The build is native: Vulkan and SDL3, no Wine. Wayland and X11 both go through SDL3.

## The package

`Urbz-linux-x64.tar.zst` of release [v0.6.0-jp.2](https://github.com/julian-perge/urbz-recomp/releases/tag/v0.6.0-jp.2) unpacks to the folder
`Urbz-linux-x64`:

- `Urbz`, the game without its translated code
- `assets/`, the folder for your disc image or the extracted disc files
- `compiler/`, with `clang` and `ld.lld` of LLVM's Linux release. The first PLAY translates the
  game's code from your disc and compiles it with them
- `lib/`, with the SPIRV-Tools libraries that the shader compiler of the game loads
- `README.md` and `THIRD_PARTY.txt`

## The glibc floor

The floor comes from the `compiler` folder. Its `clang` and `ld.lld` ask for glibc 2.34 and
`GLIBCXX_3.4.30`, so a system with the libstdc++ of GCC 11 or older cannot build the game code.
Ubuntu 20.04, Debian 11 and Red Hat Enterprise Linux 9 are such systems. The release script
refuses a package that asks for more than the floor.
[tools/release/README.md](../tools/release/README.md#the-floor-of-the-linux-package) has the
versions that each file asks for.

## What was tested

On 2026-12-03, on the current SDK: the build in a Fedora arm64 container built its game code at
the first start and reached the title screen with a software Vulkan driver (llvmpipe).

Not tested on the current SDK: play, and a Linux x64 PC with a GPU.

On the old SDK base the Linux build was walked from the title into Create-an-Urb on a PC with an
AMD GPU, on Wayland and on Xwayland (2026-10-19).
[status.md](status.md#the-linux-target) is that record.
