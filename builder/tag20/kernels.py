"""The compiled kernels behind the tools: C when a compiler is there, the same C as WebAssembly otherwise.

The tools of a 2.0 build run as they are.  Their slow loops are Python or numba functions; install() replaces those
right after the module that defines them was imported, whatever name it was imported under (the module is recognised by
the end of its path).  Two sources: xvk.c, d5k.c, g4k.c, t20.c (builder/xvb/ckernels, patcher/src/xvk.wasm) and the
kernels pepa brings along (pepa/ck).

There is no slow way out.  Without a kernel library the build stops before it starts (KernelError), and a numba function
no kernel replaces stops it with the function's name: numba() below is a stand-in for the numba package whose compiled
functions refuse to run, except the few of PLAIN, which handle little data and run as Python.

reference() leaves everything as in development (numba, numpy); the tests compare both.
"""
import functools
import importlib.machinery
import os
import posixpath
import sys
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.dirname(HERE) not in sys.path: sys.path.insert(0, os.path.dirname(HERE))


class KernelError(RuntimeError):
    code = "kernel"


# numba functions that may run as plain Python: (end of the module's path, function)
PLAIN = set()
_after = None                  # engine.Session: what else happens after a module was imported, f(module, path)
_numba = None                  # the package itself, when something imported it before install()
_raw = None                    # raw(name, outs, *args) of xvk
_pepa = {}                     # the page's WebAssembly of pepa's own kernels: library -> call()
_real_exec = importlib.machinery.SourceFileLoader.exec_module
CALLS = {}                     # record(): numba functions that ran, {(module, function): calls}


# ---------------------------------------------------------------- the library
def backend():
    """-> (raw, what): gcc's library, or patcher/src/xvk.wasm through wasmtime"""
    from xvb import ckernels as CK
    want = os.environ.get("TAG20_KERNELS", "")
    if want != "wasm":
        raw = CK.native_raw()
        if raw: return raw, "C library"
    raw = CK.wasmtime_raw()
    if raw: return raw, "WebAssembly"
    raise KernelError("The builder needs its compiled kernels: install a C compiler (gcc) or `pip install wasmtime`.")


def install(raw=None, pepa=None):
    """every tool module imported from now on runs on `raw` (default: backend()); pepa: in a page, {library of pepa/ck: call()}"""
    global _raw, _pepa, _numba
    what = "page"
    if raw is None: raw, what = backend()
    _raw = raw; _pepa = pepa or {}
    importlib.machinery.SourceFileLoader.exec_module = _exec
    if not getattr(sys.modules.get("numba"), "_tag20", False): _numba = sys.modules.get("numba")
    sys.modules["numba"] = numba()
    from tag20 import scipy_lite
    from xvb import cdrom
    scipy_lite.uninstall(); scipy_lite.install(raw)

    def seal(secs):
        if len(secs): raw("seal_sectors", [0], secs, len(secs))
    cdrom.seal = seal
    return what


def uninstall():
    importlib.machinery.SourceFileLoader.exec_module = _real_exec
    if getattr(sys.modules.get("numba"), "_tag20", False):
        del sys.modules["numba"]
        if _numba: sys.modules["numba"] = _numba                  # (a second import would find its parts loaded and be incomplete)
    from tag20 import scipy_lite
    from xvb import cdrom
    scipy_lite.uninstall(); cdrom.seal = cdrom.seal_py


def _exec(loader, module):
    _real_exec(loader, module); patch(module)


def plain(path):
    """a tool may come in as tools/speed/frame/../../nsp.py: the way sys.path was put together"""
    return posixpath.normpath(path.replace("\\", "/")) if path else ""


def patch(module):
    f = plain(getattr(module, "__file__", None))
    for tail, p in PATCHES.items():
        if f.endswith("/" + tail): p(module, _raw)
    if _after: _after(module, f)


