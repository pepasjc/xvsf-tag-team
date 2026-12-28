# Building

The command-line builder makes the same images as the web patcher. It runs from a checkout of this repository on Windows,
Linux or macOS. It needs your disc image and the arcade ROM set of the same game; nothing from either is in the repository.
One builder makes all three hacks: it recognises the game from the files on the disc.

## Requirements

- Python 3.11 or newer with `numpy` and `wasmtime`:

      pip install -r builder/requirements.txt

  With a C compiler (`gcc`) on the PATH `wasmtime` is not needed.
- The arcade ROM set. Up to 1.5 / 1.2 / 1.1 it was optional; since 2.0 every image is built with it.
- About 2 GB of disk for the intermediate files, and room for the image.
- `chdman`, only for `--chd`.
- No compiler for the PlayStation. The code of the patch comes compiled.

## Building

    python builder/build.py --disc "X-Men vs. Street Fighter (USA).bin" --arcade xmvsfu.zip xmvsf.zip --out OUT
    python builder/build.py --disc "Marvel Super Heroes vs. Street Fighter (USA).bin" --arcade mshvsf.zip --out OUT
    python builder/build.py --disc "Marvel vs. Capcom - Clash of Super Heroes (USA).bin" --arcade mvsc.zip --out OUT

`--disc` takes the raw `.bin` or the `.cue` that names it. The result is `OUT/NAME.bin` and `OUT/NAME.cue`.

| Game | Arcade sets |
|---|---|
| X-Men vs. Street Fighter | `xmvsfu`, `xmvsf`, `xmvsfu1d` |
| Marvel Super Heroes vs. Street Fighter | `mshvsf` and its clones |
| Marvel vs. Capcom | `mvsc` and its clones |

A clone in split form is given together with its parent (`--arcade xmvsfu.zip xmvsf.zip`). One zip that holds all versions
works too.

There is one image per disc. It runs on consoles with 2 MB and with 8 MB of RAM. X-Men vs. Street Fighter is the exception
with the arcade set: `xmvsfu` gives another image than `xmvsf` and `xmvsfu1d`, and both are recorded. All sets of the other
two games give the same image.

The disc is checked by its SHA-1 first. Anything but the known dump is refused, with the reason (already patched, another
region, not this game, altered). At the end the SHA-1 of the image is compared with the recorded one; the builder ends with
exit status 1 when they differ. With four processes a build took 4.5 minutes for X-Men vs. Street Fighter, 5 for Marvel
Super Heroes vs. Street Fighter and 6.5 for Marvel vs. Capcom.

## Options

| Option | Effect |
|---|---|
| `--name NAME` | base name of the output files |
| `--chd` | also write a CHD (`chdman` from PATH, `XVSF_CHDMAN` or `--chdman PATH`) |
| `--check` | build and compare the SHA-1, write no image |
| `--work DIR` | keep the intermediate files in this folder |
| `--jobs N` | number of processes. More processes need more memory |
| `--verbose` | print the output of the tools |

The options of the older builders are gone, because there are no variants any more: `--no-achievements`, `--no-logo`,
`--plain`, `--buttons`, `--ram8`, `--meter` and the `--tool-flag` rebuilds of 1.0.1 and 1.1. ACHIEVEMENT POPUP and 8MB MODE
in EX OPTIONS and KEY CONFIG cover most of them.

To build an earlier release, check out its tag: `v1.5`, `mshvsf-v1.2` or `mvc-v1.1`. Its BUILDING.md describes the options
of that version.

## The web patcher

`patcher/index.html` is generated from the same code:

    python patcher/make.py

The page runs the builder under Pyodide in Web Workers and gives the same image as the command line.
[patcher/README.md](patcher/README.md) covers hosting and the browser tests.

## Changing the patch

How the builder works, stage by stage, and what its recorded data contains: [builder/README.md](builder/README.md). The
builder answers the tools' compiler calls with recorded results, so a changed C or assembly source stops the build with
the command it has no result for.
