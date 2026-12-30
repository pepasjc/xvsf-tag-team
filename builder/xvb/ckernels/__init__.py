"""The C kernels: one source, two builds.

  native   xvk.dll / libxvk.so, built with gcc (C:/w64devkit on Windows) on first use, called through ctypes
           (the command line: builder/build.py, builder/record/rec20.py)
  browser  patcher/src/xvk.wasm (clang --target=wasm32), called from Pyodide through patcher/src/xvk_wasm.js, or through
           the wasmtime package on a command line without a C compiler

Sources: xvk.c (sound, LZ4, arcade frames), d5k.c (DSM5), g4k.c (G4 frame lists), t20.c (voice fit).  The classes below turn
the tools' calls into calls of the C functions with exact dtypes; builder/tag20/kernels.py puts them in the place of the
tools' own loops.  A backend is one function raw(name, outs, *args): args are ints or contiguous numpy arrays, `outs` the
indexes of the arrays the C function writes (the WebAssembly side copies those back; ctypes works on the arrays in place).

The Python code of the tools is the reference: tests/test_ckernels.py compares both builds with it, byte for byte.

    python -m xvb.ckernels          (in builder/) build xvk.dll / .so and patcher/src/xvk.wasm
"""
import os, sys, subprocess, ctypes, shutil
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRCS = [os.path.join(HERE, n) for n in ("xvk.c", "d5k.c", "g4k.c", "t20.c")]
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
WASM = os.path.join(ROOT, "patcher", "src", "xvk.wasm")
GCC = [os.environ.get("XVK_GCC", ""), "C:/w64devkit/bin/gcc.exe", shutil.which("gcc") or ""]
CLANG = [os.environ.get("XVK_CLANG", ""), "C:/tools/wasi-sdk/bin/clang.exe", "/opt/wasi-sdk/bin/clang"]
I32, U8, F64 = np.int32, np.uint8, np.float64


def _tool(cands):
    return next((c for c in cands if c and os.path.isfile(c)), None)


def native_path():
    """one file per source state: a library another build has loaded cannot be replaced on Windows"""
    return os.path.join(ROOT, "work", "ckernels", "xvk_%s.%s" % (src_sha1()[:12], "dll" if os.name == "nt" else "so"))


def build_native(force=False):
    """-> path of the shared library of the current sources, or None without a compiler"""
    out = native_path()
    if os.path.isfile(out): return out
    gcc = _tool(GCC)
    if not gcc: return None
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp%d" % os.getpid()
    subprocess.run([gcc, "-O3", "-shared", "-fPIC", "-ffp-contract=off", "-Wno-stringop-overflow", "-o", tmp] + SRCS, check=True)
    try: os.replace(tmp, out)
    except OSError: os.remove(tmp)                        # (another process was first and has it loaded)
    return out


def build_wasm():
    clang = _tool(CLANG)
    if not clang: raise SystemExit("no clang for wasm32 (C:/tools/wasi-sdk)")
    subprocess.run([clang, "--target=wasm32", "-O2", "-mbulk-memory", "-msimd128", "-nostdlib", "-Wl,--no-entry", "-Wl,--export-dynamic", "-Wl,-z,stack-size=1048576",
                    "-Wl,--export=__heap_base", "-o", WASM] + SRCS, check=True)
    open(WASM + ".src", "w").write(src_sha1() + "\n")          # the sources it was built from (wasm_fresh)
    return WASM


def wasm_fresh():
    """patcher/src/xvk.wasm was built from the C sources as they are"""
    if not os.path.isfile(WASM) or not os.path.isfile(WASM + ".src"): return False
    with open(WASM + ".src") as f: return f.read().strip() == src_sha1()


def src_sha1():
    import hashlib
    return hashlib.sha1(b"".join(open(f, "rb").read().replace(b"\r\n", b"\n") for f in SRCS)).hexdigest()


# ---------------------------------------------------------------- backends
class Scratch:
    """a work area of `kib` KiB the C function gets without its content being copied either way"""

    def __init__(self, kib): self.kib = int(kib)


