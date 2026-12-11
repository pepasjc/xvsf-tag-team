# MvC C kernels (branch `cpoc`)

The MvC builder's hot loops, written once in C (`mvk.c`, no libc) and compiled twice, as `builder/xvb/ckernels` does
for XvSF (whose backends, argument adapters and `xvk_wasm.js` loader this reuses):

| build | compiler | used by |
|---|---|---|
| native `work/ckernels/mvk.dll` (`libmvk.so`) | gcc (`C:/w64devkit`, or `gcc` on PATH); built on first use | command line: `install_cli()` (called by `builder/tests/check_mvc_ckernels.py`; `builder/mvcb/pipeline.py` does not call it yet: the builder's own `.py` files are part of `builder/record`'s source state, a change there needs a re-record) |
| `patcher/src/mvk.wasm` (~17 KB) | `clang --target=wasm32 -O2 -mbulk-memory -nostdlib` (wasi-sdk) | the page (worker.js `MVKC_WASM_B64`, main worker + MvC Python sub-workers) and `patcher/tests/node_mvc_build.cjs CK=1` |

Rebuild both: `cd builder && uv run python -m mvcb.ckernels` (writes `mvk.wasm.src` = the SHA-1 of the `mvk.c` it came
from; `tests/test_mvc_ckernels.py` fails when the two disagree).

The Python code stays the reference and the fallback: `MVK_BACKEND=python` turns the C off on the command line, `?ck=0`
in the page URL does it in the browser.  A kernel that meets input the Python code would reject returns -1 and the Python
code runs (and raises as before).

## What is in C

| loop | Python reference | where it runs |
|---|---|---|
| stock RLE tile contents (`mvk_rle_written`, batched per DSP) | `builder/mvcb/codecs.py` `rle_written` / `rle_raw`, `tiers._contents` | derive: sprite tiers (page: Python sub-workers) |
| DSM1 code-length recovery (`mvk_dsm_lens`) | `codecs.dsm_model` | derive |
| DSR1 emitter: decisions + range coder, every tile of a file per call (`mvk_dsr_emit`) | `codecs.dsr_batch` (`games/mvc/tools/codec2/dsr.py` `tile_decisions`, `rc_encode`) | derive |
| G2 frame-group packer (`mvk_g2_pack`) | `games/mvc/tools/l2/g2pack.py` `pack` | disc stage (`mktag --l2g`), via `pipeline.TOOL_HOOKS` |
| SPU playback model (`mvk_play_pcm`) + `gs()` with its grid built once | `games/mvc/tools/snd/sndhq.py` `play_pcm`, `gs` | sound banks (page only: Python sub-workers) |
| stock-RLE region of a tier, batched (`mvk_rle_written`) | `tiers.region_rule` | derive |
| l1b greedy suffix / prefix merge (`mvk_l1b_merge`) | `games/mvc/tools/sec3/l1b.py` `pack` | disc stage |
| used-tile set of the frame groups (`mvk_used_tiles`) + a set lookup | `games/mvc/tools/spustore/spsvar.py` `_order` | disc stage (`--spustore`) |
| checker-form tiles (`mvk_chk_tiles`) | `games/mvc/tools/speed5/chkform.py` `tiles` | disc stage (`--chk`) |
| (Python) `walk_engine` memoised per section | `games/mvc/tools/sec3/s3fmt.py` | disc stage (l1b.refs) |

The page also gets `xvb.ckernels`' ADPCM decoder / resampler and the arcade-frame `tools/ap` kernels (8 MB frames) through
`mvcb.ckernels.use_web(mvk_call, xvk_call)` (called by worker.js after `mvcb.web.use_js_kernels`; it lives here, not in
`mvcb/web.py`, for the same record reason); not xvk's sprite parses (MvC's tier tables make their copies cost
more than the JavaScript twins save).

The tool modules are not edited (their SHA-1s are part of the recorded data): the functions are replaced in place at
run time, the originals kept as `_*_py`.

## Bit-exact

* `tests/test_mvc_ckernels.py` (unit, ~30 s): RLE on random streams, G2 on the recorded tier files, play_pcm / gs on test
  signals, every 4th recorded tier rebuilt with every patched call run in C and in Python (needs the MvC disc).
* `builder/tests/check_mvc_ckernels.py 2mb|8mb`: a whole command-line build with `MVK_DUAL=1` (derive forced): every
  patched call runs in C and in the reference, then the image SHA-1 must be the release one.
* `patcher/tests/node_mvc_build.cjs` with `CK=1` (`PRESND=` a sound cache skips the single-threaded sound stage).

The disc stage's adapters use plain Python around the C calls: on the command line `pipeline._purge` drops numpy
(it lives under the repository's `.venv`) and the tools import a second copy; numpy reductions on arrays of the first
copy then fail.
