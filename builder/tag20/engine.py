"""Runs the steps of tools/recipe20.py in a folder of their own, the root, with the user's disc and arcade set.

A root is a copy of the tool files (builder/data/tag20, or the repository while recording) in the repository's layout.
The tools run in it as they are, with the command line of the recipe.  Session puts itself between them and the machine:

    the disc image     opened where the recipe says it is (recipe20.DISC); really the user's file, read only
    output images      an image a tool makes by copying the disc is a cdrom.Overlay: the changed sectors.  At the end of a
                       step it is written to NAME.ovl; a later step that opens NAME.bin reads through that
    EDC / ECC          mkdisc.fix_sector marks the sector; all marks are computed at once at the end of the step
    the MIPS compiler  recorded results (toolbake.py, builder/data/tag20/tc); nothing is compiled
    slow loops         compiled kernels (kernels.py)
    process pools      ProcessPoolExecutor.map() leaves the tool with Fork: the caller runs the jobs, on as many workers as
                       it has, and runs the tool again with the results.  Code before map() therefore runs twice

A task is ("main", step, results of its maps so far) or ("job", step, function, arguments).  run_task() works off one and
returns plain data, so tasks can go to other processes (build.py) or to a page's workers (patcher/src/worker.js).
"""
import builtins
import concurrent.futures
import contextlib
import gc
import hashlib
import importlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pickle
import shutil
import struct
import subprocess
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BUILDER = os.path.dirname(HERE)
REPO = os.path.dirname(BUILDER)
if BUILDER not in sys.path: sys.path.insert(0, BUILDER)
from xvb import cdrom                                          # noqa: E402
from tag20 import kernels                                      # noqa: E402

DATA = os.path.join(BUILDER, "data", "tag20")
SEC = cdrom.SECTOR
REAL_OPEN = builtins.open
BLOBS = sys.platform == "emscripten"            # files are Blobs of the browser: every read costs a call, so read ahead
APART = sys.platform == "emscripten"            # every worker has its own folder: files are handed over, empty folders are not


class BuildError(RuntimeError):
    def __init__(self, msg, code="error"):
        super().__init__(msg); self.code = code


class Fork(BaseException):
    """a tool asked for a process pool"""

    def __init__(self, index, module, function, items, initializer, env):
        self.index, self.module, self.function, self.items, self.initializer, self.env = index, module, function, items, initializer, env


def recipe():
    """tools/recipe20.py: the copy in the builder's data, else the repository's"""
    if "recipe20" in sys.modules: return sys.modules["recipe20"]
    for p in (os.path.join(DATA, "root", "tools", "recipe20.py"), os.path.join(REPO, "tools", "recipe20.py")):
        if os.environ.get("TAG20_RECORD") and p.startswith(DATA): continue
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("recipe20", p); m = importlib.util.module_from_spec(spec)
            sys.modules["recipe20"] = m; spec.loader.exec_module(m); return m
    raise BuildError("tools/recipe20.py is missing", "toolchain")


class Alone:
    """a build may use Python, numpy and the files of its root, nothing else that happens to be installed on this machine"""
    HAVE = ("numpy", "wasmtime")
    PAGE = ("lzma", "ssl", "sqlite3", "tkinter")               # parts of Python a page does not have
    drawing = False                                            # Session.picture: a recording draws our pictures with a library

    def __init__(self, record=False): self.have = self.HAVE + (("capstone",) if record else ())      # (the pipeline check of the compiled code)

    def find_spec(self, name, path=None, target=None):
        if Alone.drawing: return None
        if name in self.PAGE: raise ModuleNotFoundError("a tool wants the module %s, which the page's Python does not have" % name, name=name)
        if "." in name or name in self.have: return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec and spec.origin and "site-packages" in spec.origin.replace("\\", "/").split("/"):
            raise ModuleNotFoundError("a tool wants the package %s, which the builder does not have" % name, name=name)
        return None

    def __enter__(self):
        self.gone = {n: sys.modules.pop(n) for n in self.PAGE if n in sys.modules}; sys.meta_path.insert(0, self)

    def __exit__(self, *a): sys.meta_path.remove(self); sys.modules.update(self.gone)


