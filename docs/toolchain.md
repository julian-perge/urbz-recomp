# Toolchain

[building.md](building.md#build) says what each system needs for a build. This page has the build of the
Windows release on Linux.

## Windows target, cross-compiled from Linux

Cross-compiled on Linux with the `windows-cross` preset: `clang` and `lld-link` against Microsoft's MSVC CRT and Windows SDK as downloaded by [xwin](https://github.com/Jake-Shadle/xwin), through `cmake/windows-cross.cmake`. Observed versions on 2026-12-03 in WSL2 Ubuntu 26.04: clang 22.1.2, xwin 0.10.0, MSVC CRT 14.44.17.14, Windows SDK 10.0.26100.

```
$ cargo install xwin --locked
$ xwin --accept-license --arch x86_64 --cache-dir ~/.cache/xwin \
      splat --use-winsysroot-style --preserve-ms-arch-notation --output ~/.cache/xwin/sysroot
$ cmake --preset windows-cross && cmake --build --preset windows-cross
$ blood run recomp.main -- release pack windows
```

The build needs clang, lld, the LLVM tools, cmake, ninja, git, zstd and the C++ library of the host (`g++`). The toolchain file takes LLVM from the folder that holds `lld-link`: the first on `PATH`, else the newest `/usr/lib/llvm-<version>/bin`. `sdk/tools/windows-cross/Containerfile` is an image with all the tools and the sysroot:

```
$ podman build -t xbe-windows-cross sdk/tools/windows-cross
$ podman run --rm -v "$PWD":/work xbe-windows-cross \
      sh -c "cmake --preset windows-cross && cmake --build --preset windows-cross"
$ blood run recomp.main -- release pack windows
```

The SDK (`sdk/cmake/XbeWindowsCross.cmake`) does the parts that a Windows PC does with its own toolchain. It builds `xbe_recomp` for Linux and runs that one on the XBE, and it still builds `xbe_recomp.exe` for the compiler folder. It makes `code.lib` with `llvm-lib`. It downloads `clang.exe` and `lld-link.exe` from LLVM's Windows release (23.1.7) and the three Visual C++ runtime DLLs from a package of the Visual Studio installer, each with a pinned SHA-256. `XWIN_DIR` (environment or cache) points the toolchain at another xwin output. It must be the `/winsysroot` layout above, and it holds only the release CRT, so a Debug build of the cross preset does not link.

`release pack windows` writes `Urbz.zip` with the files of `tools/release/windows-files.txt`, on Linux and on a Windows PC. `blood run recomp.main -- release check Urbz.zip` checks it.
