# build-ci

Build jobs and packaging scripts for [TyControls](https://github.com/TyControls/TyControls).
The library's own repository carries no workflows; they live here.

## Example archives

Every release has the examples and the theme builder as ready-to-run programs. Each platform
gets two archives: `TyControls-<version>-examples-<platform>` with every example, and
`TyControls-<version>-themebuilder-<platform>` with the theme builder alone, which is a tool
people keep and should not need the examples for.

| platform | built |
|---|---|
| `…-win64.7z`, `…-win32.7z` | on the release machine (see below) |
| `…-linux-x86_64-gtk2.tar.xz`, `…-linux-x86_64-qt6.tar.xz` | here, `ubuntu-22.04` |
| `…-linux-arm64-gtk2.tar.xz`, `…-linux-arm64-qt6.tar.xz` | here, `ubuntu-22.04-arm` |
| `…-macos-arm64.tar.xz`, `…-macos-x86_64.tar.xz` | here, `macos-15`, `macos-15-intel` |

`.github/workflows/examples.yml` checks out a TyControls branch, tag or commit, builds
Lazarus 4.4 from source with FPC 3.2.2, builds every program, packs them, **starts every
program once from the unpacked archives**, and uploads each archive with its `.sha256` as a
workflow artifact (`examples-…` and `themebuilder-…`). It also saves screenshots of a few programs while they are up
(`screens-…` artifacts), so a person can look at what each build draws. It publishes nothing:
the archives are attached to a release by hand.

Run it from the Actions tab (*Example archives* → *Run workflow*) or with

    gh workflow run examples.yml -R TyControls/build-ci -f ref=v4.0.0-alpha1
    gh run download <run id> -R TyControls/build-ci -p 'examples-*' -p 'themebuilder-*'

| input | meaning |
|---|---|
| `ref` | what to build from TyControls/TyControls (default `main`) |
| `only` | a few programs instead of all, comma-separated: `demo,richedit`; `themebuilder` for the theme builder's archive alone |
| `targets` | `linux`, `macos` or `all` |
| `patch` | a file in `patches/` to apply to TyControls first, for trying a fix on a platform only the runners have |
| `macos_fpc_options` | extra FPC options on macOS; see below |

A full run takes about 15 minutes on Linux and 20 to 30 on macOS.

### What is in an archive

- The theme builder's archive has the program at the top, next to `README.txt`. On macOS it is
  `Theme Builder.app`, with an icon made from the PNGs in `tools/themebuilder/icon/`. On Linux
  there is `add-to-menu.sh` (from `files/` here), which writes a desktop entry for the user's
  applications menu; the window itself has its icon from the program's resources.
- Linux: each program in a folder of its own with the files it reads. The Qt6 archives carry
  `lib/libQt6Pas.so.6`, built from the Lazarus sources, because Ubuntu 22.04/24.04 and
  Debian 12 do not package it; the programs have a run path to it. Qt 6 itself (6.2 or newer)
  and GTK 2 come from the system. Built on Ubuntu 22.04, so they need glibc 2.35 or newer.
- macOS: each program is an `.app` with its files in `Contents/Resources`, signed ad hoc (not
  by a registered developer, not notarized). `README.txt` in the archive says how to get past
  Gatekeeper.

### Things to know

- **macOS linker.** Apple's current `ld` crashes when FPC 3.2.2 links a Cocoa program for
  arm64, so `/etc/fpc.cfg` gets `-k-ld_classic` (the `macos_fpc_options` default).
  `-WM11.0`, the workaround the Lazarus wiki gives, was tried: the Intel build links with it,
  the arm64 one still crashes. Apple has deprecated `-ld_classic`; when an Xcode drops it,
  this needs a newer FPC.
- **FPC on macOS** comes from the official 3.2.2 package on SourceForge (both architectures).
  Homebrew has no Intel bottle any more and its source build fails with the current assembler.
- **`macos-15-intel`** is the last Intel image GitHub offers; it goes away in 2027.
- **`NSPrincipalClass`** in the bundles must be `TCocoaApplication`: LCL makes its application
  object from it, and with AppKit's own class there no program can be closed
  (TyControls/TyControls#588). On macOS the start check therefore also asks each program to quit.
- The start check proves that a program starts and shows a window. A program that falls back
  quietly when a run-time file is missing still passes; the screenshots are for that.

## Probes

`probes/` has scripts that look at one thing on a real Linux desktop (Xvfb, a window manager,
xdotool, screenshots). `probe.yml` builds a program first, with a `patch` if wanted, and runs a
script against it; `probe-archive.yml` takes an archive that is already built, from a release
(`-f release=v4.0.0-alpha1`) or from a run of *Example archives* (`-f run=<run id>`).

## The scripts

`scripts/` holds what the jobs run. Two of them are also used by hand on the release machine
for the Windows archives; both take the TyControls checkout with `--tree`:

    python scripts/build-examples.py --tree <TyControls> --pcp <a private Lazarus config folder> \
        --lazbuild C:/lazarus/lazbuild.exe --cpu x86_64 --os win64 --jobs 8
    python scripts/pack-examples.py --tree <TyControls> --cpu x86_64 --os win64 --out <folder>
    python scripts/pack-examples.py --tree <TyControls> --cpu x86_64 --os win64 --out <folder> --what themebuilder

then unpack each `.7z` and run TyControls' `scripts\smoke-launch-examples.ps1 -HiddenDesktop
-Dirs <unpacked folder>` from PowerShell. `build-examples.py` always builds with a private
config (`--pcp`) and `--skip-dependencies`, so it never touches the Lazarus the IDE uses.
