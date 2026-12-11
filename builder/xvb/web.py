"""The browser side of the build: what patcher/src/worker.js calls inside Pyodide.

The page mounts the user's files read-only (WORKERFS: they are read in slices, never copied into
memory), calls build(), and assembles the download from result_run(): slices of the user's own file
plus the sectors this build rewrote or added.  Nothing leaves the browser.
"""
import hashlib, json, zlib
import numpy as np
from . import kernels, pipeline, cdrom

WORK = "/work"
_result = {}
KTIME = {}                               # kernel name -> [calls, seconds] (the JavaScript / WebAssembly kernels; profiling)


def kernel_times():
    return json.dumps({k: [v[0], round(v[1], 3)] for k, v in sorted(KTIME.items(), key=lambda kv: -kv[1][1])})
_snd = dict(memo={}, plan=None)          # ADPCM encoder results made ahead by sub-workers (sound_plan / sound_results)


def use_js_kernels(jsk):
    """jsk: the JavaScript object with the kernels (patcher/src/kernels.js, wrapped by the worker so that
    numpy arrays arrive as typed-array views).  numpy integers become plain ints on the way."""
    import time

    def wrap(f, name=""):
        def call(*args):
            t = time.perf_counter()
            try: return f(*[int(a) if isinstance(a, np.integer) else a for a in args])
            finally:
                k = KTIME.setdefault(name, [0, 0.0]); k[0] += 1; k[1] += time.perf_counter() - t
        return call
    kernels.set_backend({n: wrap(getattr(jsk, n), n) for n in kernels.NAMES})
    kernels._chosen = True
    use_js_sound(jsk, wrap)


def use_c_kernels(jscall):
    """the C kernels compiled to WebAssembly (builder/xvb/ckernels, patcher/src/xvk_wasm.js: jscall = its call()):
    the sprite kernels, the sound cores and the LZ4 packer of the disc step"""
    import time
    from . import ckernels as CK
    raw = CK.wasm_raw(jscall)

    def wrap(f, name=""):
        def call(*args):
            t = time.perf_counter()
            try: return f(*[int(a) if isinstance(a, np.integer) else a for a in args])
            finally:
                k = KTIME.setdefault(name, [0, 0.0]); k[0] += 1; k[1] += time.perf_counter() - t
        return call
    kernels.set_backend({n: wrap(f, n) for n, f in CK.sprite_kernels(raw).items()})
    kernels._chosen = True
    use_js_sound(CK.SoundKernels(raw), wrap)

    def tools():                                      # (again after a game pipeline's module purge: fresh lzb / aplib / nsp modules)
        if not getattr(CK._lzb_module(), "_xvw", False):
            lzb = CK.install_lzb(raw)
            lzb.compress, lzb.decompress, lzb.decompress_n = (wrap(lzb.compress, "lzb_compress"), wrap(lzb.decompress, "lzb_decompress"),
                                                              wrap(lzb.decompress_n, "lzb_decompress_n"))
            lzb._xvw = True
        if not getattr(CK._ap_modules()[0], "_xvw", False):
            a = CK.install_arcade(raw)                # the 8 MB arcade frames (tools/ap)
            a.ap.pack, a.ap.rle_encode, a.ap.gfx_decode = wrap(a.ap.pack, "ap_pack"), wrap(a.ap.rle_encode, "ap_rle_encode"), wrap(a.ap.gfx_decode, "ap_gfx_decode")
            dec = wrap(a.decode_all, "nsp_decode_all")
            a.nsp.NSP.decode_all = lambda self: dec(self)
            a.ap._xvw = True
    tools()
    C_TOOLS[0] = tools


C_TOOLS = [None]


