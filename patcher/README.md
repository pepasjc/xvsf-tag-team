# patcher: the build in a web page

`index.html` is one self-contained page. You pick your disc image and your arcade ROM set; the page recognises the game, checks
both, builds the patched image in the browser and gives you the `.bin` and the `.cue` (or both in one `.zip`). It runs the same
code as `builder/build.py` and makes the same image. Nothing is uploaded.

The page carries no graphics, sound or code of the games. Where the patch keeps instructions of the original, the page has a
reference and takes the words from your disc (`builder/README.md`, "The recorded data").

Language: English or Brazilian Portuguese. The language of the browser picks it, the button in the header switches it.

## What it accepts

* **Disc**: the raw `.bin` (2352 bytes per sector) of X-Men vs. Street Fighter, Marvel Super Heroes vs. Street Fighter or
  Marvel vs. Capcom, checked by SHA-1. A `.cue` dropped with it is not needed. CHD, PBP, ECM and `.iso` files are not read.
* **Arcade set**: the zip of the same game, required. A clone goes together with its parent; one zip that holds all versions works.
  The accepted sets are in `builder/README.md`.

There is one image per disc, for consoles with 2 MB and with 8 MB of RAM. The page has no build options. It shows the SHA-1 of the
result and compares it with the recorded one.

Both files are copied when you pick them, into memory or, for a big file on a device that reports 4 GB or less, into the private
storage of the browser. A file that disappears later (a network drive, a USB stick) does not stop the build.

## Files

| file | role |
|---|---|
| `src/page.html`, `src/style.css`, `src/app.js` | the page: file choice, messages, progress, downloads |
| `src/i18n.js` | the texts, English and Portuguese |
| `src/features.md` | what each patch does, English and Portuguese: the side panel |
| `src/worker.js` | Web Worker: loads Pyodide, unpacks the bundle and runs the steps of `builder/tag20/web.py`. One worker leads, the others take tasks |
| `src/xvk_wasm.js`, `src/xvk.wasm` | the C kernels (`builder/xvb/ckernels`) |
| `make.py` | puts everything into `index.html` |

    python patcher/make.py          # after every change of src/, builder/ or a tool of the recipes

The page contains the builder and its recorded data as a zip, the *bundle*. `python patcher/make.py --list` prints its files.

The number of workers follows the cores and the memory the browser reports; `?workers=N` sets it. A kernel that does not load
stops the build with a message.

## Hosting

Publish `index.html`, nothing else. It needs no server code and no special headers, works under any path and also from disk
(`file://`). It loads [Pyodide](https://pyodide.org) 0.25.1 (Python 3.11.3, numpy 1.26.4) from
`https://cdn.jsdelivr.net/pyodide/v0.25.1/full/`, about 25 MB once. The version is fixed because the results are
checked with it. No other request leaves the page.

Without that server: put a copy of the directory next to the page and build it with
`python patcher/make.py --pyodide ./pyodide/`. This does not work from `file://`.

## Tests

    node patcher/tests/browser_test.cjs --disc DISC.bin --arcade SET.zip        # Chrome: messages, cancel, a build, both downloads, pictures, time, memory
    node patcher/tests/browser_lose_file.cjs --disc DISC.bin --arcade SET.zip   # Chrome: the picked file disappears during the build
    PYODIDE_DIR=DIR node patcher/tests/node_page.cjs DISC.bin SET.zip           # the worker of the page under Node

The first line of each file lists its options. All three use the finished `index.html`.