# ---------------------------------------------------------------- numba's stand-in
def numba():
    m = types.ModuleType("numba"); m._tag20 = True; m.__version__ = "0"

    def compiled(f):
        where = f.__module__, f.__qualname__
        file = plain(f.__code__.co_filename)
        if any(file.endswith("/" + tail) and f.__name__ == n for tail, n in PLAIN): return f

        def refuse(*a, **k):
            raise KernelError("no compiled kernel for %s.%s (%s:%d); the builder has no slow replacement for it"
                              % (where + (os.path.basename(file), f.__code__.co_firstlineno)))
        refuse.py_func = f; refuse.__name__ = f.__name__; refuse.__wrapped__ = f
        return refuse

    def njit(*a, **k):
        return compiled(a[0]) if a and callable(a[0]) else compiled
    m.njit = m.jit = njit; m.prange = range
    for n in ("int64", "int32", "uint8", "uint16", "uint32", "uint64", "float64", "boolean"): setattr(m, n, None)
    m.set_num_threads = lambda n: None; m.get_num_threads = lambda: 1
    return m


# ---------------------------------------------------------------- module patches: end of the path -> patch(module, raw)
def _dsm5(m, raw):
    from xvb import ckernels as CK
    CK.Dsm5(raw).install(m)


def _groups(m, raw):
    from xvb import ckernels as CK
    CK.G4(raw).install(m)


def _adpcm(m, raw):
    """tools/snd/adpcm.py and pepa's copy (pepa/systems/ps1/spuadpcm.py): the search encoder and the decoder"""
    import numpy as np
    from xvb import ckernels as CK
    k = CK.SoundKernels(raw)

    def decode(b, nblk, s1, s2, out):
        t = np.zeros(len(out), np.int32); k.snd_decode(b, nblk, s1, s2, t); out[:] = t

    def encode(x, nblk, s1, s2, K, M, B, R, out): k.snd_encode(x, nblk, s1, s2, K, M, B, R, out)
    m._decode_core, m._encode_core = decode, encode


def _resample(m, raw):
    import numpy as np
    from xvb import ckernels as CK
    k = CK.SoundKernels(raw)

    def core(x, n, num, den, D, nout, H, NTAB, P, out):
        t = np.zeros(len(out), np.int32); k.snd_resample(x, n, num, den, D, nout, H, NTAB, P, t); out[:] = t
    m._resample_core = core
    m._pow2_ratio_py = m.pow2_ratio; m.pow2_ratio = pow2_ratio


@functools.lru_cache(None)
def pow2_ratio(k, steps=1536, bits=32):
    """tools/snd/resample.py pow2_ratio: the same exact number, two powers of a big integer instead of 33"""
    if k < 0: raise ValueError("k must be >= 0 (downsampling)")
    den = 1 << bits
    if k == 0: return den, den
    target = 1 << (bits * steps - k); y = int(2.0 ** (bits - k / steps))
    while y ** steps > target: y -= 1
    while (y + 1) ** steps <= target: y += 1
    return y, den


def _sndhq(m, raw):
    """games/mvc/tools/snd/sndhq.py: the SPU's interpolation in C; gs() keeps the grid it builds on every call"""
    import numpy as np
    I32 = np.int32; G = np.ascontiguousarray(m.G, I32); xp = np.arange(len(m._H)) / m._NF

    def play_pcm(pcm, fs):
        step = max(1, int(round(4096 * fs / 44100))); p = np.asarray(pcm, np.int64)
        assert not len(p) or (p.max() < 1 << 31 and p.min() >= -(1 << 31))
        x = np.zeros(len(p) + 4, I32); x[3:3 + len(p)] = p; n = len(p) * 4096 // step; out = np.zeros(n, I32)
        raw("snd_play_pcm", [4], x, len(p), step, G, out, n); return out.astype(np.int64)

    m._play_pcm_py, m._gs_py = m.play_pcm, m.gs
    m._release_py = getattr(m, "release", None)

    def release(gm, a):
        gm = np.ascontiguousarray(gm, np.float64); env = np.zeros(len(gm)); raw("t20_release", [3], gm, len(gm), np.array([a]), env); return env
    m.release = release
    m.play_pcm = play_pcm; m.gs = lambda fn: np.interp(np.asarray(fn, dtype=np.float64), xp, m._H)


