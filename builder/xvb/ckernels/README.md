# C kernels

The slow loops of the build, written once in C (no libc, scratch memory from the caller) and compiled twice:

| build | compiler | used by |
|---|---|---|
| `work/ckernels/xvk.dll` or `libxvk.so` | `gcc` (`XVK_GCC`, `C:/w64devkit`, PATH), on first use and after a change of a source | `builder/build.py` |
| `patcher/src/xvk.wasm` | `clang --target=wasm32 -O2 -mbulk-memory -msimd128 -nostdlib` (`XVK_CLANG`, wasi-sdk) | the patcher page; `builder/build.py` without a C compiler, through the `wasmtime` package |

`TAG20_KERNELS=wasm` makes the command line use the WebAssembly although a compiler is there.

| source | loops | replaces |
|---|---|---|
| `xvk.c` | sound encoder and decoder, resampler, LZ4, arcade frame packer, run length encoder, tile decoders | `tools/snd/adpcm.py`, `tools/snd/resample.py`, `games/mshvsf/tools/tagload/lzb.py`, `games/mvc/tools/ap8/lz4w.py`, `tools/ap/aplib.py`, `tools/nsp.py`, `common/dsp/dsp.py` |
| `d5k.c` | DSM5 sprite encoder and decoder | `pepa.codec.sprite.dsm5` |
| `g4k.c` | G4 frame lists | `pepa.codec.sprite.groups` |
| `t20.c` | voice fit, the parts of scipy the voice tools use | `games/mvc/tools/snd/voicefit.py`, `sndhq.py`, `builder/tag20/scipy_lite.py` |

The tools are not edited. `builder/tag20/kernels.py` (`PATCHES`) replaces their functions when a tool imports the module, and
the Python code stays the reference. There is no fallback: without a library the build stops before it starts, and a numba
function that no kernel replaces stops it with its name.

## After a change of a `.c` file

    cd builder && uv run python -m xvb.ckernels      # library + patcher/src/xvk.wasm + xvk.wasm.src (SHA-1 of the sources)
    uv run python -m pytest tests/test_ckernels.py   # from the repository root: every kernel against its Python reference
    uv run python patcher/make.py                    # the page carries the .wasm

Commit the `.wasm` and `.wasm.src` together with the source. A test fails when they do not belong together.

## A new kernel

Write the loop in one of the sources and mark it with `API`, add the function that calls it to `builder/tag20/kernels.py` and its
module to `PATCHES`, and add a test that gives the same input to the module as it is and to the patched one.
