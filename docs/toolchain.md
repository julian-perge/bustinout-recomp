# Toolchain

> **History.** The sections "Linux host", "Linux target" and "Headless harness" are from 2026-10-19, when the
> port ran on the abilliontokens/XboxXBERecomp SDK. They can be wrong for the current SDK, which has no
> `sdk/harness`. The macOS and Windows sections describe the current SDK. [sdk.md](sdk.md) has the differences.

## Linux host (this machine)

Observed versions, commands shown:

```
$ clang --version
clang version 23.1.3
Target: x86_64-pc-linux-gnu
Thread model: posix
InstalledDir: /usr/bin

$ cmake --version
cmake version 4.4.4

$ ninja --version
1.13.2

$ python3 --version
Python 3.14.8

$ pkg-config --modversion sdl3
3.4.18

$ glslangValidator --version
Glslang Version: 11:16.6.0
ESSL Version: OpenGL ES GLSL 3.20 glslang Khronos. 16.6.0
GLSL Version: 4.60 glslang Khronos. 16.6.0

$ ls /opt/dxc/lib
libdxcompiler.so
libdxil.so
```

`vulkaninfo --summary` needs the desktop session's X authority; the agent shell does not inherit it. With it set it runs:

```
$ XAUTHORITY=/run/user/1000/xauth_LSSKQF vulkaninfo --summary
Vulkan Instance Version: 1.4.363
Instance Extensions: count = 26   (incl. VK_KHR_wayland_surface, VK_KHR_xcb_surface,
                                   VK_KHR_xlib_surface, VK_EXT_headless_surface)
```

The session is KDE Plasma on Wayland (`kwin_wayland --socket wayland-1`, Xwayland on `:0`), so a native
Linux build can present either through `VK_KHR_wayland_surface` (`WAYLAND_DISPLAY=wayland-1`) or through
Xwayland with `XAUTHORITY=/run/user/1000/xauth_LSSKQF`. The GPU is an AMD `Cyan Skillfish [BC-250]` at
`01:00.0` (`lspci`) on the RADV ICD (`/usr/share/vulkan/icd.d/radeon_icd.json`).

## macOS host

Observed versions on the machine that ran `tools/check_macos.sh` (Apple M2 Pro), commands shown:

```
$ sw_vers
ProductName: macOS  ProductVersion: 27.2.1  BuildVersion: 26B131

$ clang --version
Apple clang version 21.0.0 (clang-2100.4.1.1)
Target: arm64-apple-darwin27.2.0

$ cmake --version
cmake version 4.5.1

$ ninja --version
1.13.2

$ brew list --versions vulkan-loader vulkan-headers molten-vk
molten-vk 1.4.2
vulkan-headers 1.4.363.0
vulkan-loader 1.4.363.0
```

clang is the one of the Xcode command line tools (`/usr/bin/clang`). SDL3 3.4.16 and glslang 16.7.0 are
downloaded and built as static libraries by CMake, so the executable loads no library from Homebrew. DirectX
Shader Compiler is not used on macOS. From v0.1.0-jp.4 on, the app of a release
holds its own clang and ld64.lld, so the player's Mac needs no developer tools.
[tools/release/README.md](../tools/release/README.md) says how they are built.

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

An earlier cross build, of the SDK that linked the game code into the exe, ran under Wine 11.20 on a Linux box (`wine`, default prefix, Wine's own `d3dcompiler_47`, which is vkd3d-shader): left alone it plays both intro movies with sound through XAudio2, and with the synthetic pad from `SIMSBO_AUTOSTART=1` it walks the menus into Create-a-Sim with the 3-D Sim drawn. Wine's D3D12 is vkd3d over Vulkan, not Microsoft's runtime, so this proves the build and that the Win32/D3D12/XAudio2 code paths execute, not that Windows draws them correctly.

## Linux target

Built with `./build.sh` from the repository root: clang + ninja, Vulkan rendering, SDL3 for windowing/input, DXC from `/opt/dxc` (`libdxcompiler.so`, `libdxil.so`) with `glslangValidator` as fallback for SPIR-V compilation.

## macOS target

Built with `./build.sh` from the repository root, which takes the `macos-release` preset on macOS: Apple clang +
ninja, native arm64, Vulkan through the Homebrew loader and MoltenVK (Metal), SDL3 for the window, input and audio.
Shaders go from HLSL to SPIR-V through glslang's HLSL front end (`libglslang`, linked). The presets add
`-ffp-contract=off`, because clang on arm64 otherwise joins a multiply and an add into one fused instruction, and
the recompiled x87 and SSE code must round after each step as x86 does. With the media-check hook of
`src/game/hooks.cpp` and the two performance changes below, the game window shows the Maxis logo, the title, the
menus and a loaded household, and the household holds 60.0 fps at the 60 fps cap.

Three things differ from the Linux build, all inside `__APPLE__` or `APPLE` switches of the SDK:

- Guest memory comes from `shm_open`, and commit and decommit work on the 16 KB pages of the host.
- The window thread alone pumps SDL events, because Cocoa allows that only on the main thread.
- Consecutive draws share one render pass, and a kernel signal wakes only the threads that wait for that object.
  Without these two the household ran at 12.7 fps.

## Headless harness

For GPU-less testing, `sdk/harness/build.sh` builds the harness (`null_backend.cpp`, `null_audio.cpp`, `reference_renderer.cpp`, `pad_script.cpp`) and `sdk/harness/run.sh` runs it. See `sdk/harness/README.md`.
