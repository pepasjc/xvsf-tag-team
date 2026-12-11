"""The C kernels (xvk.c): one source, two builds.

  native   xvk.dll / libxvk.so, built with gcc (C:/w64devkit on Windows) on first use, called through ctypes
           (command-line builds: builder/build.py, builder/record)
  browser  patcher/src/xvk.wasm (clang --target=wasm32), called from Pyodide through patcher/src/xvk_wasm.js

Both go through the same adapters below: they turn the Python kernels' calls (builder/xvb/kernels.py, the sound
cores of tools/snd, games/mshvsf/tools/tagload/lzb.py) into calls of the C functions with exact dtypes.  A backend
is one function raw(name, outs, *args): args are ints or contiguous numpy arrays, `outs` the indexes of the arrays
the C function writes (the WebAssembly side copies those back; ctypes works on the arrays in place).

The Python code stays the reference and the fallback; tests/test_ckernels.py compares the two byte for byte.

    python -m xvb.ckernels          build xvk.dll / .so and patcher/src/xvk.wasm
"""
import os, sys, subprocess, ctypes, shutil
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "xvk.c")
SRCS = [SRC, os.path.join(HERE, "msk.c")]               # xvk.c: XvSF (and what MSHvSF shares); msk.c: MSHvSF's own
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
WASM = os.path.join(ROOT, "patcher", "src", "xvk.wasm")
GCC = [os.environ.get("XVK_GCC", ""), "C:/w64devkit/bin/gcc.exe", shutil.which("gcc") or ""]
CLANG = [os.environ.get("XVK_CLANG", ""), "C:/tools/wasi-sdk/bin/clang.exe", "/opt/wasi-sdk/bin/clang"]
I32, U8, F64 = np.int32, np.uint8, np.float64


def _tool(cands):
    return next((c for c in cands if c and os.path.isfile(c)), None)


def native_path():
    d = os.path.join(ROOT, "work", "ckernels")
    return os.path.join(d, "xvk.dll" if os.name == "nt" else "libxvk.so")


def build_native(force=False):
    """-> path of the shared library (rebuilt when xvk.c is newer), or None without a compiler"""
    out = native_path()
    if not force and os.path.isfile(out) and all(os.path.getmtime(out) >= os.path.getmtime(f) for f in SRCS): return out
    gcc = _tool(GCC)
    if not gcc: return None
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp%d" % os.getpid()
    subprocess.run([gcc, "-O3", "-shared", "-fPIC", "-o", tmp] + SRCS, check=True)
    os.replace(tmp, out)
    return out


def build_wasm():
    clang = _tool(CLANG)
    if not clang: raise SystemExit("no clang for wasm32 (C:/tools/wasi-sdk)")
    subprocess.run([clang, "--target=wasm32", "-O2", "-mbulk-memory", "-msimd128", "-nostdlib", "-Wl,--no-entry", "-Wl,--export-dynamic",
                    "-Wl,--export=__heap_base", "-o", WASM] + SRCS, check=True)
    open(WASM + ".src", "w").write(src_sha1() + "\n")          # which xvk.c it was built from (tests/test_ckernels.py)
    return WASM


def src_sha1():
    import hashlib
    return hashlib.sha1(b"".join(open(f, "rb").read().replace(b"\r\n", b"\n") for f in SRCS)).hexdigest()


# ---------------------------------------------------------------- backends
def ctypes_raw(path):
    lib = ctypes.CDLL(path)
    fns = {}

    def raw(name, outs, *args):
        f = fns.get(name)
        if f is None:
            f = fns[name] = getattr(lib, name); f.restype = ctypes.c_int32
        cargs = []
        for a in args:
            if isinstance(a, np.ndarray): cargs.append(ctypes.c_void_p(a.ctypes.data))
            else: cargs.append(ctypes.c_int32(_s32(a)))
        return f(*cargs)
    return raw


def _s32(v):
    v = int(v) & 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def wasm_raw(js_call):
    """js_call(name, outs, *args): patcher/src/xvk_wasm.js call() (numpy arrays arrive as PyProxies)"""
    def raw(name, outs, *args):
        mask = 0
        for i in outs: mask |= 1 << i
        return int(js_call(name, mask, *[a if isinstance(a, np.ndarray) else _s32(a) for a in args]))
    return raw


