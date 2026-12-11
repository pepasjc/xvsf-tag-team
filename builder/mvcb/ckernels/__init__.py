"""The MvC builder's C kernels (mvk.c): one source, two builds, as builder/xvb/ckernels (whose backends and argument
adapters this reuses).

  native   work/ckernels/mvk.dll / libmvk.so (gcc, built on first use), called through ctypes (command line)
  browser  patcher/src/mvk.wasm (clang --target=wasm32), called through patcher/src/xvk_wasm.js (XVKC.create(...).call)

What is in C (the Python code stays the reference and the fallback; tests/test_mvc_ckernels.py compares the bytes):
  codecs.rle_written / rle_raw        the stock RLE tile contents (sprite tiers: contents of every base tile)
  codecs.dsm_model                    the DSM1 code-length recovery (4096 x K table walk)
  codecs.dsr_batch                    the DSR1 emitter (dsr.py tile_decisions + rc_encode), every tile of a file per call
The XvSF kernels (xvb.ckernels: sprite parses, ADPCM / resampler, LZ4, the arcade-frame tools/ap code the MvC 8 MB
build also runs) are installed next to these (install_native / web.use_c_kernels).

    python -m mvcb.ckernels          build mvk.dll / .so and patcher/src/mvk.wasm
"""
import os, subprocess
import numpy as np
from xvb import ckernels as XC

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "mvk.c")
ROOT = XC.ROOT
WASM = os.path.join(ROOT, "patcher", "src", "mvk.wasm")
I32, U8 = np.int32, np.uint8


def native_path():
    return os.path.join(ROOT, "work", "ckernels", "mvk.dll" if os.name == "nt" else "libmvk.so")


def build_native(force=False):
    out = native_path()
    if not force and os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(SRC): return out
    gcc = XC._tool(XC.GCC)
    if not gcc: return None
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp%d" % os.getpid()
    subprocess.run([gcc, "-O2", "-shared", "-fPIC", "-o", tmp, SRC], check=True)
    os.replace(tmp, out)
    return out


def build_wasm():
    clang = XC._tool(XC.CLANG)
    if not clang: raise SystemExit("no clang for wasm32 (C:/tools/wasi-sdk)")
    subprocess.run([clang, "--target=wasm32", "-O2", "-mbulk-memory", "-nostdlib", "-Wl,--no-entry", "-Wl,--export-dynamic",
                    "-Wl,--export=__heap_base", "-o", WASM, SRC], check=True)
    open(WASM + ".src", "w").write(src_sha1() + "\n")
    return WASM


def src_sha1():
    import hashlib
    return hashlib.sha1(open(SRC, "rb").read().replace(b"\r\n", b"\n")).hexdigest()


_native = None


def native_raw():
    global _native
    if _native is None:
        p = build_native()
        _native = XC.ctypes_raw(p) if p else False
    return _native or None