def use_js_sound(jsk, wrap):
    """1.2 sound banks (tools/snd/adpcm.py, resample.py): their numba functions -> the JavaScript twins.  The int64
    arrays of the Python code are handed over as int32 copies (all their values fit 16 or 32 bits)."""
    import os, sys
    tools = os.path.join(pipeline.REPO, "tools")
    if tools not in sys.path: sys.path.insert(0, tools)
    from snd import adpcm, resample
    dec, enc, rs = wrap(jsk.snd_decode, "snd_decode"), wrap(jsk.snd_encode, "snd_encode"), wrap(jsk.snd_resample, "snd_resample")
    h32, rmemo = {}, {}

    def decode_core(b, nblk, s1, s2, out):
        t = np.zeros(len(out), np.int32); dec(b, nblk, s1, s2, t); out[:] = t
        return None

    def encode_core(x, nblk, s1, s2, K, M, B, R, out):
        x32 = np.ascontiguousarray(x, np.int32)
        key = hashlib.sha1(x32.tobytes() + np.array([nblk, s1, s2, K, M, B, R], np.int64).tobytes()).hexdigest()
        if key in _snd["memo"]: out[:] = np.frombuffer(_snd["memo"][key], np.uint8); return
        if _snd["plan"] is not None:                  # sound_plan(): note the job, the result is not needed yet
            if key not in _snd["plan"]: _snd["plan"][key] = (x32.copy(), [int(v) for v in (nblk, s1, s2, K, M, B, R)])
            return
        enc(x32, nblk, s1, s2, K, M, B, R, out)
        _snd["memo"][key] = out.tobytes()           # the same sample is re-encoded at many ladder levels

    def resample_core(x, n, num, den, D, nout, H, NTAB, P, out):
        if id(H) not in h32: h32[id(H)] = (H, np.ascontiguousarray(H, np.int32))
        x32 = np.ascontiguousarray(x, np.int32)
        key = hashlib.sha1(x32.tobytes() + np.array([n, num, den, D, nout, NTAB, P, id(H)], np.int64).tobytes()).digest()
        if key in rmemo: out[:] = rmemo[key]; return     # (MSHvSF: the sound plan resamples every sample the build does again)
        t = np.zeros(len(out), np.int32)
        rs(x32, n, num, den, D, nout, h32[id(H)][1], NTAB, P, t); out[:] = t
        rmemo[key] = t
    adpcm._decode_core, adpcm._encode_core, resample._resample_core = decode_core, encode_core, resample_core
    if not hasattr(resample.pow2_ratio, "cache_info"):           # pure big-integer search, 6 ms a call
        import functools
        resample.pow2_ratio = functools.lru_cache(None)(resample.pow2_ratio)


def use_js_zopfli(deflate):
    """deflate(bytes, iterations) -> raw deflate stream (zopfli compiled to WebAssembly, patcher/vendor/zopfli).
    Installed as the `zopfli` module tools/mkap8disc.py looks for; its output is byte-identical to the
    Python zopfli package the command-line build uses (same library), which keeps the 8 MB image identical."""
    import sys, types

    def compress(data, numiterations=15, **kw):
        assert not kw, "zopfli shim: only numiterations is supported"
        raw = deflate(bytes(data), int(numiterations)).to_py().tobytes()
        return bytes([0x78, 0xDA]) + raw + zlib.adler32(data).to_bytes(4, "big")      # zlib container, as zopfli.zlib.compress
    pkg = types.ModuleType("zopfli"); zl = types.ModuleType("zopfli.zlib")
    zl.compress = compress; pkg.zlib = zl
    sys.modules["zopfli"] = pkg; sys.modules["zopfli.zlib"] = zl


# ---------------------------------------------------------------- 1.2 sound banks, encoded in parallel
# The ADPCM encoder is most of the sound work (tools/sndpatch.py: every resampled sample of every level).  Its jobs
# do not depend on each other, so the worker asks for them first (sound_plan: the bank builds run once with the
# encoder only noting its inputs), hands them to sub-workers that run while the sprites are encoded here, and puts
# the results in the memo (sound_results).  During the build the encoder then takes each result from the memo by
# the SHA-1 of its input; anything not planned (the arcade sample of the 8 MB level) is encoded in place.  The bytes
# are the same either way: the sub-workers run the same kernel.
def prepare(disc):
    """extract the game files (pipeline.run extracts again: same files)"""
    import os
    os.makedirs(WORK, exist_ok=True)
    lmap = cdrom.extract(disc, os.path.join(WORK, "files"))
    json.dump(lmap, open(os.path.join(WORK, "lba_map.json"), "w"), indent=0)


def sound_plan(disc, arcade_json, flags_json):
    """-> (JSON [[key, offset, count, nblk, s1, s2, K, M, B, R], ...], int32 array of all inputs) of the encoder jobs
    the build will run; ([], empty) when the build has no 1.2 sound or its banks are in the cache already"""
    import os, sys
    flags = json.loads(flags_json)
    if "--nosound" in flags or "--nospeed" in flags: return json.dumps([]), np.zeros(0, np.int32)
    T = pipeline.Tools(disc, WORK)
    sp = T.mod("sndpatch")
    argv = sys.argv; sys.argv = ["mktagdisc.py", "x"] + flags
    _snd["plan"] = {}
    try:
        if not sp.enabled(): return json.dumps([]), np.zeros(0, np.int32)
        if not os.path.exists(os.path.join(sp._cache_dir(), sp._src_key() + ".bin")): sp.build_banks(sp.LEVELS)
        if json.loads(arcade_json): sp.level8({})                   # the 8 MB levels (without the arcade sample)
        jobs = _snd["plan"]
    finally:
        _snd["plan"] = None; sys.argv = argv
    meta, parts, o = [], [], 0
    for key, (x, prm) in jobs.items():
        meta.append([key, o, len(x)] + prm); parts.append(x); o += len(x)
    return json.dumps(meta), (np.concatenate(parts) if parts else np.zeros(0, np.int32))


