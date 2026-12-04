# Releases

`release.py` checks, packages and publishes a release of this fork: the macOS zip, the Linux
tarball, the Windows zip and `SHA256SUMS.txt`. Run it with no argument for its usage text, which
lists every option and every refusal.

The script needs `uv`, `git`, `gh` and `assets/default.xbe`, and a podman machine when no
`--linux-tar` is given. `package`, and a `publish` that builds, run on a Mac. `check` runs on
Linux too, where it needs `llvm-objdump` to read the macOS and Windows executables.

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
   packages, and prints the git and gh commands of the last step:

   ```
   uv run tools/release/release.py publish v0.1.0-jp.2 --windows-zip SimsBustinOut.zip --dry-run
   ```

4. Publish. The packages of step 3 are in `out/dist/v0.1.0-jp.2/`, so this run builds nothing:

   ```
   uv run tools/release/release.py publish v0.1.0-jp.2
   ```

Step 3 starts the game several times for `tools/check_macos.sh all`, and it builds the Linux
tarball in an emulated amd64 container, which is the slow part. To skip the emulation, build the
tarball in the same image on a Linux x64 machine, and pass it with
`--linux-tar SimsBustinOut-linux-x64.tar.zst`. A tarball built outside the image can ask for a
newer glibc than the floor below, and then `check` refuses it. When `assets` or `sdk` is a link
to a folder outside the repo, mount that folder too, as `release.py` does.

```
podman build --platform linux/amd64 -t localhost/recomp-release-linux:2 \
    -f tools/release/Containerfile.linux tools/release
podman run --rm -v "$PWD:$PWD" -w "$PWD" localhost/recomp-release-linux:2 bash -c \
    'cmake --preset linux-release --fresh && cmake --build --preset linux-release && ./release.sh'
```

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

- `package <tag> --windows-zip <zip>` builds and checks like step 3, on any branch and with
  changes in the work tree. `publish` builds again unless the packages were made from the commit
  that it tags.
- `check <package>...` checks packages that exist.
- `check --record <package>...` writes the lists below from the packages. Use it when a file, a
  library or a DLL import of a package changed on purpose. Review the diff and commit it.

## Files

| File | Content |
|---|---|
| `macos-files.txt`, `linux-files.txt`, `windows-files.txt` | the names in each package |
| `linux-needed.txt` | the libraries that the Linux executable loads |
| `windows-imports.txt` | the DLLs that the Windows exe imports |
| `Containerfile.linux` | the image of the Linux x64 build, at the floor of the Linux package |