def _voicefit(m, raw):
    """games/mvc/tools/snd/voicefit.py project() and improve(): the same search.  The twelve candidates are made in C; the band
    test of quality() can only reject one, so it runs from the best score down until one passes"""
    import numpy as np
    from numpy.fft import irfft, rfft, rfftfreq
    from sndhq import G
    F64 = np.float64; LOW, HIGH = -30000, 30000; k = np.arange(256)
    row = np.stack([G[255 - k], G[511 - k], G[256 + k], G[k]], 1).astype(np.int32).copy()

    def project(ref, rate, count):
        step, taps = m.kernel(rate); out = np.zeros(count); ref = np.ascontiguousarray(ref, F64)
        if raw("t20_project", [6], ref, len(ref), step, np.ascontiguousarray(taps, F64), count, _scratch(9 * 8 * (count + 4)), out):
            raise np.linalg.LinAlgError("voicefit: not positive definite")
        return out

    def bands(err, edges):
        d = np.abs(rfft(err)) ** 2
        return [float(p.sum()) for p in np.split(d, edges)]

    def improve(original, rate, source):
        import sn8build as sn
        import sndhq as hq
        rms = m.rms; wave, offset, kind = source; old_pcm = sn.adpcm.decode(original[16:]).astype(F64)
        old = hq.play_pcm(old_pcm, rate).astype(F64); level = rms(old) if len(old) >= 128 else 0; n, nout = len(old_pcm), len(old)
        if level < 1: return original, None
        step, _ = m.kernel(rate); time = (np.arange(nout) * step / 4096 - 2) * 44100 / rate + offset
        ref = np.interp(time, np.arange(len(wave)), wave, left=0, right=0)
        if rms(ref) < 1: return original, None
        ref *= level / rms(ref); fit = m.project(ref, rate, n); played = hq.play_pcm(np.rint(fit), rate)
        if rms(played) < 1: return original, None
        gain = level / rms(played); ref *= gain; delta = fit * gain - old_pcm
        high = irfft(rfft(delta) * np.clip((rfftfreq(n) - .26) / .18, 0, 1), n)
        before = old - ref; a = rms(before); edges = np.searchsorted(rfftfreq(nout, 1 / 44100), (rate * .15, rate * .35, rate * .5)); x = []

        def judge(square, top, error):                           # quality(), but for the bands -> score or None
            r = np.sqrt(square / nout); b = np.sqrt(error / nout)
            if not .99 * level <= r <= 1.01 * level or top >= 32767 or a == 0 or b >= a * .98: return None
            return float(20 * np.log10(a / max(b, 1e-12)))

        def clean(new):
            if not x: x.extend(bands(before, edges))
            return not any(q > p for p, q in zip(x, bands(new - ref, edges)))
        found = []; stat = np.zeros(4)
        for hf in (1., .5, 0., -.25):
            for mix in (1., .65, .35):
                cand, out = np.zeros(n), np.zeros(nout, np.int32)
                raw("t20_candidate", [10, 11, 12], old_pcm, delta, high, n, np.array([hf, mix, level]), ref, nout, step, row, _scratch(4 * (n + 4)), cand, out, stat)
                if abs(stat[0] - 1) > .005: continue
                score = judge(*stat[1:])
                if score: found.append((score, -len(found), cand, out))
        best = next((c for _, _, c, new in sorted(found, key=lambda f: f[:2], reverse=True) if clean(new)), None)
        if best is None: return original, None
        data = sn.blocks(np.rint(np.clip(best, LOW, HIGH)).astype(np.int64))
        if not m.same_layout(original, data): raise ValueError("voice block layout")
        decoded = sn.adpcm.decode(data[16:]).astype(np.int64)
        if np.max(np.abs(decoded)) >= 32767: return original, None
        new = hq.play_pcm(decoded, rate).astype(F64); score = judge(float((new * new).sum()), np.abs(new).max(), float(((new - ref) ** 2).sum()))
        return (data, (kind, round(score, 4))) if score and clean(new) else (original, None)
    m._improve_py, m._project_py = m.improve, m.project; m.improve, m.project = improve, project


def _ckernels(m, raw):
    """pepa's own kernels: pepa falls back to its Python code without a word, here that is an error"""
    for name, call in _pepa.items(): m.install_wasm(name, call)
    find = m.Lib.raw

    def must(self):
        r = find(self)
        if r is None: raise KernelError("The builder needs the compiled kernel %s of pepa: install a C compiler (gcc) or `pip install wasmtime`." % self.name)
        return r
    m.Lib.raw = must