# ---------------------------------------------------------------- adapters
class _Call:
    """collects converted arguments; arrays the C side writes are converted copies when the caller's dtype differs
    and are written back afterwards"""

    def __init__(self):
        self.args, self.outs, self.back = [], [], []

    def i(self, v):
        self.args.append(int(v)); return self

    def a(self, x, dt):
        self.args.append(np.ascontiguousarray(np.asarray(x).reshape(-1), dt)); return self

    def o(self, x, dt):
        flat = x.reshape(-1) if x.flags.c_contiguous else None
        if flat is not None and flat.dtype == dt: c = flat
        else:
            c = np.ascontiguousarray(x.reshape(-1), dt); self.back.append((x, c))
        self.outs.append(len(self.args)); self.args.append(c); return self

    def run(self, raw, name):
        r = raw(name, self.outs, *self.args)
        for x, c in self.back: x[...] = c.reshape(x.shape)
        return r


def _maxtile(offs):
    o = np.asarray(offs)
    return int(np.diff(o).max()) if len(o) > 1 else 0


def sprite_kernels(raw):
    """the kernels of builder/xvb/kernels.py (kernels.NAMES) on C"""
    def rle_decode_all(mem, base, toff, tn, out, ooff, clen):
        return _Call().a(mem, U8).i(base).a(toff, I32).a(tn, I32).i(len(toff)).o(out, U8).a(ooff, I32).o(clen, I32).run(raw, "rle_decode_all")

    def xvm_parse_acc(S, offs, Ws, tab, ctx, lens, NS, RUNS, pen, choice, hist):
        tmp = np.zeros(4 * (_maxtile(offs) + 1), I32)
        return (_Call().a(S, I32).a(offs, I32).a(Ws, I32).i(len(offs) - 1).a(tab, I32).a(ctx, I32).a(lens, I32).i(NS).a(RUNS, I32)
                .i(len(RUNS)).i(pen).o(choice, I32).o(hist, I32).a(tmp, I32).run(raw, "xvm_parse_acc"))

    def xvm_emit(S, offs, Ws, tab, choice, RUNS, lens, NS, codes, out, ooffs):
        return (_Call().a(S, I32).a(offs, I32).a(Ws, I32).i(len(offs) - 1).a(tab, I32).a(choice, I32).a(RUNS, I32).i(len(RUNS))
                .a(lens, I32).i(NS).a(codes, I32).o(out, U8).o(ooffs, I32).run(raw, "xvm_emit"))

    def xvm_verify(mem, o2, o3, xvm_end, woff, tn, raw_, roff, scratch):
        return (_Call().a(mem, U8).i(o2).i(o3).i(xvm_end).a(woff, I32).a(tn, I32).i(len(tn)).a(raw_, U8).a(roff, I32)
                .a(np.zeros(len(scratch), U8), U8).run(raw, "xvm_verify"))

    def xvh_parse_acc(S, offs, Ws, tab, cq, lens, NS, RUNS, choice, hist):
        tmp = np.zeros(2 * (_maxtile(offs) + 1), I32)
        return (_Call().a(S, I32).a(offs, I32).a(Ws, I32).i(len(offs) - 1).a(tab, I32).a(cq, I32).a(lens, I32).i(NS).a(RUNS, I32)
                .i(len(RUNS)).o(choice, I32).o(hist, I32).a(tmp, I32).run(raw, "xvh_parse_acc"))

    def xvh_emit(S, offs, Ws, tab, choice, RUNS, lens, NS, codes, out, ooffs):
        return (_Call().a(S, I32).a(offs, I32).a(Ws, I32).i(len(offs) - 1).a(tab, I32).a(choice, I32).a(RUNS, I32)
                .a(lens, I32).i(NS).a(codes, I32).o(out, U8).o(ooffs, I32).run(raw, "xvh_emit"))

    def xvh_verify(mem, o2, o3, woff, tn, raw_, roff, RUNS, scratch, rb):
        return (_Call().a(mem, U8).i(o2).i(o3).a(woff, I32).a(tn, I32).i(len(tn)).a(raw_, U8).a(roff, I32).a(RUNS, I32)
                .a(np.zeros(len(scratch), U8), U8).a(np.zeros(max(len(rb), 258), I32), I32).run(raw, "xvh_verify"))

    def hufflens_many(counts, NS, K, limit, lens, work):
        return (_Call().a(counts, I32).i(NS).i(K).i(limit).o(lens, I32).a(np.zeros(8 * NS, I32), I32).run(raw, "hufflens_many"))

    def argsort_np(v, idx, stack):
        return _Call().a(v, F64).i(len(v)).o(idx, I32).a(np.zeros(max(len(stack), 512), I32), I32).run(raw, "argsort_np")

    def cost_argmin(indptr, cols, vals, LT, K, new, cur, acc):
        return (_Call().a(indptr, I32).i(len(indptr) - 1).a(cols, I32).a(vals, F64).a(LT, F64).i(K).o(new, I32).o(cur, F64)
                .a(np.zeros(K, F64), F64).run(raw, "cost_argmin"))
    return dict(rle_decode_all=rle_decode_all, xvm_parse_acc=xvm_parse_acc, xvm_emit=xvm_emit, xvm_verify=xvm_verify,
                xvh_parse_acc=xvh_parse_acc, xvh_emit=xvh_emit, xvh_verify=xvh_verify, hufflens_many=hufflens_many,
                argsort_np=argsort_np, cost_argmin=cost_argmin)