def ctypes_raw(path):
    lib = ctypes.CDLL(path)
    fns = {}

    def raw(name, outs, *args):
        f = fns.get(name)
        if f is None:
            f = fns[name] = getattr(lib, name); f.restype = ctypes.c_int32
        cargs = []; keep = []
        for a in args:
            if isinstance(a, Scratch): keep.append(np.empty(a.kib << 10, U8)); a = keep[-1]
            if isinstance(a, np.ndarray): cargs.append(ctypes.c_void_p(a.ctypes.data))
            else: cargs.append(ctypes.c_int32(_s32(a)))
        return f(*cargs)
    return raw


def wasmtime_raw(path=WASM):
    """patcher/src/xvk.wasm through the wasmtime package (a command line without a C compiler); None without either"""
    if not os.path.isfile(path): return None
    try: import wasmtime
    except ImportError: return None
    engine = wasmtime.Engine(); store = wasmtime.Store(engine)
    ex = wasmtime.Instance(store, wasmtime.Module.from_file(engine, path), []).exports(store)
    mem = ex["memory"]; base = (ex["__heap_base"].value(store) + 7) & ~7

    def raw(name, outs, *args):
        need, at = base, []
        for a in args:
            at.append(need)
            if isinstance(a, np.ndarray): need += (a.nbytes + 7) & ~7
            elif isinstance(a, Scratch): need += a.kib << 10
        short = need - mem.data_len(store)
        if short > 0: mem.grow(store, -(-short // 65536))
        p = ctypes.addressof(mem.data_ptr(store).contents); cargs = []
        for a, o in zip(args, at):
            if isinstance(a, np.ndarray): ctypes.memmove(p + o, a.ctypes.data, a.nbytes)
            cargs.append(o if isinstance(a, (np.ndarray, Scratch)) else _s32(a))
        r = ex[name](store, *cargs)
        p = ctypes.addressof(mem.data_ptr(store).contents)
        for i in outs: ctypes.memmove(args[i].ctypes.data, p + at[i], args[i].nbytes)
        return r
    return raw


def _s32(v):
    v = int(v) & 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def wasm_raw(js_call):
    """js_call(name, outs, *args): patcher/src/xvk_wasm.js call() (numpy arrays arrive as PyProxies)"""
    def raw(name, outs, *args):
        mask = 0
        for i in outs: mask |= 1 << i
        return int(js_call(name, mask, *["scratch:%d" % a.kib if isinstance(a, Scratch) else a if isinstance(a, np.ndarray) else _s32(a) for a in args]))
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


class SoundKernels:
    """the loops of tools/snd/adpcm.py and tools/snd/resample.py (int32 inputs)"""

    def __init__(self, raw):
        self.raw = raw

    def snd_decode(self, b, nblk, s1, s2, out):
        return _Call().a(b, U8).i(nblk).i(s1).i(s2).o(out, I32).run(self.raw, "snd_decode")

    def snd_encode(self, x, nblk, s1, s2, K, M, B, R, out):
        MADE["samples"] += 1; nw = self.raw("snd_encode_work", [], int(nblk), int(K), int(M), int(B), int(R))
        return (_Call().a(x, I32).i(nblk).i(s1).i(s2).i(K).i(M).i(B).i(R).o(out, U8).a(np.zeros(nw, U8), U8).run(self.raw, "snd_encode"))

    def snd_resample(self, x, n, num, den, D, nout, H, NTAB, P, out):
        c = _Call().a(x, I32).i(n)
        for v in (num, den, D):
            v = int(v); assert 0 < v < 1 << 62
            c.i(v & 0xFFFFFFFF).i(v >> 32)
        return c.i(nout).a(H, I32).i(NTAB).i(P).o(out, I32).run(self.raw, "snd_resample")


class LZB:
    """lzb.compress / decompress / decompress_n on C (games/mshvsf/tools/tagload/lzb.py: same bytes)"""

    def __init__(self, raw, py):
        self.raw, self.py = raw, py            # py: the lzb module (the reference; fallback for odd arguments)

    def compress(self, d, chain=None, start=0):
        d = np.frombuffer(bytes(d), U8)
        n = len(d)
        out = np.zeros(n + n // 255 + 64, U8)
        work = np.zeros(self.raw("lzb_work", [], n), U8)
        k = self.raw("lzb_compress", [3], d, n, int(self.py.CHAIN if chain is None else chain), out, work, int(start))
        return out[:k].tobytes()

    def _dec(self, c, n, mode, prefix=b""):
        c = np.frombuffer(bytes(c), U8)
        out = np.zeros(n, U8); out[:len(prefix)] = np.frombuffer(bytes(prefix), U8)
        r = self.raw("lzb_decompress", [4], c, len(c), int(n), mode, out, len(prefix))
        assert r == n, "lzb: bad stream"
        return out.tobytes()

    def decompress(self, c, n=None, prefix=b""):
        if not c: return bytes(prefix)
        if n is None:
            n = self.raw("lzb_length", [], np.frombuffer(bytes(c), U8), len(c)); assert n >= 0, "lzb: bad stream"
            n += len(prefix)
        return self._dec(c, n, 0, prefix)

    def decompress_n(self, c, n):
        return self._dec(c, n, 1)

    def table(self, c):
        """lz_seqs(): columns start, literals at, literals, match length or 0, end, output before the sequence"""
        z = np.frombuffer(bytes(c), U8); t = np.zeros((len(z) // 3 + 2, 6), I32); k = self.raw("lz_seqs", [2], z, len(z), t) if len(z) else 0
        assert k >= 0, "lz4: bad stream"
        return t[:k].T

    def seqs(self, c):
        t = self.table(c); return list(zip(t[0].tolist(), t[5].tolist()))

    def guard(self, c): return int(np.diff(self.table(c)[0], append=len(c)).max())

    def inplace_margin(self, c, size):
        _, at, ll, ml, end, op = self.table(c); base = size - len(c); worst = -size
        if len(at):
            m = ml > 0; worst = max(worst, int((op - base - at).max()), *([int((op + ll + ml - base - end)[m].max())] if m.any() else []))
        assert (int(op[-1] + ll[-1] + ml[-1]) if len(at) else 0) == size
        return worst

    def overrun(self, streams, end):
        """games/mvc/tools/tagload/blkz.py overrun()"""
        ip0, worst = end - sum(len(c) for c, _, _ in streams), -end
        for c, at, size in streams:
            t = self.table(c); worst = max(worst, at + size - (ip0 + len(c)), *([at - ip0 + int((t[5] - t[0]).max())] if len(t[0]) else [])); ip0 += len(c)
        return worst

    def seqs_w(self, z):
        """games/mvc/tools/ap8/lz4w.py _seqs(): (literals at, literals, offset, match length, end)"""
        for _, at, ll, ml, end, _ in self.table(z).T.tolist(): yield at, ll, z[at + ll] | z[at + ll + 1] << 8 if ml else 0, ml, end

    def inplace_reserve(self, z, n):
        _, _, ll, ml, end, op = self.table(z); return max(n, len(z) + max(0, int((op + ll + ml - end).max()) if len(op) else 0))

    def compress_w(self, data, depth=48):
        """games/mvc/tools/ap8/lz4w.py compress()"""
        d = np.frombuffer(bytes(data), U8); n = len(d); out = np.zeros(n + n // 255 + 64, U8); work = np.zeros(self.raw("lzb_work", [], n), U8)
        return out[:self.raw("lz4w_compress", [3], d, n, int(depth), out, work)].tobytes()


MADE = {"sprites": 0, "samples": 0}          # sprite files and samples encoded in this process (rec20.py watches the steps without jobs)


class Dsm5:
    """the DSM5 encoder and decoder (d5k.c) with the interface of pepa.codec.sprite.dsm5"""

    def __init__(self, raw): self.raw = raw

    def encode(self, tiles, Ks=None, pens=None, *, Km=8, weight=1.0):
        """-> (section, tile offsets, stats): the same bytes as pepa.codec.sprite.dsm5.encode"""
        tiles = tuple(tiles); MADE["sprites"] += 1
        if not tiles: raise ValueError("expected at least one tile")
        if any(t.width_bytes % 2 for t in tiles): raise ValueError("DSM5 rows are a whole number of halfwords")
        Ks = tuple(Ks or (48, 32, 64))
        heaviest = {}
        for t, w in zip(tiles, np.broadcast_to(np.asarray(weight, F64), len(tiles)).tolist()):
            heaviest[t] = max(heaviest.get(t, 0.0), w)
        w16 = np.array(list(heaviest.values()), F64) * 16
        if not ((w16 == np.round(w16)) & (w16 >= 0) & (w16 < 1 << 12)).all(): raise ValueError("weights: 0 to 255, in steps of 1/16")
        uniq = list(heaviest)
        pix = np.frombuffer(b"".join(t.data for t in uniq), U8)
        wb = np.array([t.width_bytes for t in uniq], I32); n = np.array([len(t.data) for t in uniq], I32)
        rows = int((n // wb * ((wb + 7) // 8)).sum()); kib = self.raw("d5_work", [], rows, len(uniq), max(Ks))
        out = np.zeros(2 * len(pix) + (1 << 18), U8); off = np.zeros(len(uniq), I32); stat = np.zeros(6, I32)
        r = self.raw("d5_encode", [8, 10, 11], pix, wb, n, len(uniq), w16.astype(I32), np.array(Ks, I32), len(Ks), int(Km),
                     out, len(out), off, stat, Scratch(kib), kib)
        if r < 0: raise ValueError("DSM5 encoder: error %d" % r)
        at = dict(zip(uniq, off.tolist()))
        return out[:r].tobytes(), tuple(at[t] for t in tiles), dict(K=int(stat[0]), model=int(stat[1]), reversed=int(stat[2]), literals=int(stat[3]))

    def decode(self, data, offsets, shapes):
        """-> [bytes per tile]; the checks of dsm5.decode_section"""
        size = np.array([n for _, n in shapes], I32); src = np.array(offsets, I32); mem = np.frombuffer(bytes(data) + bytes(16), U8)
        if len(src) != len(size) or (src < 0).any() or (src >= len(data)).any(): raise ValueError("invalid tile offset or dimensions")
        if any((data[o] & 127) * 2 != w or n <= 0 or n % w for o, (w, n) in zip(offsets, shapes)): raise ValueError("invalid tile offset or dimensions")
        out = np.zeros(int(size.sum()) + 1, U8)
        if self.raw("d5_decode", [5], mem, len(mem), src, size, len(src), out): raise ValueError("tile stream extends beyond section")
        b = out.tobytes(); at = np.concatenate([[0], np.cumsum(size)]).tolist()
        return [b[x:y] for x, y in zip(at, at[1:])]

    def install(self, m):
        """m: a loaded pepa.codec.sprite.dsm5; its encode / decode_section run in C from now on"""
        if hasattr(m, "_encode_py"): return
        m._encode_py, m._decode_section_py = m.encode, m.decode_section

        def encode(tiles, Ks=None, pens=None, *, Km=8, weight=1.0):
            tiles = tuple(tiles)
            data, off, stats = self.encode(tiles, Ks, pens, Km=Km, weight=weight)
            return m.Encoded(data, off, tuple((t.width_bytes, len(t.data)) for t in tiles), stats)

        def decode_section(data, offsets, shapes):
            offsets, shapes = list(offsets), list(shapes)
            if len(offsets) != len(shapes): raise ValueError("as many offsets as shapes")
            if data[:4] != m.MAGIC or m.struct.unpack_from("<I", data, 4)[0] != len(data): raise ValueError("wrong pixel format or section size")
            m._model_end(data)
            return [m.Tile(b, w) for b, (w, _) in zip(self.decode(data, offsets, shapes), shapes)]
        m.encode, m.decode_section = encode, decode_section
        m.Format.encode, m.Format.decode_section = staticmethod(encode), staticmethod(decode_section)


class G4:
    """the G4 frame lists (g4k.c): pepa.codec.sprite.groups _pack / _unpack for g4; same bytes"""

    def __init__(self, raw): self.raw = raw

    def pack(self, sec, starts=None):
        """-> bytes, or None: this section cannot be packed"""
        s = np.frombuffer(bytes(sec) + b"\0", U8); n = len(sec); st = np.array(list(starts) if starts is not None else [0], I32)
        if n > 65535: return None
        out = np.zeros(65536 * 3 + n, U8); kib = self.raw("g4_work", [], n)
        r = self.raw("g4_pack", [4], s, n, st, -1 if starts is None else len(st), out, len(out), Scratch(kib), kib)
        return out[:r].tobytes() if r >= 0 else None

    def unpack(self, data):
        d = np.frombuffer(bytes(data) + bytes(4), U8); out = np.zeros(65536 + 16, U8)
        r = self.raw("g4_unpack", [2], d, len(data), out, len(out), Scratch(4 * 65536 * 4 >> 10))
        return out[:r].tobytes() if r >= 0 else None

    def install(self, m):
        """m: a loaded pepa.codec.sprite.groups.  A section the C code refuses goes to the Python version for its message"""
        if hasattr(m, "_pack_py"): return
        m._pack_py, m._unpack_py = m._pack, m._unpack

        def pack(fmt, sec, starts):
            r = self.pack(sec, starts) if fmt == m.g4 else None
            return m._pack_py(fmt, sec, starts) if r is None else r

        def unpack(fmt, data):
            r = self.unpack(data) if fmt == m.g4 else None
            return m._unpack_py(fmt, data) if r is None else r
        m._pack, m._unpack = pack, unpack


_native = None


def native_raw():
    global _native
    if _native is None:
        p = build_native()
        _native = ctypes_raw(p) if p else False
    return _native or None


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

    def decode_all(self, nspobj): return self.decode_tiles(nspobj, nspobj.sec[2], self.nsp._decode_all_py)

    def decode_tiles(self, nspobj, pixels, model):
        """nsp.NSP.decode_all and dsp.DSP.decode_all: the same byte code in another section"""
        ts = [t for t in nspobj.tiles if t.raw is None]
        if not ts: return nspobj.tiles
        s2 = np.frombuffer(pixels, U8)
        toff = np.array([t.off for t in ts], I32); tn = np.array([t.wb * t.h for t in ts], I32)
        ooff = np.zeros(len(ts), I32); ooff[1:] = np.cumsum(tn)[:-1]
        out = np.zeros(int(tn.sum()) + 1, U8); clen = np.zeros(len(ts), I32); over = np.zeros(len(ts), I32)
        r = self.raw("nsp_decode_all", [5, 7, 8], s2, len(s2), toff, tn, len(ts), out, ooff, clen, over)
        if r != 0: return model(nspobj)              # a tile runs past the data: the model raises
        for i, t in enumerate(ts):
            o = int(ooff[i]); t.raw = out[o:o + int(tn[i])].tobytes(); t.clen = int(clen[i]); t.over = int(over[i])
        return nspobj.tiles

    def gfx_decode(self, read):
        """aplib.gfx_decode, one bank of 2 MB after the other: little more memory than the result"""
        bank = 0x200000; tiles = np.empty((0x4000000,), U8); tmp, perm, t = np.zeros(bank, U8), np.zeros(bank // 8, I32), np.zeros(bank // 8, I32)
        for base, names in ((0, ("13m", "15m", "17m", "19m")), (0x1000000, ("14m", "16m", "18m", "20m"))):
            roms = [np.frombuffer(read(n), U8) for n in names]
            for b in range(0, 0x1000000, bank):
                q = np.empty(bank, U8)
                for k, d in enumerate(roms): d = d[b // 4:(b + bank) // 4]; q[2 * k::8] = d[0::2]; q[2 * k + 1::8] = d[1::2]
                r = self.raw("ap_unsh", [0], q, bank // 8, bank // 8, tmp, perm, t); assert r == 0
                out = np.empty(2 * bank, U8); self.raw("ap_pixels", [2], q, bank // 4, out); tiles[2 * (base + b):2 * (base + b + bank)] = out
        return tiles.reshape(-1, 16, 16)


if __name__ == "__main__":
    print(build_native(force=True)); print(build_wasm(), os.path.getsize(WASM), "bytes")