def sound_results(meta_json, data):
    """data: the sub-workers' ADPCM blocks of the planned jobs, concatenated in plan order (16 bytes per block)"""
    d = data.to_bytes() if hasattr(data, "to_bytes") else bytes(data); o = 0
    for key, off, n, nblk, *prm in json.loads(meta_json):
        _snd["memo"][key] = d[o:o + 16 * nblk]; o += 16 * nblk
    assert o == len(d)
    return len(_snd["memo"])


def sprites(progress, log):
    """the sprite stage on its own (pipeline.run finds its results in the work directory: cached)"""
    return json.dumps(pipeline.stage_sprites(WORK, 1, lambda f, t: progress("sprites", float(f), t), log))


def identify(path, progress=None):
    """-> JSON: status ok / patched / region / notgame / notimage / baddump, message, sha1, size"""
    sha, size = pipeline.sha1_file(path, progress)
    return json.dumps(pipeline.identify(path, sha, size))


def check_arcade(paths_json):
    """-> JSON: ok + set name, or the message for the user"""
    try: return json.dumps(dict(status="ok", message=pipeline.check_arcade(json.loads(paths_json))))
    except pipeline.BuildError as ex: return json.dumps(dict(status="bad", message=str(ex)))


def options_available():
    """-> JSON: optional features whose code is in the blob cache (there is no compiler in a browser)"""
    return json.dumps(pipeline.options_available())


def expected(variant, setname, flags_json, pops=False):
    flags = sorted(json.loads(flags_json) + ([pipeline.POPS_MARK] if pops else []))
    for e in pipeline.known().get("expected", []):
        if e["variant"] == variant and e.get("arcade_set") == (setname or None) and e["flags"] == flags: return e["sha1"]
    return ""


def build(disc, arcade_json, flags_json, name, sha1, size, progress, log, pops=False):
    """-> JSON: ok, name, variant, times ... or ok=False + code + message.  The image stays in this module.
    pops: the PS2 / PS3 version (POPS_FORCE=1; 2 MB)"""
    _result.clear()
    try:
        info = pipeline.run(disc, WORK, json.loads(arcade_json), json.loads(flags_json), name or None, 1,
                            lambda s, f, t="": progress(s, float(f), t), log, known_sha1=(sha1, int(size)) if sha1 else None, pops=bool(pops))
    except pipeline.BuildError as ex:
        return json.dumps(dict(ok=False, code=ex.code, message=str(ex)))
    ov = info.pop("overlay")
    _result.update(ov=ov, runs=ov.runs(), name=info["name"])
    info.update(ok=True, sectors=ov.nsec, changed=len(ov.dirty), cue=pipeline.cue_text(info["name"]))
    return json.dumps(info)


def prebaked_for(game, variant, flags_json):
    """-> the pre-baked image (builder/data/prebaked) the page assembles for (game, variant, flags), or "" (full build)"""
    from xvb import prebaked
    return prebaked.find(game, variant, json.loads(flags_json)) or ""


def prebaked_build(game, image, disc, progress, log, arcade_json="[]"):
    """the release image from the pre-baked data: the user's disc + the stored sectors -> JSON like build().
    arcade_json: the player's arcade zip(s) (8 MB: the data is keyed to the ROM; any failure -> ok False, code "prebaked":
    the worker then runs the full build)"""
    import time
    from xvb import prebaked
    _result.clear()
    t0 = time.time()
    try: ov, ix = prebaked.build(game, image, disc, lambda f: progress("disc", float(f), ""), log, arcade=json.loads(arcade_json))
    except (ValueError, KeyError, OSError, IndexError) as ex:
        return json.dumps(dict(ok=False, code="prebaked", message="The pre-baked data does not fit this disc: %s" % ex))
    _result.update(ov=ov, runs=ov.runs(), name=ix["name"])
    return json.dumps(dict(ok=True, name=ix["name"], variant=ix["variant"], arcade_set=ix.get("arcade_set"), flags=ix["flags"], prebaked=image,
                           times=dict(prebaked=time.time() - t0), blobs=[], sectors=ov.nsec, changed=len(ov.dirty),
                           cue=pipeline.cue_text(ix["name"])))


def result_run_count(): return len(_result["runs"])


def result_run(i):
    """-> ("src", first byte, byte count) or ("new", first byte, bytes)"""
    kind, first, x = _result["runs"][i]
    if kind == "src": return ("src", first * cdrom.SECTOR, x * cdrom.SECTOR)
    return ("new", first * cdrom.SECTOR, _result["ov"].new_bytes(first, x))


def result_digest(progress=None):
    """SHA-1 and CRC-32 (for the zip download) of the finished image, streamed -> JSON"""
    ov = _result["ov"]; h = hashlib.sha1(); crc = 0; done = 0; total = ov.nsec * cdrom.SECTOR
    for b in ov.chunks():
        h.update(b); crc = zlib.crc32(b, crc); done += len(b)
        if progress: progress(done / total)
    return json.dumps(dict(sha1=h.hexdigest(), crc32=crc & 0xFFFFFFFF, size=total))