class SoundKernels:
    """snd_decode / snd_encode / snd_resample with the signatures of patcher/src/kernels.js (int32 inputs), for
    builder/xvb/web.py use_js_sound() and install_sound() below"""

    def __init__(self, raw):
        self.raw = raw

    def snd_decode(self, b, nblk, s1, s2, out):
        return _Call().a(b, U8).i(nblk).i(s1).i(s2).o(out, I32).run(self.raw, "snd_decode")

    def snd_encode(self, x, nblk, s1, s2, K, M, B, R, out):
        nw = self.raw("snd_encode_work", [], int(nblk), int(K), int(M), int(B), int(R))
        return (_Call().a(x, I32).i(nblk).i(s1).i(s2).i(K).i(M).i(B).i(R).o(out, U8).a(np.zeros(nw, U8), U8).run(self.raw, "snd_encode"))

    def snd_resample(self, x, n, num, den, D, nout, H, NTAB, P, out):
        c = _Call().a(x, I32).i(n)
        for v in (num, den, D):
            v = int(v); assert 0 < v < 1 << 62
            c.i(v & 0xFFFFFFFF).i(v >> 32)
        return c.i(nout).a(H, I32).i(NTAB).i(P).o(out, I32).run(self.raw, "snd_resample")


def install_sound(sk):
    """tools/snd adpcm/resample numba cores -> C (command line; the page goes through web.use_js_sound)"""
    tools = os.path.join(ROOT, "tools")
    if tools not in sys.path: sys.path.insert(0, tools)
    from snd import adpcm, resample

    def decode_core(b, nblk, s1, s2, out):
        t = np.zeros(len(out), I32); sk.snd_decode(b, nblk, s1, s2, t); out[:] = t

    def encode_core(x, nblk, s1, s2, K, M, B, R, out):
        sk.snd_encode(x, nblk, s1, s2, K, M, B, R, out)

    def resample_core(x, n, num, den, D, nout, H, NTAB, P, out):
        t = np.zeros(len(out), I32); sk.snd_resample(x, n, num, den, D, nout, H, NTAB, P, t); out[:] = t
    adpcm._decode_core, adpcm._encode_core, resample._resample_core = decode_core, encode_core, resample_core