# ---------------------------------------------------------------- adapters
class Codecs:
    """drop-in replacements of builder/mvcb/codecs.py functions; py = the codecs module (reference, fallback)"""

    def __init__(self, raw, py):
        self.raw, self.py = raw, py
        g = lambda n: getattr(py, "_%s_py" % n, getattr(py, n))
        self._rw, self._dsm, self._dsr = g("rle_written"), g("dsm_model"), g("dsr_batch")

    def rle_batch(self, s0x, offs, ns):
        """-> ([written bytes], [stream bytes used]) or None (the Python code raises on this input)"""
        s = np.frombuffer(bytes(s0x), U8)
        offs = np.asarray(offs, I32); ns = np.asarray(ns, I32); cnt = len(offs)
        ooff = np.zeros(cnt + 1, np.int64); ooff[1:] = np.cumsum(ns.astype(np.int64) + 18)
        out = np.zeros(int(ooff[-1]) + 1, U8); wlen = np.zeros(cnt, I32); used = np.zeros(cnt, I32)
        r = self.raw("mvk_rle_written", [5, 7, 8], s, len(s), offs, ns, cnt, out, ooff[:-1].astype(I32), wlen, used)
        if r != 0: return None
        ob = out.tobytes()
        return [ob[int(ooff[i]):int(ooff[i]) + int(wlen[i])] for i in range(cnt)], [int(u) for u in used]

    def rle_written(self, s0x, off, n):
        r = self.rle_batch(s0x, [off], [n]) if 0 <= off < len(s0x) and n >= 0 else None
        if r is None: return self._rw(s0x, off, n)
        return r[0][0], r[1][0]

    def rle_raw(self, s0x, off, n):
        return self.rle_written(s0x, off, n)[0][:n]

    def dsm_model(self, s0):
        import struct
        py, kern = self.py, self.py.kern
        magic, size, o_fb, K = struct.unpack_from("<IIHH", s0, 0)
        O_MAP = 76
        s = np.frombuffer(bytes(s0), U8)
        lens = np.zeros((K, kern.NS_M), np.uint8)
        nlong = self.raw("mvk_dsm_lens", [6], s, len(s), o_fb, K, kern.NR, kern.NS_M, lens.reshape(-1))
        if nlong < 0: return self._dsm(s0)
        tmap = np.frombuffer(s0[O_MAP:O_MAP + 4096], np.uint8).astype(np.int32)
        o_long = o_fb + K * 32
        end = o_long + 2 * nlong
        model = bytes(s0[:end])
        chk = kern.dsm_make_model(tmap, lens)
        assert chk[4:] == model[4:] or chk[8:] == model[8:], "DSM1 model not recovered"
        return model, dict(size=size, tmap=tmap, lens=lens, codes=kern.canon_codes(lens))

    def dsr_batch(self, M, tiles):
        if not tiles: return []
        key = id(M)
        c = M.get("_mvk")
        if c is None:
            probs = np.asarray(M["probs"])
            c = M["_mvk"] = (np.ascontiguousarray(M["nodes"], I32), np.ascontiguousarray(self.py.kern.PAIRS, I32).reshape(-1),
                             np.ascontiguousarray(M["jump"], I32), np.ascontiguousarray(M["cont"], I32),
                             np.ascontiguousarray(M["lp"], I32), np.ascontiguousarray(probs, I32).reshape(-1), int(probs.shape[1]))
        nodes, pairs, jump, cont, lp, probs, pstride = c
        del key
        wbs = np.array([wb for wb, n, w in tiles], I32)
        ns = np.array([len(w) for wb, n, w in tiles], I32)
        if (ns % np.maximum(wbs, 1)).any() or (wbs <= 0).any(): return self._dsr(M, tiles)
        roff = np.zeros(len(tiles) + 1, np.int64); roff[1:] = np.cumsum(ns)
        raw = np.frombuffer(b"".join(w for wb, n, w in tiles) + b"\0", U8)
        mx = int(ns.max())
        out = np.zeros(int((2 * 2 * ns.astype(np.int64) + 84).sum()) + 16, U8); ooff = np.zeros(len(tiles) + 1, I32)
        r = self.raw("mvk_dsr_emit", [12, 13], raw, roff[:-1].astype(I32), wbs, ns, len(tiles), nodes, pairs, jump, cont, lp, probs, pstride,
                     out, ooff, np.zeros(2 * mx + 8, I32), np.zeros(16 * mx + 64, I32), np.zeros(16 * mx + 64, U8), np.zeros(4 * mx + 96, U8))
        if r < 0: return self._dsr(M, tiles)
        ob = out.tobytes()
        return [ob[ooff[j]:ooff[j + 1]] for j in range(len(tiles))]


def install_codecs(raw, wrap=None):
    """builder/mvcb/codecs.py rle_written / rle_raw / dsm_model / dsr_batch -> C (patched in place: tiers.py calls them
    through the module; the Python versions stay as _*_py)"""
    from mvcb import codecs as C
    for n in ("rle_written", "rle_raw", "dsm_model", "dsr_batch"):
        if not hasattr(C, "_%s_py" % n): setattr(C, "_%s_py" % n, getattr(C, n))
    k = Codecs(raw, C)
    w = wrap or (lambda f, name: f)
    C.rle_written, C.rle_raw = w(k.rle_written, "mvk_rle_written"), w(k.rle_raw, "mvk_rle_raw")
    C.dsm_model, C.dsr_batch = w(k.dsm_model, "mvk_dsm_model"), w(k.dsr_batch, "mvk_dsr_batch")
    C.MODEL["DSM1"], C.BATCH["DSR1"] = C.dsm_model, C.dsr_batch
    _install_tiers(k)
    return k