# ---------------------------------------------------------------- images
MAGIC = b"T20OVL1\0"


class Saved(cdrom.Overlay):
    """an image made of the disc, the sectors of a NAME.ovl file and new changes in memory"""

    def __init__(self, src_path, path):
        import numpy as np
        super().__init__(src_path)
        self.path = path; self.f = REAL_OPEN(path, "rb", buffering=cdrom.READ_AHEAD)
        h = self.f.read(16); assert h[:8] == MAGIC, path
        self.nsec, n = struct.unpack("<2I", h[8:])
        self.at = np.frombuffer(self.f.read(4 * n), "<u4"); self.base = 16 + 4 * n
        self.pos = {int(s): i for i, s in enumerate(self.at)}

    def read_sector(self, s):
        d = self.dirty.get(s)
        if d is not None: return d
        i = self.pos.get(s)
        if i is None: return super().read_sector(s)
        self.f.seek(self.base + i * SEC); return self.f.read(SEC)

    def changed(self): return sorted(set(self.dirty) | set(self.pos))


def changed(ov): return ov.changed() if isinstance(ov, Saved) else sorted(ov.dirty)


def save(ov, sink):
    """NAME.ovl: magic, sectors of the image, count, sector numbers, their data -> sink(bytes)"""
    ov.seal_marked(); lst = changed(ov)
    sink(MAGIC + struct.pack("<2I", ov.nsec, len(lst)) + struct.pack("<%dI" % len(lst), *lst))
    for i in range(0, len(lst), 4096): sink(b"".join(bytes(ov.read_sector(s)) for s in lst[i:i + 4096]))


def load(image, path): return Saved(image, path)


def runs(ov):
    """the image in order: ("src", first sector, count) of the disc, ("new", index in the .ovl file, count)"""
    out = []; pos = 0; lst = changed(ov); i = 0
    while i < len(lst):
        j = i
        while j + 1 < len(lst) and lst[j + 1] == lst[j] + 1: j += 1
        if lst[i] > pos: out.append(("src", pos, lst[i] - pos))
        out.append(("new", i, j + 1 - i)); pos = lst[j] + 1; i = j + 1
    if pos < ov.nsec: out.append(("src", pos, ov.nsec - pos))
    return out


def chunks(ov, block=1024):
    """the bytes of the finished image, in order"""
    pos = 0
    for s in range(0, ov.nsec, block): yield b"".join(bytes(ov.read_sector(x)) for x in range(s, min(s + block, ov.nsec)))


def write_image(image, ovl, path=None):
    """the finished image -> its SHA-1; written to `path` when given"""
    ov = load(image, ovl); h = hashlib.sha1(); lst = ov.at; f = REAL_OPEN(path, "wb") if path else None
    with REAL_OPEN(image, "rb") as src, REAL_OPEN(ovl, "rb") as new:
        for kind, first, n in runs(ov):
            g, at = (src, first * SEC) if kind == "src" else (new, ov.base + first * SEC)
            g.seek(at); left = n * SEC
            while left:
                b = g.read(min(left, 1 << 22)); assert b, "the image ends early"
                left -= len(b); h.update(b)
                if f: f.write(b)
    if f: f.close()
    return h.hexdigest()


# ---------------------------------------------------------------- the session
US = "us:"                                                     # in a reference: a file of us_files(), not of the disc


