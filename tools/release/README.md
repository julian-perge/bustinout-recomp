# Releases

`release.py` checks, packages and publishes a release of this fork: the macOS zip, the Linux
tarball, the Windows zip and `SHA256SUMS.txt`. `--no-macos` leaves the macOS zip out, and `--only`
makes a release of one system. Run it with no argument for its usage text, which lists every option
and every refusal.

The script needs `uv`, `git`, `gh` and `assets/default.xbe`. `package`, and a `publish` that
builds, build each package that is not given as a file. The macOS zip builds on a Mac only, and
the Windows zip on Linux only. The Linux tarball builds on a Linux x64 machine itself, and
elsewhere in a podman container. `check` runs on macOS, on Linux and in the MSYS2 UCRT64
shell of a Windows PC. On Linux and Windows it needs `llvm-objdump` to read the executables.

## One release

1. Merge the work into `master`. Check out `master` at `origin/master`, with no changes in the
   work tree.
2. Build the Windows zip on Linux or in WSL, and copy `SimsBustinOut.zip` to the Mac.
   `release.bat` on a Windows PC makes the same zip.

   ```
   cmake --preset windows-cross && cmake --build --preset windows-cross
   ./release.sh windows
   ```

3. See what the release does, with no tag and no release. This run builds and checks the three
   packages, and prints the gh commands of the last step:

   ```
   uv run tools/release/release.py publish v0.1.0-jp.2 --windows-zip SimsBustinOut.zip --dry-run
   ```

4. Publish. The packages of step 3 are in `out/dist/v0.1.0-jp.2/`, so this run builds nothing:

   ```
   uv run tools/release/release.py publish v0.1.0-jp.2
   ```

   The text of the release is `docs/release-notes.md`. `publish` pushes no tag. It makes a draft
   release of HEAD and publishes it, and GitHub makes the tag at HEAD then. With `--draft` it stops
   at the draft: the tag appears when you click **Publish release** on GitHub. A draft that you
   delete leaves no tag, so the next run can use the same tag. `publish` refuses a tag that has a
   release already, a draft too.