def _install_tiers(k):
    """tiers._contents: every base tile's content in one C call (instead of one rle_written per tile)"""
    from mvcb import tiers as T
    if not hasattr(T, "_contents_py"): T._contents_py = T._contents

    def _contents(codec, x):
        s0x = x.d[0x14:]
        r = k.rle_batch(s0x, [t.off for t in x.tiles], [t.n for t in x.tiles]) if x.tiles else ([], [])
        if r is None: return T._contents_py(codec, x)
        wr = r[0]
        if codec == "DSH1": return {t.idx: wr[i] for i, t in enumerate(x.tiles)}
        return {t.idx: wr[i][:t.n] for i, t in enumerate(x.tiles)}
    T._contents = _contents
    if not hasattr(T, "_region_rule_py"): T._region_rule_py = T.region_rule

    def region_rule(B, tiles, rle):
        s0x = B.d[0x14:]
        sel = [t for t in tiles if rle[t.idx] is not None]
        if not sel: return T._region_rule_py(B, tiles, rle)
        bts = [B.tiles[t.idx] for t in sel]
        r = k.rle_batch(s0x, [bt.off for bt in bts], [bt.n for bt in bts])
        if r is None: return T._region_rule_py(B, tiles, rle)
        out = bytearray(); done = {}; roff = {}
        for t, bt, u in zip(sel, bts, r[1]):
            st = s0x[bt.off:bt.off + u + 1]
            if st not in done: done[st] = len(out); out += st
            roff[t.idx] = done[st]
        return bytes(out), roff
    T.region_rule = region_rule


class G2:
    """games/mvc/tools/l2/g2pack.py pack on C (the disc stage: every tier file's frame groups)"""

    def __init__(self, raw, mod):
        self.raw, self.mod = raw, mod
        self.ref = getattr(mod, "_pack_py", mod.pack)
        self.work = np.zeros(5 * (8192 * 2 * 4 + 4) + 65536 + 64, U8)

    def pack(self, sec1, starts=None):
        s = np.frombuffer(bytes(sec1), U8); n1 = len(s)
        sl = [int(v) for v in starts] if starts is not None else []      # (plain Python: on the command line the disc
        if sl and (min(sl) < 0 or max(sl) >= 1 << 31): return self.ref(sec1, starts)   # stage re-imports numpy, see _purge)
        st = np.array(sl, I32)
        cap = 3 * n1 + 4096
        out = np.zeros(cap, U8)
        goff = np.zeros(max(len(st), n1 // 6 + 2), I32)
        r = self.raw("mvk_g2_pack", [4], s, n1, st, len(st) if starts is not None else -1, out, cap, goff, self.work)
        if r < 0: return self.ref(sec1, starts)
        return out[:r].tobytes()


def _spsvar_order(raw, S):
    """games/mvc/tools/spustore/spsvar.py _order with its two slow steps replaced: the used-tile set of y.groups() in C
    (mvk_used_tiles: the same sequential parse) and the `o not in unref` list scan as a set lookup.  Same list out."""
    ref = S._order

    def _order(c, tier, y, size, st):
        if S._cold_override(c, tier) is not None: return ref(c, tier, y, size, st)
        by = {}
        for t in y.tiles:
            if t.off < size: by.setdefault(t.off, []).append(t.idx)
        ok = lambda o: len(st[o]) <= S.MAXSTREAM
        if c not in S._vol: S._vol[c] = S.M.volumes(c, S.M.stock_raw(c))
        vol = S._vol[c]
        s1 = np.frombuffer(bytes(y.sec[1]), U8); mask = np.zeros(4096, U8)
        p = raw("mvk_used_tiles", [2], s1, len(s1), mask)
        y.sec1_tail = len(s1) - p
        used = {i for i, v in enumerate(mask.tobytes()) if v}
        unref = [o for o in sorted(by) if ok(o) and not any(i in used for i in by[o])]
        su = set(unref)
        zero = [o for o in sorted(by) if ok(o) and o not in su and all(vol.get(i, 0) == 0 for i in by[o])]
        return unref + zero
    return _order


def install_g2(raw, wrap=None, dual=False):
    """a tool hook (mvcb.pipeline.TOOL_HOOKS): when mktag / mkap8 loads, g2pack.pack -> C (the module mktag imports
    later from games/mvc/tools/l2: the same sys.modules entry)"""
    import sys
    from mvcb import pipeline

    def hook(tool, m):
        if tool not in ("mktag", "mkap8"): return
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(m.__file__))), "l2")
        if not os.path.isfile(os.path.join(d, "g2pack.py")): return
        if d not in sys.path: sys.path.insert(0, d)
        import g2pack
        if getattr(g2pack, "_mvk", False): return
        g2pack._pack_py = g2pack.pack
        k = G2(raw, g2pack)
        f = k.pack
        if dual:
            def f(sec1, starts=None, _c=k.pack, _r=g2pack._pack_py):
                a = _c(sec1, starts); b = _r(sec1, starts)
                _same("g2_pack", a, b); DUAL["g2_pack"] = DUAL.get("g2_pack", 0) + 1
                return b
        g2pack.pack = (wrap or (lambda f_, n_: f_))(f, "mvk_g2_pack"); g2pack._mvk = True
        d3 = os.path.join(os.path.dirname(d), "sec3")                  # l1b: imported (and given the fast pack) by
        if os.path.isfile(os.path.join(d3, "l1b.py")):                 # mvcb/web.py's hook in the page; here in any case
            if d3 not in sys.path: sys.path.insert(0, d3)
            import l1b
            _patch_l1b(l1b, raw, wrap, dual)
            if "s3fmt" in sys.modules: _memo_walk(sys.modules["s3fmt"])
        d4 = os.path.join(os.path.dirname(d), "speed5")                # chkform (--chk): the module mktag / mvcb.web use
        if os.path.isfile(os.path.join(d4, "chkform.py")):
            if "chkform" in sys.modules: _patch_chkform(sys.modules["chkform"], raw, wrap, dual)
            else: _on_import("chkform", lambda CF: _patch_chkform(CF, raw, wrap, dual))
        d2 = os.path.join(os.path.dirname(d), "spustore")              # spsvar (--spustore): patched when mktag imports it
        if os.path.isfile(os.path.join(d2, "spsvar.py")) and "spsvar" not in sys.modules:
            _on_import("spsvar", lambda S: _patch_spsvar(S, raw, wrap, dual))
    hook._mvk_g2 = True
    pipeline.TOOL_HOOKS[:] = [h for h in pipeline.TOOL_HOOKS if not getattr(h, "_mvk_g2", False)] + [hook]


