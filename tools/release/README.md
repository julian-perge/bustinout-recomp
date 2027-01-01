# Releases

`recomp release` of the SDK checks, packages and publishes a release of this fork: the macOS zip, the
Linux tarball, the Windows zip and `SHA256SUMS.txt`. `--no-macos` leaves the macOS zip out, and `--only`
makes a release of one system. `blood run recomp.main -- release --help` lists its four commands, and
each of them has a `--help` with its options.

The tool needs Blood 0.0.29, `git`, `gh` and `assets/default.xbe`. `build`, and a `publish` that
builds, build each package that is not given as a file. The macOS zip builds on a Mac only, and
the Windows zip on Linux only. The Linux tarball builds on a Linux x64 machine itself, and
elsewhere in a podman container. `check` runs on macOS, on Linux and on Windows. On Linux and Windows
it needs `llvm-objdump` to read the executables.

## One release

1. Merge the work into `master`. Check out `master` at `origin/master`, with no changes in the
   work tree.

   Then run `blood run recomp.main -- check speed` on this commit, once on each system whose package is
   in the release. `build` and `publish` refuse a version without these passes, and they do not start
   `speed` themselves. They read the ledger of the computer that makes the release. For each other
   computer, copy its `passes.jsonl` to this one and add `--passes <file>` to the commands of steps 3
   and 4. The refusal names the missing system and where the file is.
2. Build the Windows zip on Linux or in WSL, and copy `SimsBustinOut.zip` to the Mac.
   `release pack windows` on a Windows PC packs the build of `build.bat` into a zip with the same names.

   ```
   cmake --preset windows-cross && cmake --build --preset windows-cross
   blood run recomp.main -- release pack windows
   ```

3. See what the release does, with no tag and no release. This run builds and checks the three
   packages, and prints the gh commands of the last step:

   ```
   blood run recomp.main -- release publish v0.1.0-jp.2 --windows-zip SimsBustinOut.zip --dry-run
   ```

4. Publish. The packages of step 3 are in `out/dist/v0.1.0-jp.2/`, so this run builds nothing. Name the
   same Windows zip again. Without it, or with another file, `publish` refuses:

   ```
   blood run recomp.main -- release publish v0.1.0-jp.2 --windows-zip SimsBustinOut.zip
   ```

   Directly before the upload, `publish` prints `NOT CHECKED` for each package on which no mode of
   `recomp check` ran: one that was given, and one that was built here for another system, such as the Linux
   tarball on a Mac. `build` prints the same lines at its end. `out/dist/<tag>/commit.txt` says for each package whether
   it was built there or given, with its SHA-256.

   The text of the release is `docs/release-notes.md`. `publish` pushes no tag. It makes a draft
   release of HEAD and publishes it, and GitHub makes the tag at HEAD then. With `--draft` it stops
   at the draft: the tag appears when you click **Publish release** on GitHub. A draft that you
   delete leaves no tag, so the next run can use the same tag. `publish` refuses a tag that has a
   release already, a draft too.