5. Scan the published files with VirusTotal, and send or update
   [the listing](#the-listing-on-recomplauncher):

   ```
   uv run sdk/tools/launcher/virustotal.py out/dist/v0.1.0-jp.2/*.zip out/dist/v0.1.0-jp.2/*.tar.zst
   ```

Step 3 starts the game several times for `tools/check_macos.sh all`, and it builds the Linux
tarball in an emulated amd64 container, which is the slow part. To skip the emulation, build the
tarball in the same image on a Linux x64 machine
([the commands](#on-another-linux-than-ubuntu-2204)), and pass it with
`--linux-tar SimsBustinOut-linux-x64.tar.zst`.

## A release on Linux

With `--no-macos`, `package` and `publish` run on a Linux x64 machine. They build the Linux
tarball and the Windows zip there, so that machine needs the tools of `Containerfile.linux` and of
`sdk/tools/windows-cross/Containerfile`, on Ubuntu 22.04 (see the floor below). The self-hosted
runner of the release workflow is such a machine. A release from there has no macOS zip:

```
uv run tools/release/release.py publish v0.1.0-jp.2 --no-macos --dry-run
```

The release workflow builds the two packages at the same time, in one job each, with
`--only`. A third job gives the two files to `publish`, which checks them again and builds
nothing:

```
uv run tools/release/release.py package v0.1.0-jp.2 --only linux
uv run tools/release/release.py package v0.1.0-jp.2 --only windows
uv run tools/release/release.py publish v0.1.0-jp.2 --no-macos --draft \
    --linux-tar SimsBustinOut-v0.1.0-jp.2-linux-x64.tar.zst \
    --windows-zip SimsBustinOut-v0.1.0-jp.2-windows-x64.zip
```

`--macos-zip` takes a zip that `./release.sh macos <tag>` made on a Mac after `tools/check_macos.sh all`
passed there, so a release made on Linux can carry the macOS zip too.

`publish --only linux` or `--only windows` makes a release of that one system. It holds the package
and a `SHA256SUMS.txt` for it alone.

### On another Linux than Ubuntu 22.04

Build both packages in their images with podman, and give the files to `publish`. A tarball built
outside its image can ask for a newer glibc than the floor below, and then `check` refuses it.

```
podman build --platform linux/amd64 -t localhost/recomp-release-linux:2 \
    -f tools/release/Containerfile.linux tools/release
podman run --rm -v "$PWD:$PWD" -w "$PWD" -v recomp-llvm:/root/.cache/xbe-recomp \
    localhost/recomp-release-linux:2 bash -c \
    'cmake --preset linux-release --fresh && cmake --build --preset linux-release && ./release.sh'

podman build -t xbe-windows-cross sdk/tools/windows-cross
podman run --rm -v "$PWD":/work xbe-windows-cross \
    sh -c 'cmake --preset windows-cross && cmake --build --preset windows-cross && ./release.sh windows'

uv run tools/release/release.py publish v0.1.0-jp.2 --no-macos \
    --linux-tar SimsBustinOut-linux-x64.tar.zst --windows-zip SimsBustinOut.zip --dry-run
```

When `assets` or `sdk` is a link to a folder outside the repo, mount that folder too, for example
with `-v "$(realpath assets):$(realpath assets):ro"`. The volume `recomp-llvm` keeps the compiler
that the SDK downloads, so the next run does not download 1.2 GB again.

## RecompLauncher

The Linux, the Windows and the macOS package each hold a `recomplauncher.json` beside the program.
RecompLauncher reads it to set the game up, to show the settings and to back up the saves.
`release.sh` and `release.bat` copy it from `recomplauncher-linux.json`,
`recomplauncher-windows.json` and `recomplauncher-macos.json`. The settings that work on Windows
only are in the Windows file only.

- `check` runs `sdk/tools/launcher/check_file.py` on these packages. The README of that folder lists
  its rules. It also refuses an executable that does not hold an option of `start.args` or
  `prepare.args`, such as one from before the setup step.
- Keep the number and the order of the `saves` entries after a release. The launcher restores a
  backup by the position of each entry.
- The launcher chooses the file of a release by its name. `package` therefore names the files
  `SimsBustinOut-<tag>-windows-x64.zip`, `SimsBustinOut-<tag>-linux-x64.tar.zst` and
  `SimsBustinOut-<tag>-macos-arm64.zip`.

## The macOS zip

The zip holds `SimsBustinOut.app`, `recomplauncher.json` and `README.md`. The app needs no Homebrew
and no developer tools on the player's Mac. It carries its own compiler and MoltenVK, and
`sdk/tools/macos/package_app.py` packs it. The compiler is built from LLVM's source on the first run
of `./release.sh macos`, which takes about 10 minutes, and is kept in `~/.cache/xbe-recomp`.

The app has an ad hoc signature, because this project has no Apple Developer ID. RecompLauncher
starts such an app without a question. After a download with a browser, macOS asks the player to
allow it in System Settings. `check` refuses a zip whose app was changed after the signing. Only a
Mac can check that, so run `check` there before a release.

## The listing on RecompLauncher

[The README of the launcher tools](https://github.com/julian-perge/XboxXBERecomp/blob/0cab7edea309d23b842628c787fcaab8e0c05a5b/tools/launcher/README.md#fill-in-the-submit-form)
has the fields and the picture sizes of the submit form. The scan in step 5 needs an SDK
that includes [XboxXBERecomp #166](https://github.com/julian-perge/XboxXBERecomp/pull/166).

Leave a box **open** until a run on that system's release file shows the feature.
Replace **open** with the result of that run before ticking the box.
**No** means the feature is unavailable on that system.

| Box for v0.1.0-jp.4 | Windows | Linux | macOS |
| --- | --- | --- | --- |
| Widescreen | shown | shown | shown |
| 4K | shown on a 4K display | shown on a virtual 4K display | no 4K display tested |
| 60 FPS | 60.0 fps | 60.0 fps | 60.0 fps |
| 120 FPS and up | 120, 144 and 240 fps | 120, 144 and 240 fps | 120 fps |
| Unlocked frame rate | 327 fps | 539 fps | 120 fps, the rate of the display |
| HDR | shown | No | No |
| Local multiplayer, Co-op, Split-screen | shown | shown | shown |
| Controller support | virtual controller | virtual controller | virtual controller |
| Keyboard and mouse | shown | shown | shown |
| Texture packs | shown | No | No |
| Cheats | shown | shown | shown |
| Ultrawide | No | No | No |
| Online play, DLSS or FSR, Mod support, Gyro aiming | No | No | No |

The runs were on 2026-12-26 with the packages of commit 285dcb5. The changes after it are texts only.
On a 3840 x 2160 display the game draws 2880 x 2160 and widens it to 16:9. With **Render resolution** at
200%, it draws 5760 x 4320.
The game kept its normal speed at every frame rate: `speed` compared the HUD clock at all seven limits.
Each controller walked its own Sim. **Cheat gnome** put a gnome beside the street.
Nobody tested a real controller or listened to the sound.

### Earlier runs on 2026-12-26

These runs from [#158](https://github.com/julian-perge/bustinout-recomp/pull/158) were on
the **v0.1.0-jp.3 release files**. Above 60 fps, the tester used the F1 panel.

| Box | What the run showed |
| --- | --- |
| Widescreen, 4K | The game ran on a 3840 x 2160 display. |
| 60 FPS, 120 FPS and up, Unlocked frame rate | The clock advanced 11 minutes in 14 seconds at 60 and 379 fps on Linux and 144 fps on Windows. The 379 fps run had no limit. |
| HDR | On Windows with Direct3D 12, the log showed an HDR10 swap chain on an HDR display. The game itself draws in SDR. |
| Texture packs | On Windows, the game drew a [pack of 169 changed textures](../../docs/windows.md#texture-packs). |

A **modified Mac build** of the v0.1.0-jp.3 commit added a second test controller.
With two saved families, the second player joined and moved a separate Sim on a split screen.
The game also accepted two cheat codes from a controller and changed the cheat flags.
That run did not check the effects of the cheats or the F1 rows.
Check the [controls](../../README.md#controls) on each release file before ticking either input box.

The port has no anti-aliasing setting. A render resolution of 200% smooths the edges, and 16x is the
texture filtering.

## The MinGW zip

The MinGW zip is a second Windows package. It is built in the MSYS2 UCRT64 shell of a Windows PC,
with MinGW and nothing from Visual Studio, and it needs no Visual C++ runtime. No release carries
it, because RecompLauncher could give it to a player in place of the Windows zip:

```
./build.sh             # the mingw-release preset in the UCRT64 shell
./release.sh mingw     # SimsBustinOut-win64-mingw.zip
uv run tools/release/release.py check SimsBustinOut-win64-mingw.zip
```

`check` compares the zip with `mingw-files.txt` and `mingw-imports.txt`.
The exe links libstdc++, libgcc and winpthread statically, so it imports only DLLs of Windows.
`compiler/` holds `clang.exe` and `ld.lld.exe` of MSYS2 and the MSYS2 DLLs that they load. A new
major version of MSYS2's LLVM changes the name `libLLVM-23.dll`, and then `mingw-files.txt` too.

## The floor of the Linux package

The Linux package starts on Ubuntu 22.04, Debian 12 and newer distributions. That is glibc 2.35 and
the libstdc++ of GCC 12 (`GLIBCXX_3.4.30`, `CXXABI_1.3.13`). `check` reads the versions that each
ELF file of the tarball asks for: the executable, `lib/` and `compiler/`. It refuses a file that
asks for a newer version.

The floor comes from the compiler folder. The first start runs `compiler/clang` and
`compiler/ld.lld` on the player's machine. They are the files of LLVM's 23.1.7 release for Linux
(`sdk/cmake/XbeLinuxCompiler.cmake`), and they ask for glibc 2.34 and `GLIBCXX_3.4.30`. A system
with the libstdc++ of GCC 11 or older cannot run them, so it cannot build the game code.

Ubuntu 22.04 and Debian 12 are the oldest common distributions with that libstdc++, and both still
get security updates. Ubuntu 20.04, Debian 11 and Red Hat Enterprise Linux 9 (glibc 2.34,
`GLIBCXX_3.4.29`) cannot run the compiler. A build on glibc 2.34 would add no distribution, so the
image uses Ubuntu 22.04.

`Containerfile.linux` keeps the package at the floor. It builds on Ubuntu 22.04 and links against
its glibc and libstdc++. It builds glslang 16.2.0 and SPIRV-Tools v2026.1 from source, the versions
of the Fedora 43 image of the earlier releases, so the shader compiler of the game does not
change. Its compiler is LLVM 23.1.7, the version of the compiler folder.

The packages of both games that this image built on 2026-12-04 asked for these versions at most:

| Files | glibc | libstdc++ |
|---|---|---|
| the executable | `GLIBC_2.35` | `GLIBCXX_3.4.30`, `CXXABI_1.3.13` |
| `lib/libSPIRV-Tools.so`, `lib/libSPIRV-Tools-opt.so` | `GLIBC_2.29` | `GLIBCXX_3.4.29`, `CXXABI_1.3.9` |
| `compiler/clang`, `compiler/ld.lld` | `GLIBC_2.34` | `GLIBCXX_3.4.30`, `CXXABI_1.3.13` |
| `compiler/xbe_recomp` | `GLIBC_2.34` | `GLIBCXX_3.4.29`, `CXXABI_1.3.11` |

To move the floor, change these together: the base image of `Containerfile.linux`, the tag of
`IMAGE` and `LINUX_FLOOR` and `LINUX_FLOOR_VERSIONS` in `release.py`, and this section.

## Other commands

- `package <tag>` builds and checks like step 3, on any branch and with changes in the work
  tree. `publish` builds again unless the packages were made from the commit
  that it releases.
- `package <tag> --only linux` or `--only windows` builds and checks that one package into
  `out/dist/<tag>/`, with a `SHA256SUMS.txt` for it alone.
- `check <package>...` checks packages that exist.
- `check --record <package>...` writes the lists below from the packages. Use it when a file, a
  library or a DLL import of a package changed on purpose. Review the diff and commit it.

## Files

| File | Content |
|---|---|
| `macos-files.txt`, `linux-files.txt`, `windows-files.txt`, `mingw-files.txt` | the names in each package |
| `linux-needed.txt` | the libraries that the Linux executable loads |
| `windows-imports.txt`, `mingw-imports.txt` | the DLLs that the exe of each Windows package imports |
| `recomplauncher-linux.json`, `recomplauncher-windows.json`, `recomplauncher-macos.json` | what RecompLauncher reads in each package |
| `Containerfile.linux` | the image of the Linux x64 build, at the floor of the Linux package |
