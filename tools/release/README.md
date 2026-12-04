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
tarball in an emulated amd64 container, which is the slow part. To skip the container, build the
tarball on a Linux x64 machine and pass it with `--linux-tar SimsBustinOut-linux-x64.tar.zst`:

```
cmake --preset linux-release && cmake --build --preset linux-release && ./release.sh
```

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
| `Containerfile.linux` | the image of the Linux x64 build |