5. Send or update [the listing](#the-listing-on-recomplauncher).

Step 3 runs the modes of `recomp check` that have not passed on this commit, and always `tools`,
`package` and `firststart`. It ends at the first mode that fails. The modes belong to the computer that
runs the release: a Mac runs none for the Linux tarball, also when it builds it, and none for a package
that is given. A release with `--no-macos` on a Mac runs no mode at all, and says so.

Step 3 builds the Linux tarball in an emulated amd64 container, which is the slow
part. To skip the emulation, build the tarball on a Linux x64 machine with Ubuntu 22.04
(`release build <tag> --only linux`), and pass it with `--linux-tar <file>`.

## A release on Linux

With `--no-macos`, `build` and `publish` run on a Linux x64 machine. They build the Linux
tarball and the Windows zip there, so that machine needs the tools of `Containerfile.linux` and of
`sdk/tools/windows-cross/Containerfile`, on Ubuntu 22.04 (see the floor below). The self-hosted
runner of the release workflow is such a machine. A release from there has no macOS zip:

```
blood run recomp.main -- release publish v0.1.0-jp.2 --no-macos --dry-run
```

The release workflow builds the two packages at the same time, in one job each, with
`--only`. A third job gives the two files to `publish`, which checks them again and builds
nothing:

```
blood run recomp.main -- release build v0.1.0-jp.2 --only linux
blood run recomp.main -- release build v0.1.0-jp.2 --only windows
blood run recomp.main -- release publish v0.1.0-jp.2 --no-macos --draft \
    --linux-tar SimsBustinOut-v0.1.0-jp.2-linux-x64.tar.zst \
    --windows-zip SimsBustinOut-v0.1.0-jp.2-windows-x64.zip
```

`--macos-zip` takes a zip that `release pack macos --tag <tag>` made on a Mac after `recomp check all`
passed there, so a release made on Linux can carry the macOS zip too. Linux cannot check the signature of
the app, and `publish` says so. Run `release check` on that zip on the Mac first.

`publish --only linux` or `--only windows` makes a release of that one system. It holds the package
and a `SHA256SUMS.txt` for it alone.

### On another Linux than Ubuntu 22.04

`release build` compiles the Linux tarball with the libraries of that machine. When its glibc is newer than
the floor below, `release build` refuses before it starts a mode. Build and pack the tarball in the image of
`Containerfile.linux`. The image has no Blood, so the command mounts the Blood of that machine from
`~/.blood`:

```
podman build -t localhost/recomp-release-linux:2 -f tools/release/Containerfile.linux tools/release
podman run --rm -v "$PWD":"$PWD" -w "$PWD" -v "$HOME/.blood":/root/.blood:ro \
    -v recomp-llvm:/root/.cache/xbe-recomp localhost/recomp-release-linux:2 \
    sh -c 'export PATH=/root/.blood/bin:$PATH && cmake --preset linux-release --fresh &&
        cmake --build --preset linux-release && blood run recomp.main -- release pack linux'
```

Give the tarball to the release with `--linux-tar SimsBustinOut-linux-x64.tar.zst`. The volume
`recomp-llvm` keeps the compiler that the SDK downloads, so the next run does not download 1.2 GB again.

The build folder then names libraries of the image. Before the next build on the machine itself, run
`cmake --preset linux-release --fresh`.

On a Mac, `release build` starts the image by itself. There the container only compiles, and the Blood of
the Mac packs the tarball.

The Windows zip builds in its image on any Linux, and `release pack windows` packs that build:

```
podman build -t xbe-windows-cross sdk/tools/windows-cross
podman run --rm -v "$PWD":/work xbe-windows-cross \
    sh -c 'cmake --preset windows-cross && cmake --build --preset windows-cross'
blood run recomp.main -- release pack windows
```

When `assets` or `sdk` is a link to a folder outside the repo, mount that folder too, for example
with `-v "$(realpath assets):$(realpath assets):ro"`.

## RecompLauncher

The Linux, the Windows and the macOS package each hold a `recomplauncher.json` beside the program.
RecompLauncher reads it to set the game up, to show the settings and to back up the saves.
`release pack` copies it from `recomplauncher-linux.json`,
`recomplauncher-windows.json` and `recomplauncher-macos.json`. The settings that work on Windows
only are in the Windows file only.

- `check` holds these packages to the rules of `recomp launcher check-file`.
  `sdk/tools/launcher/README.md` lists them. It also refuses an executable that does not hold an option of `start.args` or
  `prepare.args`, such as one from before the setup step.
- Keep the number and the order of the `saves` entries after a release. The launcher restores a
  backup by the position of each entry.
- The launcher chooses the file of a release by its name. `build` therefore names the files
  `SimsBustinOut-<tag>-windows-x64.zip`, `SimsBustinOut-<tag>-linux-x64.tar.zst` and
  `SimsBustinOut-<tag>-macos-arm64.zip`.

## The macOS zip

The zip holds `SimsBustinOut.app`, `recomplauncher.json` and `README.md`. The app needs no Homebrew
and no developer tools on the player's Mac. It carries its own compiler and MoltenVK. The compiler is
built from LLVM's source on the first run of `release pack macos`, which takes about 10 minutes, and is
kept in `~/.cache/xbe-recomp`.

The app has an ad hoc signature, because this project has no Apple Developer ID. RecompLauncher
starts such an app without a question. After a download with a browser, macOS asks the player to
allow it in System Settings. `check` refuses a zip whose app was changed after the signing. Only a
Mac can check that, so run `check` there before a release.

## The listing on RecompLauncher

[The README of the launcher tools](https://github.com/julian-perge/XboxXBERecomp/blob/7afe7b416eeeab48217c975235d3a88637b4eaa9/tools/launcher/README.md#fill-in-the-submit-form)
has the fields and the picture sizes of the submit form.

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
./build.sh                                      # the mingw-release preset in the UCRT64 shell
blood run recomp.main -- release pack mingw     # SimsBustinOut-win64-mingw.zip
blood run recomp.main -- release check SimsBustinOut-win64-mingw.zip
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
`IMAGE` in `tools/blood/host/release_build.blood` of the SDK, the versions in
`tools/blood/core/release.blood` there, and this section.

## Other commands

- `build <tag>` builds and checks like step 3, on any branch and with changes in the work
  tree. `publish` builds again unless the packages were made from the commit
  that it releases.
- `build <tag> --only linux` or `--only windows` builds and checks that one package into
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