def us_files(game, region, disc, files, base=None):
    """{US + name: US code file} as the first step of a region recipe makes them of the user's disc (tools/regionus.py): the
    tool sources and the compiled code have words of the US game that this disc has at other places or with other addresses"""
    if region == "us": return {}
    p = os.path.join(base or DATA, "root", "tools", "regionus.py")
    if os.environ.get("TAG20_RECORD") or not os.path.isfile(p): p = os.path.join(REPO, "tools", "regionus.py")
    spec = importlib.util.spec_from_file_location("regionus", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    with REAL_OPEN(m.table(game, region)) as f: tab = json.load(f)
    return {US + n: b for n, b in m.make(tab, lambda n: disc.read(*files[n]), m.STOCK.get(game, {})).items()}


def disc_corpus(disc, exe, game, region):
    """the files of a disc that references may point to (all but films and music)"""
    from xvb import gameref
    files = {n: (l, s) for n, l, s in disc.walk()}
    return gameref.Corpus({**{n: disc.read(l, s) for n, (l, s) in files.items() if s <= 8 << 20}, **us_files(game, region, disc, files)}, first=(exe,), cache_all=True)


class Session:
    def __init__(self, root, game, region, image, arcade, name=None, record=False, log=print, data=None, workers=1):
        from tag20 import toolbake
        R = recipe(); self.R = R
        self.root = os.path.abspath(root); self.game, self.region = game, region; self.image = os.path.abspath(image)
        self.arcade = [os.path.abspath(a) for a in arcade]; self.name = name or R.NAME[game]; self.record = record; self.log = log; self.workers = workers
        self.data = data or DATA
        self.steps = {s.key: s for s in R.steps(game, region)}
        self.disc_key = self.key(os.path.join(self.root, *R.source(game, region).split("/")))
        self.overlays = {}; self.made = set(); self.written = {}; self.gone = set(); self.read_files = set()
        self._disc = None; self._files = None; self._us = None; self._corpus = None; self._module = None; self._step = None; self._path = None
        self.tb = toolbake.ToolBake(self.root, record, os.path.join(self.data, "tc"), read_game=self.read_game, ref=self.ref if record else None, log=log)
        self.tb.prime = lambda datas: self.corpus().prime(datas)
        if record and region != "us": self.tb.port = lambda: importlib.import_module("regioncc")      # (tools/, on the path of a step that compiles)
        man = os.path.join(self.data, "tc_%s_%s.json" % (game, region))
        if not record and os.path.isfile(man):
            with REAL_OPEN(man) as f: self.tb.man = json.load(f)
        elif record: self.tb.man = dict(format=1, cmds={})
        self.pixels = os.path.join(self.data, "pixels")
        self.shim = toolbake.Shim(self.tb)

    @staticmethod
    def key(p): return os.path.normcase(os.path.abspath(p))

    # ---- the user's disc: game words of recorded code, and of the tool sources
    def files(self):
        if self._files is None:
            self._disc = cdrom.Disc(self.image); self._files = {n: (l, s) for n, l, s in self._disc.walk()}
        return self._files

    def read_game(self, name, off, n):
        f = self.files()
        if name.startswith(US):
            if self._us is None: self._us = us_files(self.game, self.region, self._disc, f, self.data)
            return self._us[name][off:off + n]
        if name not in f: raise BuildError("the builder's data refers to %s, which is not on the disc" % name, "toolchain")
        lba, size = f[name]
        return self._disc.read(lba + off // 2048, off % 2048 + n)[off % 2048:]

    def corpus(self):
        if self._corpus is None:
            self.files(); self._corpus = disc_corpus(self._disc, self.R.REGIONS[self.game][self.region]["exe"], self.game, self.region)
        return self._corpus

    def ref(self, data):
        from xvb import gameref
        return gameref.encode(data, self.corpus())

    # ---- hooks
    def _overlay(self, k):
        ov = self.overlays.get(k)
        if ov is None and k.endswith(".bin") and self._exists(k[:-4] + ".ovl"): ov = self.overlays[k] = load(self.image, k[:-4] + ".ovl")
        return ov

    _exists = staticmethod(os.path.exists)

    @contextlib.contextmanager
    def hooks(self):
        S = self
        real = dict(open=builtins.open, ioopen=io.open, copyfile=shutil.copyfile, copy2=shutil.copy2, copy=shutil.copy, getsize=os.path.getsize, exists=os.path.exists,
                    isfile=os.path.isfile, stat=os.stat, replace=os.replace, rename=os.rename, remove=os.remove, unlink=os.unlink,
                    sha1=hashlib.sha1, ppe=concurrent.futures.ProcessPoolExecutor, tpe=concurrent.futures.ThreadPoolExecutor)
        rootk = S.key(S.root) + os.sep

        def name(p):
            try: return S.key(os.fsdecode(p))
            except TypeError: return None

        def note(p, k):
            if k.startswith(rootk): S.written[k] = os.path.abspath(os.fsdecode(p)); S.gone.discard(k)

        def _open(path, mode="r", *a, **kw):
            if isinstance(path, (str, bytes, os.PathLike)):
                k = name(path); ov = S._overlay(k)
                if ov is not None:
                    if mode != "rb" and "+" not in mode and "a" not in mode and "r" not in mode: raise BuildError("an image is written from scratch: %s" % path)
                    return cdrom.OverlayFile(ov)
                if k == S.disc_key:
                    assert not set(mode) & set("w+ax"), "the disc image is read only"
                    if not a and "buffering" not in kw: kw["buffering"] = cdrom.READ_AHEAD
                    return real["open"](S.image, mode, *a, **kw)
                if set(mode) & set("w+ax"):
                    if sys.platform == "emscripten" and os.path.islink(path):       # a file of another worker: this worker's own copy from now on
                        b = b"" if "w" in mode else real["open"](path, "rb").read()
                        real["remove"](path); real["open"](path, "wb").write(b)
                    if APART and k.startswith(rootk): os.makedirs(os.path.dirname(k), exist_ok=True)      # (made by a step in another worker)
                    note(path, k)
                elif S.record:
                    S.tb.note_open(os.fsdecode(path), mode)
                    if k.startswith(rootk) and k not in S.written: S.read_files.add(k)
                if BLOBS and not a and "buffering" not in kw: kw["buffering"] = cdrom.READ_AHEAD
            return real["open"](path, mode, *a, **kw)

        def _copyfile(src, dst, *a, **kw):
            ks, kd = name(src), name(dst)
            if ks == S.disc_key or ks == S.key(S.image): S.overlays[kd] = cdrom.Overlay(S.image); S.made.add(kd); return dst
            ov = S._overlay(ks)
            if ov is not None:
                p = ks[:-4] + ".ovl"; assert S._exists(p), "a copy of an unfinished image"
                S.overlays[kd] = load(S.image, p); S.made.add(kd); return dst
            with _open(src, "rb") as f, _open(dst, "wb") as g: shutil.copyfileobj(f, g)
            return dst

        def _copy(src, dst, *a, **kw):
            if os.path.isdir(dst): dst = os.path.join(dst, os.path.basename(src))
            return _copyfile(src, dst)

        def special(k): return k == S.disc_key or k is not None and S._overlay(k) is not None

        def _getsize(p):
            k = name(p); ov = S._overlay(k)
            if ov is not None: return ov.nsec * SEC
            return real["getsize"](S.image if k == S.disc_key else p)

        def _stat(p, *a, **kw):
            k = name(p) if isinstance(p, (str, bytes, os.PathLike)) else None
            if k == S.disc_key:                                      # names of caches: the same on every machine
                st = real["stat"](S.image); return os.stat_result((st.st_mode, 0, 0, 1, 0, 0, st.st_size, 0, 0, 0))
            ov = S._overlay(k) if k else None
            if ov is not None: return os.stat_result((0o100666, 0, 0, 1, 0, 0, ov.nsec * SEC, 0, 0, 0))
            return real["stat"](p, *a, **kw)

        def _move(f):
            def g(a, b, *x, **kw):
                ka, kb = name(a), name(b)
                if ka in S.made: S.overlays[kb] = S.overlays.pop(ka); S.made.discard(ka); S.made.add(kb); return None      # an image that gets its name when it is complete
                r = f(a, b, *x, **kw)
                for k in [k for k in S.written if k == ka or k.startswith(ka + os.sep)]:
                    del S.written[k]; k2 = kb + k[len(ka):]; S.written[k2] = k2; S.gone.discard(k2)
                return r
            return g

        def _del(f):
            def g(p, *x, **kw):
                k = name(p); r = f(p, *x, **kw)
                S.written.pop(k, None); S.gone.add(k); return r
            return g

        def _sha1(data=b"", **kw):
            if isinstance(data, cdrom.WholeImage): return cdrom.HashShim.sha1(data)
            return real["sha1"](data, **kw)
        for m, n, f in ((builtins, "open", _open), (io, "open", _open), (shutil, "copyfile", _copyfile), (shutil, "copy", _copy), (shutil, "copy2", _copy),
                        (os.path, "getsize", _getsize), (os.path, "exists", lambda p: special(name(p)) or real["exists"](p)),
                        (os.path, "isfile", lambda p: special(name(p)) or real["isfile"](p)), (os, "stat", _stat), (os, "replace", _move(real["replace"])),
                        (os, "rename", _move(real["rename"])), (os, "remove", _del(real["remove"])), (os, "unlink", _del(real["unlink"])), (hashlib, "sha1", _sha1),
                        (concurrent.futures, "ProcessPoolExecutor", self.pool_class())): setattr(m, n, f)
        if sys.platform == "emscripten": concurrent.futures.ThreadPoolExecutor = Serial
        self.shim.install(); runs_ = {n: getattr(subprocess, n) for n in ("check_call", "call", "check_output", "run")}
        for n in runs_: setattr(subprocess, n, self._script(runs_[n], n))
        kernels._after = self._after
        try: yield
        finally:
            for n, f in runs_.items(): setattr(subprocess, n, f)
            self.shim.uninstall(); kernels._after = None
            builtins.open, io.open, shutil.copyfile, shutil.copy, shutil.copy2 = real["open"], real["ioopen"], real["copyfile"], real["copy"], real["copy2"]
            os.path.getsize, os.path.exists, os.path.isfile, os.stat = real["getsize"], real["exists"], real["isfile"], real["stat"]
            os.replace, os.rename, os.remove, os.unlink, hashlib.sha1 = real["replace"], real["rename"], real["remove"], real["unlink"], real["sha1"]
            concurrent.futures.ProcessPoolExecutor, concurrent.futures.ThreadPoolExecutor = real["ppe"], real["tpe"]

    def _after(self, module, path):
        """right after a tool module was imported (kernels._exec)"""
        if self.record and path: self.read_files.add(self.key(path))
        if path.endswith("/tools/mkdisc.py"): module.fix_sector = cdrom.mark_for_seal
        if path.endswith("/tools/regionscan.py"): module.every, module.added = self.new_words, lambda image, stock, skip=(): self.new_words(image, skip)
        if path.endswith("/tools/logopatch.py"):
            draw = module.logo_pixels; module.logo_pixels = lambda rect=module.LOGO_RECT: self.picture("logo_%d_%d_%d_%d" % tuple(rect), lambda: draw(rect))

    def new_words(self, image, skip=()):
        """regionscan.every, .added: (first sector, words) of the runs of sectors that are not the disc's"""
        import numpy as np
        ov = self._overlay(self.key(image)); run = []
        for s in changed(ov) + [None]:
            if run and s != run[-1] + 1: yield run[0], np.frombuffer(b"".join(bytes(ov.read_sector(x))[24:2072] for x in run), "<u4"); run = []
            if s is not None and s not in skip: run.append(s)

    def picture(self, name, draw):
        """our own pictures that need a drawing library: made while recording, stored in builder/data/tag20/pixels"""
        p = os.path.join(self.pixels, name + ".bin")
        if self.record:
            Alone.drawing = True
            try: b = draw()
            finally: Alone.drawing = False
            os.makedirs(self.pixels, exist_ok=True)
            with REAL_OPEN(p, "wb") as f: f.write(b)
            return b
        with REAL_OPEN(p, "rb") as f: return f.read()

    def _script(self, run, kind):
        """subprocess calls of a tool: another tool runs in this process, anything else but the compiler is refused"""
        def call(cmd, *a, **k):
            if self.tb.is_tool(cmd): return run(cmd, *a, **k)
            if isinstance(cmd, (list, tuple)) and len(cmd) > 1 and str(cmd[0]) == sys.executable and str(cmd[1]).endswith(".py"):
                return self.nested([str(c) for c in cmd[1:]], k)
            raise BuildError("a tool wants to run %s" % (cmd if isinstance(cmd, str) else " ".join(map(str, cmd[:3]))), "toolchain")
        return call

    def nested(self, cmd, k):
        raise BuildError("a tool wants to run %s" % cmd[0], "toolchain")

    def pool_class(self):
        S = self

        class Pool:
            def __init__(self, max_workers=None, mp_context=None, initializer=None, initargs=(), **k): self.init = initializer; assert not initargs

            def map(self, fn, *its, timeout=None, chunksize=1):
                i = S._maps; S._maps += 1
                items = [tuple(x) for x in zip(*its)]
                if i < len(S._results): return iter(pickle.loads(b) for b in S._results[i])
                mod = fn.__module__ if fn.__module__ != "__main__" else None
                raise Fork(i, mod, fn.__qualname__, items, self.init.__qualname__ if self.init else None,
                           {k: v for k, v in os.environ.items() if S._env.get(k) != v})

            def __enter__(self): return self
            def __exit__(self, *a): return False
            def shutdown(self, *a, **k): pass
        return Pool

    # ---- running a step
    def purge(self):
        """forget the tool modules of the step before (other steps use the same module names)"""
        r = self.key(self.root) + os.sep
        for n, m in list(sys.modules.items()):
            f = getattr(m, "__file__", None)
            if f and self.key(f).startswith(r): del sys.modules[n]
            elif n.split(".")[0] == "pepa": del sys.modules[n]
        self._module = None; gc.collect()                            # what they kept (decoded graphics, sound banks) goes with them

    @contextlib.contextmanager
    def step(self, key, argv0="__main__"):
        """the process state a tool finds: folder, arguments, environment, module path"""
        s = self.steps[key]; R = self.R; root = self.root
        script = os.path.join(root, *s.script.split("/"))
        args = R.argv(s, self.game, self.region, root, self.name, self.arcade, self.workers)
        env = R.environment(s, self.game, self.region, root, self.name, self.arcade, self.workers)
        env.update(PEPA_PROJECT=root, PEPA_CONFIG=os.path.join(root, "no-config.json"))
        env["NUMBA_CACHE_DIR"] = os.path.join(root, "work", "nbcache")
        if not self.record: env["XVSF_MIPS_PREFIX"] = env["MIPS_PREFIX"] = os.path.join(root, "notools", "mipsel-none-elf-")
        old = dict(os.environ); old_path, old_argv, old_cwd = list(sys.path), sys.argv, os.getcwd()
        if self._step != key: self.purge(); self._step = key; self._path = None
        os.environ.update(env); sys.argv = [script] + args
        sys.path[:] = self._path or [os.path.dirname(script), os.path.join(root, "pylib")] + old_path      # what the step's modules added stays for its jobs: they are not imported again
        os.chdir(os.path.join(root, *s.cwd.split("/")) if s.cwd else root)
        self._env = dict(os.environ)                                 # what a tool sets later goes along to its jobs, as to child processes
        try:
            with Alone(self.record), self.hooks(): yield s, script
        finally:
            os.chdir(old_cwd); self._path = list(sys.path); sys.path[:] = old_path; sys.argv = old_argv
            for k in set(os.environ) - set(old): del os.environ[k]
            os.environ.update(old)

    def module(self, script, name):
        m = types.ModuleType(name); m.__file__ = script; m.__builtins__ = builtins
        spec = importlib.util.spec_from_file_location(name, script); m.__spec__ = None if name == "__main__" else spec; m.__loader__ = spec.loader
        with REAL_OPEN(script, "rb") as f: code = compile(f.read(), script, "exec")
        if self.record: self.read_files.add(self.key(script))
        old = sys.modules.get("__main__"); sys.modules["__main__"] = m
        return m, code, old

    def main(self, key, results=()):
        """run a step -> dict(done=True, files=...) or dict(fork=[jobs])"""
        self._results = list(results); self._maps = 0; self.made = set(); self.written = {}; self.gone = set(); t0 = time.time()
        out = dict(step=key); self._step = None
        for o in self.steps[key].out:                                # an image of a run before: a tool may refuse to write over it
            o = os.path.join(self.root, *self.R.fill(o, self.root, self.name).split("/"))
            if o.endswith(".bin") and os.path.isfile(o[:-4] + ".ovl"): os.remove(o[:-4] + ".ovl")
        with self.step(key) as (s, script):
            self.purge()
            m, code, old = self.module(script, "__main__")
            try:
                with contextlib.redirect_stdout(Log(self.log, key)):
                    try: exec(code, m.__dict__)
                    except SystemExit as ex:
                        if ex.code not in (None, 0): raise BuildError("%s: %s" % (s.title, ex.code), "tool")
            except Fork as f:
                out["fork"] = [("job", key, (f.module, f.function, f.initializer, f.env), pickle.dumps(x)) for x in f.items]
            finally: sys.modules["__main__"] = old
            if "fork" not in out:
                for k in sorted(self.made):
                    p = k[:-4] + ".ovl"; t1 = time.time()
                    with REAL_OPEN(p, "wb") as g: save(self.overlays[k], g.write)
                    self.written[p] = p; self.log("sealed %d sectors, %.1f s" % (len(changed(self.overlays[k])), time.time() - t1))
        self.overlays.clear()
        return self.result(out, t0)

    def job(self, key, fn, args):
        self.made = set(); self.written = {}; self.gone = set(); t0 = time.time(); module, function, init, env = fn
        with self.step(key) as (s, script), contextlib.redirect_stdout(Log(self.log, key)):
            os.environ.update(env)
            if self._module is None:
                m, code, old = self.module(script, "__mp_main__")
                try: sys.modules["__mp_main__"] = m; exec(code, m.__dict__); kernels.patch(m)
                finally: sys.modules["__main__"] = old
                self._module = m
                if init: getattr(m, init)()
            m = sys.modules["__main__"]; sys.modules["__main__"] = self._module
            try:
                f = getattr(importlib.import_module(module) if module else self._module, function)
                r = f(*pickle.loads(args))
            finally: sys.modules["__main__"] = m
        return self.result(dict(step=key, value=pickle.dumps(r)), t0)

    def result(self, out, t0):
        out["files"] = sorted(p for p in self.written.values() if os.path.isfile(p)); out["gone"] = sorted(self.gone); out["time"] = time.time() - t0
        if self.record:
            self.tb.keep_read_outputs()
            out["cmds"], self.tb.man["cmds"] = self.tb.man["cmds"], {}
            out["read"] = sorted(self.read_files); self.read_files = set(); out["refused"] = dict(kernels.CALLS)
        return out

    def run_task(self, task):
        """-> what main() or job() returns, with made = sprite files and samples encoded by it"""
        from xvb.ckernels import MADE
        before = dict(MADE); out = self.main(task[1], task[2]) if task[0] == "main" else self.job(*task[1:])
        out["made"] = {k: n - before[k] for k, n in MADE.items()}; return out


class Log(io.TextIOBase):
    def __init__(self, log, key): self.log, self.k, self.buf = log, key, ""
    def writable(self): return True

    def write(self, s):
        self.buf += s
        while "\n" in self.buf:
            l, self.buf = self.buf.split("\n", 1); self.log("%s: %s" % (self.k, l.rstrip()))
        return len(s)


class Serial:
    """ThreadPoolExecutor where there are no threads"""

    def __init__(self, *a, **k): pass
    def map(self, f, *its, **k): return iter([f(*x) for x in zip(*its)])

    def submit(self, f, *a, **k):
        r = concurrent.futures.Future()
        try: r.set_result(f(*a, **k))
        except Exception as ex: r.set_exception(ex)
        return r
    def shutdown(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
