# builder: from your disc image and arcade set to the patched image

    python builder/build.py --disc "X-Men vs. Street Fighter (USA).bin" --arcade xmvsfu.zip --out OUTDIR
    python builder/build.py --disc "Marvel Super Heroes vs. Street Fighter (USA).bin" --arcade mshvsf.zip --out OUTDIR
    python builder/build.py --disc "Marvel vs. Capcom - Clash of Super Heroes (USA).bin" --arcade mvsc.zip --out OUTDIR

The program recognises the game and its region by the files on the disc. There is one image per disc. It runs on consoles
with 2 MB and with 8 MB of RAM and has no variants. `patcher/index.html` makes the same image in a web browser.

## What you need

* **The disc**: the raw image (`.bin`, 2352 bytes per sector, or the `.cue` that names it). Its SHA-1 must be the one of the
  original disc. Patched images, other regions and altered copies are refused, with the reason.
* **The arcade ROM set** of the same game, as a zip. It is required: animation frames, effects and voices come from it.
  A clone set goes together with its parent (`--arcade xmvsfu.zip xmvsf.zip`). One zip that holds all versions works too.

  | game | sets |
  |---|---|
  | X-Men vs. Street Fighter | `xmvsfu`; `xmvsf`; `xmvsfu1d` |
  | Marvel Super Heroes vs. Street Fighter | `mshvsf` and its clones |
  | Marvel vs. Capcom | `mvsc` and its clones |

  The versions of an arcade game differ a little. `xmvsfu` gives another image than `xmvsf` and `xmvsfu1d`; both images are
  recorded, and the builder says which one it made. All sets of the other two games give the same image.
* **Python 3.11 or newer** and the packages of `builder/requirements.txt` (`numpy`, `wasmtime`). With a C compiler (`gcc`) on
  the PATH `wasmtime` is not needed.
* About 2 GB of disk for the intermediate files, and the size of the disc for the image. Memory grows with `--jobs`.

## What you get

`OUTDIR/NAME.bin` and `NAME.cue`; with `--chd` also `NAME.chd` (needs `chdman`: PATH, `XVSF_CHDMAN` or `--chdman`). The builder
compares the SHA-1 of the image with the recorded one (`builder/data/tag20/known.json`) and ends with exit status 1 when
they differ. `--check` builds and compares without writing the image. `--work DIR` keeps the intermediate files.

## How it works

| stage | what happens | file |
|---|---|---|
| verify | the disc by SHA-1, the arcade set by the CRC-32 of its ROMs | `tag20/inputs.py`, `tag20/build.py` |
| root | the tool files of `data/tag20/root` are copied to the work folder; words of the game in their text are filled in from your disc | `tag20/textref.py` |
| steps | the steps of `data/tag20/root/tools/recipe20.py` run as soon as the steps they need are done, on `--jobs` processes | `tag20/engine.py` |
| image | your disc with the changed sectors, their EDC/ECC computed, SHA-1 | `xvb/cdrom.py` |

`recipe20.py` is the table of all recipes: for each game and region the steps, their command lines and the files they
make. The development builds use the same file, so a flag is written in one place.

The tools run as they are, with the paths they have in the development repository. The engine (`tag20/engine.py`) stands
between them and your machine:

* The disc image they open is your file, read only. An image they write is a list of changed sectors.
* **No compiler for the PlayStation is needed.** The tools call one for the code of the patch; the builder answers with the recorded
  result (`tag20/toolbake.py`, `data/tag20/tc`). A command without a recorded result stops the build.
* **Slow loops are C** (`xvb/ckernels`, `tag20/kernels.py`): sprite encoder, frame lists, sound encoder, voice fit, LZ4, arcade
  graphics. They run as a library made by your C compiler or as WebAssembly (`patcher/src/xvk.wasm`). Both give the same bytes.
  A loop without a compiled version stops the build with its name. There is no slow way out.

## The recorded data (`builder/data/tag20`)

| file | contents |
|---|---|
| `known.json` | the discs and the images: size, SHA-1, arcade sets |
| `arcade.json` | the ROMs of every arcade set (name, size, CRC-32) and which sets give the same image |
| `root/` | the tool files of the recipes |
| `GAME_REGION.json` | which of them a game uses |
| `textref.json` | places in the tool files where words of the game belong, and where they are on the disc |
| `tc/`, `tc_GAME_REGION.json` | results of the compiler for the code of the patch |
| `pixels/` | the picture of the boot card's logo |

No graphics, sound or code of the games or of the arcade ROMs is here. Where a rewritten routine keeps instructions of the
original, the data has a reference ("these bytes of this file of the disc", `xvb/gameref.py`), and the builder reads
them from your disc. The rule: no two consecutive 32-bit words equal to words of a file of a disc, unless one of them is trivial
(0, 0xffffffff, `jr ra`, 1 to 0xff).

## When it stops

| message | reason |
|---|---|
| the disc is refused | another region, a patched image, an altered copy, or not a raw image. The message says which |
| "The arcade set is not complete" | a clone without its parent, or another version of a ROM. The message lists the missing ROMs |
| "The builder needs its compiled kernels" | neither `gcc` nor `wasmtime` is there: `pip install wasmtime` |
| the SHA-1 is not the recorded one | the image is not the released one. Please report the SHA-1, the Python and numpy versions |