def install_sound(raw, wrap=None, dual=False):
    """games/mvc/tools/snd/sndhq.py play_pcm -> C (patched in the module the sound banks import; voice_hq / resample_hq
    look it up at call time).  The page only (mvcb/web.py use_c_kernels).  -> True when sndhq was found"""
    import sys
    HQ = sys.modules.get("sndhq")                   # (the page: mvcb/web.py _patch_sound imported it)
    if HQ is None: return False
    if getattr(HQ, "_mvk", False): return True
    ref = HQ.play_pcm; G = np.ascontiguousarray(HQ.G, I32)

    def play_pcm(pcm, fs):
        step = max(1, int(round(4096 * fs / 44100)))
        p64 = np.asarray(pcm, np.int64)
        if len(p64) and (p64.max() >= 1 << 31 or p64.min() < -(1 << 31)): return ref(pcm, fs)
        x = np.zeros(len(p64) + 4, I32); x[3:3 + len(p64)] = p64
        n = (len(p64) * 4096) // step
        out = np.zeros(n, I32)
        raw("mvk_play_pcm", [4], x, len(p64), step, G, out, n)
        return out.astype(np.int64)
    f = play_pcm
    if dual:
        def f(pcm, fs, _c=play_pcm):
            a = _c(pcm, fs); b = ref(pcm, fs)
            if a.dtype != b.dtype or not np.array_equal(a, b): raise AssertionError("C kernel play_pcm differs from the reference")
            DUAL["play_pcm"] = DUAL.get("play_pcm", 0) + 1
            return b
    HQ._play_pcm_py = ref
    if not hasattr(HQ, "_gs_py"):                   # gs(): np.interp over a 2M-point grid it rebuilt on every call: the
        HQ._gs_py = HQ.gs                           # same grid array, built once (same np.interp inputs, same result)
        xp = np.arange(len(HQ._H)) / HQ._NF

        def gs(fn):
            return np.interp(np.asarray(fn, dtype=np.float64), xp, HQ._H)
        HQ.gs = gs
    HQ.play_pcm = (wrap or (lambda f_, n_: f_))(f, "mvk_play_pcm"); HQ._mvk = True
    return True


