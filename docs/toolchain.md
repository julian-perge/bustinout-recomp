# Toolchain

What the builds of [building.md](building.md#build) use, and how to build the Windows release on Linux.

## macOS target

Apple clang of the Xcode command line tools, ninja, and CMake 3.28 or newer. CMake builds SDL3, glslang and
SPIRV-Tools from source and links them statically, so the executable loads no library from Homebrew. A build
on 2026-12-02 had Apple clang 21.0.0, CMake 4.5.1, ninja 1.13.2 and MoltenVK 1.4.2.

The presets for macOS set `-ffp-contract=off`. On arm64, clang otherwise joins a multiply and an add into one
instruction that rounds once. The recompiled code must round after each step, as an x86 processor does.

From v0.1.0-jp.4 on, the app of a release holds its own clang and `ld64.lld`, so the player's Mac needs no
developer tools. [tools/release/README.md](../tools/release/README.md) says how they are built.

## Windows target

Natively: the clang of Visual Studio, else a `clang++` on `PATH` for `x86_64-pc-windows-msvc`, in the environment of Visual Studio (`VsDevCmd.bat`), D3D12 and XAudio2, built with `build.bat` from the repository root.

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

`release pack windows` writes `SimsBustinOut.zip` with the files of `tools/release/windows-files.txt`, on Linux and on a Windows PC. `blood run recomp.main -- release check SimsBustinOut.zip` checks it.