class LZB:
    """lzb.compress / decompress / decompress_n on C (games/mshvsf/tools/tagload/lzb.py: same bytes)"""

    def __init__(self, raw, py):
        self.raw, self.py = raw, py            # py: the lzb module (the reference; fallback for odd arguments)

    def compress(self, d, chain=None):
        d = np.frombuffer(bytes(d), U8)
        n = len(d)
        out = np.zeros(n + n // 255 + 64, U8)
        work = np.zeros(self.raw("lzb_work", [], n), U8)
        k = self.raw("lzb_compress", [3], d, n, int(self.py.CHAIN if chain is None else chain), out, work)
        return out[:k].tobytes()

    def _dec(self, c, n, mode):
        c = np.frombuffer(bytes(c), U8)
        out = np.zeros(n, U8)
        r = self.raw("lzb_decompress", [4], c, len(c), int(n), mode, out)
        assert r == n, "lzb: bad stream"
        return out.tobytes()

    def decompress(self, c, n=None):
        if n is None: return self.py._decompress_py(c)
        return self._dec(c, n, 0)

    def decompress_n(self, c, n):
        return self._dec(c, n, 1)


def install_lzb(raw):
    """the lzb module the XvSF disc step imports (tools/rdzpatch.py: `import lzb`) -> C compress / decompress.
    Patched in place, so every importer sees it; the Python versions stay as _compress_py etc."""
    lzb = _lzb_module()
    if not hasattr(lzb, "_compress_py"):
        lzb._compress_py, lzb._decompress_py, lzb._decompress_n_py = lzb.compress, lzb.decompress, lzb.decompress_n
    z = LZB(raw, lzb)
    lzb.compress, lzb.decompress, lzb.decompress_n = z.compress, z.decompress, z.decompress_n
    return lzb


def _lzb_module():
    if "lzb" in sys.modules: return sys.modules["lzb"]
    d = os.path.join(ROOT, "games", "mshvsf", "tools", "tagload")
    added = d not in sys.path
    if added: sys.path.append(d)
    try: import lzb
    finally:
        if added: sys.path.remove(d)          # (else a game pipeline's own "insert if missing" leaves it behind another game's tagload)
    return lzb


_native = None


def native_raw():
    global _native
    if _native is None:
        p = build_native()
        _native = ctypes_raw(p) if p else False
    return _native or None


def install_native():
    """command line: sprites, sound and LZ4 on the native C build -> True (False: no compiler, nothing changed)"""
    from .. import kernels
    raw = native_raw()
    if not raw: return False
    kernels.set_backend(sprite_kernels(raw))
    install_sound(SoundKernels(raw))
    install_lzb(raw)
    install_arcade(raw)
    return True


if __name__ == "__main__":
    print(build_native(force=True)); print(build_wasm(), os.path.getsize(WASM), "bytes")


# ---------------------------------------------------------------- dual mode: C and the reference on every call
# XVK_DUAL=1 (builder/tests/check_ckernels.py): every kernel call runs the reference (numba, or the Python code) AND
# the C build on copies of the same inputs, and the outputs are compared byte for byte; a difference raises.
# DUAL counts the calls compared per kernel.
DUAL = {}
SPRITE_OUTS = dict(rle_decode_all=(4, 6), xvm_parse_acc=(9, 10), xvm_emit=(9, 10), xvm_verify=(), xvh_parse_acc=(8, 9),
                   xvh_emit=(9, 10), xvh_verify=(), hufflens_many=(4,), argsort_np=(1,), cost_argmin=(5, 6))


def _same(name, a, b):
    if isinstance(a, np.ndarray):
        if a.shape != b.shape or a.dtype != b.dtype or not np.array_equal(a, b):
            raise AssertionError("C kernel %s differs from the reference" % name)
    elif a != b:
        raise AssertionError("C kernel %s differs from the reference: %r != %r" % (name, a, b))


def _dual(name, ref, cf, outs, ret=True):
    """ret=False: the return values are not compared (the sound cores: numba's decode returns its state, which no
    caller uses)"""
    def call(*args):
        cargs = list(args)
        for i in outs: cargs[i] = np.array(args[i], copy=True)
        r1 = ref(*args); r2 = cf(*cargs)
        if ret: _same(name, r1, r2)
        for i in outs: _same(name, args[i], cargs[i])
        DUAL[name] = DUAL.get(name, 0) + 1
        return r1
    return call


def dual_sprite_kernels(ref, c):
    return {n: _dual(n, ref[n], c[n], SPRITE_OUTS[n]) for n in SPRITE_OUTS}


def install_dual():
    """command line, XVK_DUAL=1: as install_native, with every call checked against the reference"""
    from .. import kernels
    raw = native_raw()
    if not raw: raise SystemExit("XVK_DUAL=1: no C compiler")
    try:
        kernels.set_backend("numba")
    except Exception:
        kernels.set_backend("python")
    ref = {n: getattr(kernels, n) for n in kernels.NAMES}
    kernels.set_backend(dual_sprite_kernels(ref, sprite_kernels(raw)))
    tools = os.path.join(ROOT, "tools")
    if tools not in sys.path: sys.path.insert(0, tools)
    from snd import adpcm, resample
    if not hasattr(adpcm, "_ref_cores"):
        adpcm._ref_cores = (adpcm._decode_core, adpcm._encode_core, resample._resample_core)
    rdec, renc, rres = adpcm._ref_cores
    install_sound(SoundKernels(raw))
    adpcm._decode_core = _dual("snd_decode", rdec, adpcm._decode_core, (4,), False)
    adpcm._encode_core = _dual("snd_encode", renc, adpcm._encode_core, (8,), False)
    resample._resample_core = _dual("snd_resample", rres, resample._resample_core, (9,), False)
    lzb = install_lzb(raw)
    cz, cd, cdn = lzb.compress, lzb.decompress, lzb.decompress_n
    lzb.compress = _dual("lzb_compress", lzb._compress_py, cz, ())
    lzb.decompress = _dual("lzb_decompress", lzb._decompress_py, cd, ())
    lzb.decompress_n = _dual("lzb_decompress_n", lzb._decompress_n_py, cdn, ())
    a = install_arcade(raw)
    aplib, nsp = a.ap, a.nsp
    aplib.pack = _dual("ap_pack", aplib._pack_py, a.pack, ())
    aplib.rle_encode = _dual("ap_rle_encode", aplib._rle_encode_py, a.rle_encode, ())
    aplib.gfx_decode = _dual("ap_gfx_decode", aplib._gfx_decode_py, a.gfx_decode, ())

    def dec_dual(self):
        t2 = [_tile_copy(t) for t in self.tiles]
        nsp._decode_all_py(self)
        other = type("N", (), {})(); other.tiles = t2; other.sec = self.sec
        a.decode_all(other)
        for x, y in zip(self.tiles, t2):
            if (x.raw, x.clen, x.over) != (y.raw, y.clen, y.over): raise AssertionError("C kernel nsp_decode_all differs from the reference")
        DUAL["nsp_decode_all"] = DUAL.get("nsp_decode_all", 0) + 1
        return self.tiles
    nsp.NSP.decode_all = dec_dual
    return True


def _tile_copy(t):
    c = type(t)()
    for k in type(t).__slots__: setattr(c, k, getattr(t, k))
    return c


def install_cli():
    """the command-line builders' choice (builder/xvb/pipeline.py): XVK_BACKEND=c (default: C when a compiler is
    there, else numba / Python as before), numba, python; XVK_DUAL=1 checks C against the reference on every call.
    -> the backend name in use"""
    if sys.platform == "emscripten": return None              # the page installs its own (web.py)
    if os.environ.get("XVK_DUAL") == "1":
        install_dual(); return "c+reference"
    want = os.environ.get("XVK_BACKEND", "c")
    if want == "c" and install_native(): return "c"
    return None


# ---------------------------------------------------------------- 8 MB arcade frames (tools/ap: build8.py's libraries)
class Arcade:
    """aplib.pack / rle_encode / gfx_decode and nsp.NSP.decode_all on C, same results (tests/test_ckernels.py)"""

    def __init__(self, raw, aplib, nsp):
        self.raw, self.ap, self.nsp = raw, aplib, nsp

    def pack(self, blocks, maxw=None, maxh=None):
        ap = self.ap
        maxw = ap.MAXW if maxw is None else maxw; maxh = ap.MAXH if maxh is None else maxh
        if not blocks: return ap._pack_py(blocks, maxw, maxh)
        order = sorted(range(len(blocks)), key=lambda i: (-blocks[i][1], -blocks[i][0], i))
        nb = len(blocks)
        w = np.array([b[0] for b in blocks], I32); h = np.array([b[1] for b in blocks], I32)
        out = np.zeros(3 + 2 * nb, I32)
        self.raw("ap_pack", [8], w, h, np.array(order, I32), nb, int(maxw), int(maxh), np.zeros(64 * max(int(maxw), 1) + 64, U8),
                 np.zeros(2 * nb, I32), out)
        if not out[0]: return None
        pos = [None if out[3 + 2 * i] < 0 else (int(out[3 + 2 * i]), int(out[4 + 2 * i])) for i in range(nb)]
        return (int(out[1]), int(out[2]), pos)

    def rle_encode(self, raw):
        a = np.frombuffer(bytes(raw), U8); n = len(a)
        out = np.zeros(n + n // 16 + 16, U8)
        k = self.raw("ap_rle_encode", [2], a, n, out)
        return out[:k].tobytes()

    def decode_all(self, nspobj):
        ts = [t for t in nspobj.tiles if t.raw is None]
        if not ts: return nspobj.tiles
        s2 = np.frombuffer(nspobj.sec[2], U8)
        toff = np.array([t.off for t in ts], I32); tn = np.array([t.wb * t.h for t in ts], I32)
        ooff = np.zeros(len(ts), I32); ooff[1:] = np.cumsum(tn)[:-1]
        out = np.zeros(int(tn.sum()) + 1, U8); clen = np.zeros(len(ts), I32); over = np.zeros(len(ts), I32)
        r = self.raw("nsp_decode_all", [5, 7, 8], s2, len(s2), toff, tn, len(ts), out, ooff, clen, over)
        if r != 0: return self.nsp._decode_all_py(nspobj)              # a tile runs past the data: the model raises
        for i, t in enumerate(ts):
            o = int(ooff[i]); t.raw = out[o:o + int(tn[i])].tobytes(); t.clen = int(clen[i]); t.over = int(over[i])
        return nspobj.tiles

    def gfx_decode(self, read):
        """aplib.gfx_decode with its unsh() step in C"""
        out = np.zeros(0x2000000, dtype=np.uint8)
        for base, names in ((0, ("13m", "15m", "17m", "19m")), (0x1000000, ("14m", "16m", "18m", "20m"))):
            for k, n in enumerate(names):
                d = np.frombuffer(read(n), dtype=np.uint8)
                out[base + 2 * k + 0:base + 0x1000000:8] = d[0::2]
                out[base + 2 * k + 1:base + 0x1000000:8] = d[1::2]
        bank = 0x200000 // 8
        r = self.raw("ap_unsh", [0], out, len(out) // 8, bank, np.zeros(8 * bank, U8), np.zeros(bank, I32), np.zeros(bank, I32))
        assert r == 0
        g = out.reshape(-1, 16, 2, 4)
        bits = np.unpackbits(g, axis=3).reshape(-1, 16, 2, 4, 8)
        px = (bits[:, :, :, 3] << 3) | (bits[:, :, :, 2] << 2) | (bits[:, :, :, 1] << 1) | bits[:, :, :, 0]
        return px.reshape(-1, 16, 16).astype(np.uint8)


def _ap_modules():
    for p in (os.path.join(ROOT, "tools"), os.path.join(ROOT, "tools", "ap")):
        if p not in sys.path: sys.path.insert(0, p)
    import aplib, nsp
    return aplib, nsp


def install_arcade(raw):
    """tools/ap/aplib.py pack / rle_encode / gfx_decode and tools/nsp.py NSP.decode_all -> C (patched in place: the
    module functions build8.py, dirbuild.py, eff2build.py call; the Python ones stay as _*_py)"""
    aplib, nsp = _ap_modules()
    if not hasattr(aplib, "_pack_py"):
        aplib._pack_py, aplib._rle_encode_py, aplib._gfx_decode_py = aplib.pack, aplib.rle_encode, aplib.gfx_decode
        nsp._decode_all_py = nsp.NSP.decode_all
    a = Arcade(raw, aplib, nsp)
    aplib.pack, aplib.rle_encode, aplib.gfx_decode = a.pack, a.rle_encode, a.gfx_decode
    nsp.NSP.decode_all = lambda self: a.decode_all(self)
    return a


# ---------------------------------------------------------------- MSHvSF sprite encoders (builder/mshb/kernels.py; msk.c)
MSH_OUTS = dict(dsp_rle_all=(4, 6, 7), dsm_emit=(9, 10), dsm_verify=(), dsh_emit=(13, 14), dsh_verify=(), cost_argmin_bb=(6, 7),
                d2_hufflens=(4,), d2_verify=(), d2_assign=(5,), d2_merge=(0, 4, 5))


def msh_kernels(raw):
    def dsp_rle_all(mem, base, toff, tn, out, ooff, clen, wlen):
        return (_Call().a(mem, U8).i(base).a(toff, I32).a(tn, I32).i(len(toff)).o(out, U8).a(ooff, I32).o(clen, I32).o(wlen, I32)
                .run(raw, "msk_dsp_rle_all"))

    def dsm_emit(S, offs, Ws, tab, choice, RUNS, lens, NS, codes, out, ooffs):
        return (_Call().a(S, I32).a(offs, I32).a(Ws, I32).i(len(Ws)).a(tab, I32).a(choice, I32).a(RUNS, I32).i(len(RUNS))
                .a(lens, I32).i(NS).a(codes, I32).o(out, U8).o(ooffs, I32).run(raw, "msk_dsm_emit"))

    def dsm_verify(mem, end, woff, tn, raw_, roff, scratch):
        return (_Call().a(mem, U8).i(end).a(woff, I32).a(tn, I32).i(len(woff)).a(raw_, U8).a(roff, I32)
                .a(np.zeros(len(scratch), U8), U8).run(raw, "msk_dsm_verify"))

    def dsh_emit(S, offs, Ws, tab, choice, RUNS, lens, NS, codes, hv, hl, tail, toff, out, ooffs):
        hv = np.asarray(hv); assert len(hv) == 0 or (int(np.max(hv)) < 1 << 31 and int(np.min(hv)) >= 0)
        return (_Call().a(S, I32).a(offs, I32).a(Ws, I32).i(len(Ws)).a(tab, I32).a(choice, I32).a(RUNS, I32)
                .a(lens, I32).i(NS).a(codes, I32).a(hv, I32).a(hl, I32).a(tail, I32).a(toff, I32).o(out, U8).o(ooffs, I32)
                .run(raw, "msk_dsh_emit"))

    def dsh_verify(mem, end, woff, tn, want, wofs, RUNS, scratch, rb):
        return (_Call().a(mem, U8).i(end).a(woff, I32).a(tn, I32).i(len(woff)).a(want, U8).a(wofs, I32).a(RUNS, I32)
                .a(np.zeros(len(scratch), U8), U8).a(np.zeros(max(len(rb), 260), I32), I32).run(raw, "msk_dsh_verify"))

    def cost_argmin_bb(indptr, cols, vals, LT, K, hint, new, cur, bj, acc):
        return (_Call().a(indptr, I32).i(len(indptr) - 1).a(cols, I32).a(vals, I32).a(LT, U8).i(K).a(hint, I32).o(new, I32).o(cur, I32)
                .a(np.zeros(max(len(bj), 1), I32), I32).a(np.zeros(K, I32), I32).run(raw, "msk_cost_argmin_dense"))   # (same answer as _bb; SIMD)
    def d2_hufflens(counts, NS, K, limit, lens, work):
        c = np.asarray(counts)
        assert len(c) == 0 or (int(c.max()) < 1 << 30 and int(c.min()) >= 0)
        return (_Call().a(c, I32).i(NS).i(K).i(limit).o(lens, U8).a(np.zeros(12 * NS, I32), I32).run(raw, "msk_d2_hufflens"))

    def d2_verify(mem, end, woff, tn, raw_, roff, scratch):
        return (_Call().a(mem, U8).i(end).a(woff, I32).a(tn, I32).i(len(woff)).a(raw_, U8).a(roff, I32)
                .a(np.zeros(len(scratch), U8), U8).run(raw, "msk_d2_verify"))

    def d2_assign(C, K0, NS, H, nr, lab, Lw, tmp):
        return (_Call().a(C, F64).i(K0).i(NS).a(H, F64).i(nr).o(lab, I32).a(np.zeros(K0 * NS, F64), F64).a(np.zeros(NS, F64), F64)
                .run(raw, "msk_d2_assign"))

    def d2_merge(C, K0, NS, K, alive, lab, nlab, Mx, E, rmin, rarg, tmp):
        return (_Call().o(C, F64).i(K0).i(NS).i(K).o(alive, I32).o(lab, I32).i(nlab).a(np.zeros(K0 * K0, F64), F64)
                .a(np.zeros(K0, F64), F64).a(np.zeros(K0, F64), F64).a(np.zeros(K0, I32), I32).a(np.zeros(NS, F64), F64)
                .run(raw, "msk_d2_merge"))
    return dict(dsp_rle_all=dsp_rle_all, dsm_emit=dsm_emit, dsm_verify=dsm_verify, dsh_emit=dsh_emit, dsh_verify=dsh_verify,
                cost_argmin_bb=cost_argmin_bb, d2_hufflens=d2_hufflens, d2_verify=d2_verify, d2_assign=d2_assign, d2_merge=d2_merge)


def install_msh(raw, dual=False):
    """mshb.kernels (and the xvb kernels it uses) -> C; dual: every call checked against numba / Python"""
    from mshb import kernels as MK
    from .. import kernels as XK
    m, x = msh_kernels(raw), sprite_kernels(raw)
    if dual:
        try: MK.set_backend("numba")
        except Exception: MK.set_backend("python")
        mref = {n: getattr(MK, n) for n in MK.NAMES}; xref = {n: getattr(XK, n) for n in XK.NAMES}
        m = {n: _dual("msk_" + n, mref[n], m[n], MSH_OUTS[n]) for n in MK.NAMES}
        x = dual_sprite_kernels(xref, x)
    MK.set_backend(m, x)
    return MK
