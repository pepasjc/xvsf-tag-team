# C kernels (XvSF proof of concept, branch `cpoc`)

The hot loops of the XvSF build, written once in C (`xvk.c`, no libc) and compiled twice:

| build | compiler | used by |
|---|---|---|
| native `work/ckernels/xvk.dll` (`libxvk.so`) | gcc (`C:/w64devkit`, or `gcc` on PATH); built on first use | command line: `builder/build.py`, `builder/record` (via `kernels.auto_backend`) |
| `patcher/src/xvk.wasm` (~25 KB) | `clang --target=wasm32 -O2 -mbulk-memory -nostdlib` (wasi-sdk, `C:/tools/wasi-sdk`) | the patcher page and `patcher/tests/node_build.cjs CK=1` (through `patcher/src/xvk_wasm.js`) |

Rebuild both: `cd builder && uv run python -m xvb.ckernels` (writes `xvk.wasm.src` = the SHA-1 of the `xvk.c` it came from;
`tests/test_ckernels.py` fails when the two disagree).

The Python code stays the reference and the fallback: `XVK_BACKEND=numba` / `python` turns the C off on the command
line, `?ck=0` in the page URL does the same in the browser (JavaScript kernels and the plain Python loops).

## What is in C

| loop | Python reference | where it runs |
|---|---|---|
| sprite encoders: `rle_decode_all`, `xvm_parse_acc`, `xvm_emit`, `xvm_verify`, `xvh_*`, `hufflens_many`, `argsort_np`, `cost_argmin` | `builder/xvb/kernels.py` | sprites stage |
| ADPCM encoder / decoder, resampler | `tools/snd/adpcm.py` `_encode_core` `_decode_core`, `tools/snd/resample.py` `_resample_core` | disc stage (1.2 sound banks); page: sound sub-workers |
| LZ4 block encoder / decoders | `games/mshvsf/tools/tagload/lzb.py` `compress` `decompress` `decompress_n` | disc stage (2 MB stage copies, `tools/rdzpatch.py`) |
| arcade frames: rectangle packer, sprite RLE encoder, CPS2 tile unshuffle, NSP tile decoder | `tools/ap/aplib.py` `pack` `rle_encode` `gfx_decode`, `tools/nsp.py` `NSP.decode_all` | 8 MB arcade stage |

The tool modules are not edited (their SHA-1s are part of the recorded data): `ckernels/__init__.py` replaces their
functions in place at run time and keeps the originals as `_*_py`.

## Bit-exact

* `tests/test_ckernels.py` (unit, ~40 s): every kernel against its Python / numba reference on test inputs and on one
  character of the disc, the NSP files of the disc, the arcade unshuffle on random ROMs.
* `builder/tests/check_ckernels.py 2mb|8mb`: a whole command-line build with `XVK_DUAL=1`: EVERY call runs in C and in the
  reference and the outputs are compared byte for byte, then the image SHA-1 must be the release one.

## Adding a game

Port the loop to `xvk.c` (plain C, scratch memory passed in by the caller), add an adapter class in `__init__.py`
(the dtype conversions and the `outs` list), install it from `install_native` / `install_dual` and `web.use_c_kernels`.