def l1b_pack(raw, L1, s3, rd):
    """games/mvc/tools/sec3/l1b.py pack (the same steps; the greedy overlap merge in C: mvk_l1b_merge)"""
    import struct
    iv = sorted(rd.items()); mx = []
    for o, e in sorted(iv, key=lambda x: (x[0], -x[1])):
        if mx and e <= mx[-1][1]: continue
        mx.append((o, e))
    ends = [e for o, e in mx]; assert ends == sorted(ends) and len(set(o for o, e in mx)) == len(mx)
    strs = sorted({s3[o:e] for o, e in mx}, key=lambda s_: (-len(s_), s_))
    keep = []
    for s_ in strs:
        if not any(s_ in k_ for k_ in keep): keep.append(s_)
    n = len(keep)
    if n:
        ll = [len(k_) for k_ in keep]; lens = np.array(ll, I32); tot = sum(ll)
        acap = tot * (n + 2) + 64
        body = np.zeros(tot + 8, U8)
        r = raw("mvk_l1b_merge", [10], np.frombuffer(b"".join(keep) + b"\0", U8), lens, n, np.zeros(acap, U8), acap,
                np.zeros(2 * n, I32), np.zeros(2 * n, I32), np.zeros(4 * n * n, I32), np.zeros(2 * n, I32), np.zeros(tot + 1, I32), body)
        if r < 0: return L1._pack_py(s3, rd)
        body = body[:r].tobytes()
    else:
        body = b""
    H = 8 + 4 * len(mx); ent = []
    for o, e in mx:
        p_ = body.find(s3[o:e]); assert p_ >= 0 and H + p_ < 0x10000
        ent.append(struct.pack("<HH", o, H + p_))
    sec = struct.pack("<IHH", L1.MAGIC, len(mx), 0) + b"".join(ent) + body
    for o, e in rd.items():
        r_ = L1.remap_sim(sec, o); assert sec[r_:r_ + (e - o)] == s3[o:e], (o, e)
    return sec, len(mx)


def _memo_walk(F):
    """games/mvc/tools/sec3/s3fmt.py walk_engine is a pure function of (s3, off, nparts): l1b.refs / s3refs.scan ask for
    the same ones many times -> memoised per s3 object (bytes only; a fresh list of the same item tuples per call)"""
    if getattr(F, "_mvk", False): return
    ref = F._walk_engine_py = F.walk_engine
    cache = {}

    def walk_engine(s3, off, nparts):
        if type(s3) is not bytes: return ref(s3, off, nparts)
        e = cache.get(id(s3))
        if e is None or e[0] is not s3:
            if len(cache) > 64: cache.clear()
            e = cache[id(s3)] = (s3, {})
        k = (off, nparts); r = e[1].get(k)
        if r is None: r = e[1][k] = ref(s3, off, nparts)
        return r[0], r[1], list(r[2]), r[3]
    F.walk_engine = walk_engine; F._mvk = True


def _patch_l1b(L1, raw, wrap, dual):
    if getattr(L1, "_mvk", False): return
    L1._pack_py = L1.pack                              # (the page: mvcb/web.py's fast pack, the same result)
    f = lambda s3, rd: l1b_pack(raw, L1, s3, rd)
    if dual:
        def f(s3, rd, _c=f, _r=L1._pack_py):
            a = _c(s3, rd); b = _r(s3, rd)
            _same("l1b_pack", a, b); DUAL["l1b_pack"] = DUAL.get("l1b_pack", 0) + 1
            return b
    L1.pack = (wrap or (lambda f_, n_: f_))(f, "mvk_l1b_pack"); L1._mvk = True