def _scratch(n):
    from xvb import ckernels as CK
    return CK.Scratch((n + 1023) // 1024)


def _lzb(m, raw):
    from xvb import ckernels as CK
    m._compress_py, m._decompress_py, m._decompress_n_py = m.compress, m.decompress, m.decompress_n
    z = CK.LZB(raw, m); m.compress, m.decompress, m.decompress_n = z.compress, z.decompress, z.decompress_n
    m._seqs_py, m._guard_py, m._inplace_margin_py = m._seqs, m.guard, m.inplace_margin
    m._seqs, m.guard, m.inplace_margin = z.seqs, z.guard, z.inplace_margin


def _blkz(m, raw):
    from xvb import ckernels as CK
    m._overrun_py = m.overrun; m.overrun = CK.LZB(raw, m).overrun


def _xa(m, raw):
    m._decode_sectors_py = m.decode_sectors

    def decode_sectors(data, file=None, chan=None):
        a = np.frombuffer(data, np.uint8); a = a[:len(a) // m.SECTOR * m.SECTOR].reshape(-1, m.SECTOR); s = a[:, 16:24]
        a = a[(s[:, 2] & 4 > 0) & (True if file is None else s[:, 0] == file) & (True if chan is None else s[:, 1] == chan)]
        if not len(a): return 37800, 1, []
        ci = int(a[0, 19])
        if ci & 0x10 or (a[:, 19] & 0x15 != ci & 0x15).any(): raise KernelError("8-bit or mixed CD-XA sound has no kernel")
        out = np.zeros(len(a) * 18 * 8 * 28, np.int16); raw("xa_decode", [3], np.ascontiguousarray(a[:, 24:24 + 18 * 128]), len(a), ci & 1, out)
        return 18900 if ci & 4 else 37800, 2 if ci & 1 else 1, out
    m.decode_sectors = decode_sectors


def _lz4w(m, raw):
    from xvb import ckernels as CK
    m._compress_py, m._decompress_py = m.compress, m.decompress
    z = CK.LZB(raw, m); m.compress, m.decompress = z.compress_w, lambda c, n: z._dec(c, n, 0)
    m._seqs_py, m._inplace_reserve_py = m._seqs, m.inplace_reserve; m._seqs, m.inplace_reserve = z.seqs_w, z.inplace_reserve


def _aplib(m, raw):
    from xvb import ckernels as CK
    m._pack_py, m._rle_encode_py, m._gfx_decode_py = m.pack, m.rle_encode, m.gfx_decode
    a = CK.Arcade(raw, m, None); m.pack, m.rle_encode, m.gfx_decode = a.pack, a.rle_encode, a.gfx_decode


def _nsp(m, raw):
    from xvb import ckernels as CK
    m._decode_all_py = m.NSP.decode_all
    a = CK.Arcade(raw, None, m); m.NSP.decode_all = lambda self: a.decode_all(self)


def _dsp(m, raw):
    """common/dsp/dsp.py: the stock tiles of a file in one call"""
    from xvb import ckernels as CK
    a = CK.Arcade(raw, None, None); model = m.DSP._decode_all_py = m.DSP.decode_all
    m.DSP.decode_all = lambda self: a.decode_tiles(self, self.sec[0], model)


def _tagframes(m, raw):
    """tools/tagframes.py survey(): prints how all 157,080 battles load and stops a build of the tools that got worse.  It
    writes nothing; the recorded image went through it"""
    m.survey = lambda *a, **k: ([], False, 0)


def _hazards(m, raw):
    """hazards(): looks for load delay errors in our compiled code with a disassembler.  The recording did that; the recorded
    code does not change afterwards"""
    if not os.environ.get("TAG20_RECORD"): m.hazards = lambda *a, **k: []


PATCHES = {
    "pepa/core/ckernels.py": _ckernels,
    "pepa/codec/sprite/dsm5.py": _dsm5, "pepa/codec/sprite/groups.py": _groups,
    "snd/adpcm.py": _adpcm,
    "snd/resample.py": _resample, "snd/sndhq.py": _sndhq, "snd/voicefit.py": _voicefit,
    "tagload/lzb.py": _lzb, "ap8/lz4w.py": _lz4w, "tagload/blkz.py": _blkz, "pepa/systems/ps1/xa.py": _xa, "tools/ap/aplib.py": _aplib, "tools/nsp.py": _nsp, "common/dsp/dsp.py": _dsp,
    "tools/tagframes.py": _tagframes,
    "pepa/systems/ps1/codec/toolchain.py": _hazards, "speed/upload/ulib.py": _hazards, "speed/frame/hazard.py": _hazards,
}