def _patch_chkform(CF, raw, wrap, dual):
    """games/mvc/tools/speed5/chkform.py tiles: form_of + rle length per tile in C (mvk_chk_tiles)"""
    if getattr(CF, "_mvk", False): return
    CF._tiles_py = ref = CF.tiles

    def tiles(d):
        d.decode_all()
        ts = d.tiles
        if not ts: return []
        ns = [len(t.raw) for t in ts]
        if any(n != t.wb * t.h for n, t in zip(ns, ts) if not t.flag): return ref(d)
        ro = [0]
        for n_ in ns: ro.append(ro[-1] + n_)
        roff = np.array(ro, I32)
        mx = max(max(ns), 1)
        out = np.zeros(len(ts), U8)
        raw("mvk_chk_tiles", [7], np.frombuffer(b"".join(bytes(t.raw) for t in ts) + b"\0", U8), roff[:-1].copy(),
            np.array([t.wb for t in ts], I32), np.array([t.h for t in ts], I32), np.array([t.flag for t in ts], I32),
            np.array([t.clen for t in ts], I32), len(ts), out, np.zeros(2 * mx + 8, I32), np.zeros(mx + 8, U8))
        return [t.idx for t, o in zip(ts, out) if o]
    f = tiles
    if dual:
        def f(d, _c=tiles):
            a = _c(d); b = ref(d)
            _same("chk_tiles", a, b); DUAL["chk_tiles"] = DUAL.get("chk_tiles", 0) + 1
            return b
    CF.tiles = (wrap or (lambda f_, n_: f_))(f, "mvk_chk_tiles"); CF._mvk = True


def _patch_spsvar(S, raw, wrap, dual):
    if getattr(S, "_mvk", False): return
    S._order_py = S._order
    f = _spsvar_order(raw, S)
    if dual:
        def f(c, tier, y, size, st, _c=f, _r=S._order_py):
            a = _c(c, tier, y, size, st); b = _r(c, tier, y, size, st)
            _same("spsvar_order", a, b); DUAL["spsvar_order"] = DUAL.get("spsvar_order", 0) + 1
            return b
    S._order = (wrap or (lambda f_, n_: f_))(f, "mvk_spsvar_order"); S._mvk = True


def _on_import(name, patch):
    """run patch(module) right after the next fresh import of `name` (a one-shot meta-path finder)"""
    import sys, importlib.abc

    class _F(importlib.abc.MetaPathFinder):
        def find_spec(self, nm, path, target=None):
            if nm != name: return None
            sys.meta_path.remove(self)
            import importlib.util
            spec = importlib.util.find_spec(nm)
            if spec is None: return None
            ex = spec.loader.exec_module

            def exec_module(m):
                ex(m); patch(m)
            spec.loader.exec_module = exec_module
            return spec
    sys.meta_path[:] = [f for f in sys.meta_path if getattr(f, "_mvk_name", None) != name]
    f = _F(); f._mvk_name = name; sys.meta_path.insert(0, f)


def uninstall():
    from mvcb import codecs as C, tiers as T
    if hasattr(C, "_rle_written_py"):
        C.rle_written, C.rle_raw, C.dsm_model, C.dsr_batch = C._rle_written_py, C._rle_raw_py, C._dsm_model_py, C._dsr_batch_py
        C.MODEL["DSM1"], C.BATCH["DSR1"] = C.dsm_model, C.dsr_batch
    if hasattr(T, "_contents_py"): T._contents = T._contents_py
    if hasattr(T, "_region_rule_py"): T.region_rule = T._region_rule_py


# ---------------------------------------------------------------- dual mode (MVK_DUAL=1 / XVK_DUAL=1)
DUAL = {}


def _same(name, a, b):
    if a != b: raise AssertionError("C kernel %s differs from the reference" % name)


def install_dual(raw):
    """every patched function runs the C build AND the reference; results compared (DUAL counts the calls)"""
    install_codecs(raw)
    from mvcb import codecs as C, tiers as T
    pairs = [("rle_written", C, C._rle_written_py), ("rle_raw", C, C._rle_raw_py), ("dsm_model", C, C._dsm_model_py),
             ("dsr_batch", C, C._dsr_batch_py), ("_contents", T, T._contents_py), ("region_rule", T, T._region_rule_py)]
    for name, mod, ref in pairs:
        cf = getattr(mod, name)

        def call(*a, _cf=cf, _ref=ref, _n=name):
            r2 = _cf(*a); r1 = _ref(*a)
            if _n == "dsm_model": _same(_n, r1[0], r2[0]); _same(_n, r1[1]["lens"].tobytes(), r2[1]["lens"].tobytes())
            else: _same(_n, r1, r2)
            DUAL[_n] = DUAL.get(_n, 0) + 1
            return r1
        setattr(mod, name, call)
    C.MODEL["DSM1"], C.BATCH["DSR1"] = C.dsm_model, C.dsr_batch
    return True


def install_cli():
    """command line (builder/mvcb/pipeline.py): MVK_BACKEND=c (default when a compiler is there) / python; XVK_DUAL=1
    or MVK_DUAL=1: C and the reference on every call.  -> backend name or None"""
    import sys
    if sys.platform == "emscripten": return None
    raw = native_raw()
    if not raw: return None
    if os.environ.get("MVK_DUAL") == "1" or os.environ.get("XVK_DUAL") == "1":
        install_dual(raw); install_g2(raw, dual=True); return "c+reference"
    if os.environ.get("MVK_BACKEND", os.environ.get("XVK_BACKEND", "c")) != "c": return None
    install_codecs(raw); install_g2(raw)
    return "c"


# ---------------------------------------------------------------- the page (patcher/src/worker.js) and node_mvc_build.cjs CK=1
# (here, not in builder/mvcb/web.py: the builder's own .py files are part of the recorded data's sources, builder/record)
KTIME = {}


def use_web(mvk_call, xvk_call=None):
    """after mvcb.web.use_js_kernels: the C kernels compiled to WebAssembly.  mvk_call / xvk_call: patcher/src/xvk_wasm.js
    call() of src/mvk.wasm / src/xvk.wasm.  mvk: tier codecs, G2 packer, play_pcm; xvk: the ADPCM decoder / resampler of
    the sound banks and the 8 MB arcade-frame tools/ap code (not its sprite parses: with MvC's large tier tables the
    copies cost more than the JavaScript twins).  Same bytes (tests/test_mvc_ckernels.py)."""
    import time
    from xvb import web as xweb
    from mvcb import web as vweb

    def wrap(f, name):
        def call(*a):
            t = time.perf_counter()
            try: return f(*a)
            finally:
                k = xweb.KTIME.setdefault(name, [0, 0.0]); k[0] += 1; k[1] += time.perf_counter() - t
        return call
    raw = XC.wasm_raw(mvk_call)
    install_codecs(raw, wrap)
    install_g2(raw, wrap)
    if not getattr(vweb, "_mvk_snd", False):          # sndhq is imported with a sub-worker's first bank: patch it then
        for n in ("sound_bank_plan", "sound_bank"):
            f0 = getattr(vweb, n)

            def g(*a, _f=f0):
                install_sound(raw, wrap)
                return _f(*a)
            setattr(vweb, n, g)
        vweb._mvk_snd = True
    install_sound(raw, wrap)
    import sys
    if "chkform" in sys.modules: _patch_chkform(sys.modules["chkform"], raw, wrap, False)     # (mvcb.web chk_apply's module)
    if xvk_call is not None:
        xr = XC.wasm_raw(xvk_call)
        xweb.use_js_sound(XC.SoundKernels(xr), wrap)
        _arcade_finder(xr)
    return True


def _arcade_finder(xr):
    """tools/ap aplib / nsp -> C each time they are (re)imported: mvcb.web.fr8_job and pipeline.frames_files drop them
    from sys.modules before every fresh build8 run"""
    import sys, importlib.abc, importlib.util
    if "aplib" in sys.modules and "nsp" in sys.modules: XC.install_arcade(xr)     # (no import of them here: sys.path stays)

    class _F(importlib.abc.MetaPathFinder):
        _mvk = True

        def find_spec(self, name, path, target=None):
            if name not in ("aplib", "nsp"): return None
            for f in sys.meta_path:
                if f is self: continue
                spec = f.find_spec(name, path, target) if hasattr(f, "find_spec") else None
                if spec is not None: break
            else:
                return None
            ex = spec.loader.exec_module

            def exec_module(m, _ex=ex, _n=name):
                _ex(m)                                  # (aplib imports nsp while it loads: act when aplib is complete)
                a = sys.modules.get("aplib")
                if "nsp" in sys.modules and a is not None and hasattr(a, "pack") and hasattr(a, "gfx_decode") and not hasattr(a, "_pack_py"):
                    XC.install_arcade(xr)
            spec.loader.exec_module = exec_module
            return spec
    sys.meta_path[:] = [f for f in sys.meta_path if not getattr(f, "_mvk", False)]
    sys.meta_path.insert(0, _F())


if __name__ == "__main__":
    print(build_native(force=True)); print(build_wasm(), os.path.getsize(WASM), "bytes")
