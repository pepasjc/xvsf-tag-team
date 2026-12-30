"""C kernels: the hot loops of pepa modules written once in C, compiled twice, preferred over the Python code.

    pepa/ck/<lib>.c   one C file per area (no libc; scratch memory from the caller), with pepa/ck/ck.h
    native            gcc -> <PEPA_HOME>/ck/<lib>-<sha>.dll|.so, built on first use, called with ctypes (CPython)
    WebAssembly       clang --target=wasm32 (wasi-sdk) -> pepa/ck/<lib>.wasm, committed; a page built by pepa.web.make
                      embeds it when its bundle uses the library, and the worker installs it inside Pyodide
                      (pepa/web/static/ck.js -> pepa.web.host.use_ck -> install_wasm)

A module that has a C kernel keeps its Python (or numba) function as the reference and the fallback and calls the C
one when the library is available:

    from pepa.core import ckernels
    _CK = ckernels.lib(NAME)                      # pepa/ck/NAME.c (a literal string: pepa.web.make finds it)
    def compress_block(data, max_chain=16):
        raw = _CK.raw()                           # None: no compiler / no wasm / switched off
        if raw is not None: ...                   # raw("lz4_compress", outs, *args)
        return compress_block_py(data, max_chain)

raw(name, outs, *args): args are Python ints (passed as int32) or contiguous numpy arrays (passed as pointers);
`outs` lists the indexes of the arrays the C function writes (the WebAssembly side copies those back; ctypes writes
the arrays in place).  Call(...) below builds such argument lists with the dtype conversions.

Switches: PEPA_CK=0 (or "python") turns every C kernel off (environment variable, any pepa.core.config source);
PEPA_CK=wasm takes the .wasm through wasmtime even with a compiler;
a page opened with ?ck=0 switches them off in the browser.  ckernels.force(False/True/None) does it in code (tests).

Compilers (pepa.core.config keys): CK_CC (gcc or clang for the host; default C:/w64devkit/bin/gcc.exe, then gcc / cc
on PATH), WASI_SDK (wasi-sdk root, for the .wasm; default C:/tools/wasi-sdk, /opt/wasi-sdk).  Without a host
compiler the committed .wasm runs through the wasmtime package when it is installed, else the Python code, silently.

    python -m pepa.core.ckernels build [LIB...]     rebuild pepa/ck/<lib>.wasm (+ .wasm.src = source SHA-1)
    python -m pepa.core.ckernels native [LIB...]    build the native libraries now, print their paths
    python -m pepa.core.ckernels status             which libraries load, and their wasm freshness

Docs: docs/web.md "C kernels".
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

CK_DIR = Path(__file__).resolve().parents[1] / "ck"
LIBS: dict[str, "Lib"] = {}
_WASM: dict[str, object] = {}                 # lib -> js call function (pages)
_forced: bool | None = None
_warned: set[str] = set()
_lock = threading.Lock()


def force(on: bool | None) -> None:
    """True / False: C kernels on / off for this process regardless of PEPA_CK; None: back to the environment."""
    global _forced
    _forced = on
    for lb in LIBS.values():
        lb._raw = None


def enabled() -> bool:
    if _forced is not None:
        return _forced
    return _setting() not in ("0", "python", "off", "no", "false")


def _setting() -> str:
    v = os.environ.get("PEPA_CK")
    if v is None:
        try:
            from pepa.core import config
            v = config.get("PEPA_CK")
        except Exception:
            v = None
    return str(v).strip().lower()


def available() -> list[str]:
    """The libraries that have a C source in pepa/ck."""
    return sorted(p.stem for p in CK_DIR.glob("*.c"))


def lib(name: str) -> "Lib":
    if name not in LIBS:
        LIBS[name] = Lib(name)
    return LIBS[name]


def install_wasm(name: str, js_call) -> None:
    """A page's worker hands over the WebAssembly build of lib `name` (pepa/web/static/ck.js: CK.create(bytes).call)."""
    _WASM[name] = js_call
    lib(name)._raw = None


class Lib:
    def __init__(self, name: str):
        self.name = name
        self.c = CK_DIR / f"{name}.c"
        self.wasm = CK_DIR / f"{name}.wasm"
        self._raw = None                     # None: not resolved yet; False: unavailable

    @property
    def sources(self) -> list[Path]:
        return [self.c, CK_DIR / "ck.h"]

    def src_sha1(self) -> str:
        return source_sha1(self.c)

    def raw(self):
        """-> raw(name, outs, *args), or None (switched off, no compiler, no wasm in this page)"""
        if not enabled():
            return None
        if self._raw is None:
            if sys.platform == "emscripten":
                js = _WASM.get(self.name)
                if js is None:
                    return None              # (not cached: the worker may install it later)
                self._raw = wasm_raw(js)
            else:
                with _lock:
                    if self._raw is None:
                        p = None if _setting() == "wasm" else self.build_native()
                        self._raw = ctypes_raw(p) if p else (wasmtime_raw(self.wasm) or False)
        return self._raw or None

    def use(self, raw) -> None:
        """Run this library through `raw` from now on (tests: node_raw(name) = the .wasm under Node); None: back to
        the normal choice."""
        self._raw = raw

    # ---------------------------------------------------------------- native build
    def native_path(self) -> Path:
        ext = ".dll" if os.name == "nt" else (".dylib" if sys.platform == "darwin" else ".so")
        return cache_dir() / f"{self.name}-{self.src_sha1()[:16]}{ext}"

    def build_native(self, force_build: bool = False) -> Path | None:
        """-> the shared library (built when missing), or None without a compiler / on a compile error (warned once)"""
        if not self.c.is_file():
            return None
        out = self.native_path()
        if out.is_file() and not force_build:
            return out
        cc = host_cc()
        if not cc:
            return None
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + f".tmp{os.getpid()}")
        cmd = [cc, "-O2", "-shared", "-fPIC", "-o", str(tmp), str(self.c)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True)
        except OSError as e:
            return self._fail(f"{cc}: {e}")
        if r.returncode != 0 or not tmp.is_file():
            return self._fail((r.stderr or r.stdout).strip()[-2000:])
        try:
            os.replace(tmp, out)
        except OSError:                      # another process built and loaded it meanwhile
            tmp.unlink(missing_ok=True)
            if not out.is_file():
                return None
        return out

    def _fail(self, msg: str):
        if self.name not in _warned:
            _warned.add(self.name)
            sys.stderr.write(f"pepa.ckernels: {self.name}.c did not build, using the Python code:\n{msg}\n")
        return None

    # ---------------------------------------------------------------- wasm build
    def build_wasm(self) -> Path:
        compile_wasm(self.c, self.wasm)
        self.wasm.with_name(self.wasm.name + ".src").write_bytes((self.src_sha1() + "\n").encode())
        return self.wasm

    def wasm_fresh(self) -> bool:
        s = self.wasm.with_name(self.wasm.name + ".src")
        return self.wasm.is_file() and s.is_file() and s.read_text(encoding="utf-8").strip() == self.src_sha1()


def source_sha1(c: Path) -> str:
    """SHA-1 of a kernel source as Lib.src_sha1 counts it: the .c file, then the ck.h next to it (CRLF as LF)."""
    h = hashlib.sha1()
    for f in (Path(c), Path(c).with_name("ck.h")):
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def compile_wasm(c: Path, out: Path) -> Path:
    """clang --target=wasm32 (wasi-sdk) of one kernel source -> out."""
    clang = wasm_cc()
    if not clang:
        raise SystemExit("no clang for wasm32: install wasi-sdk (config WASI_SDK)")
    cmd = [clang, "--target=wasm32", "-O2", "-mbulk-memory", "-nostdlib", "-Wl,--no-entry", "-Wl,--export-dynamic",
           "-Wl,--export=__heap_base", "-o", str(out), str(c)]
    subprocess.run(cmd, check=True)
    return Path(out)


def cache_dir() -> Path:
    from pepa.core import config
    d = config.get("PEPA_CK_DIR")
    if d:
        return Path(d)
    home = config.get("PEPA_HOME") or str(Path.home() / ".pepa")
    return Path(home) / "ck"


def _first(cands) -> str | None:
    return next((str(c) for c in cands if c and Path(c).is_file()), None)


def host_cc() -> str | None:
    from pepa.core import config
    return _first([config.get("CK_CC"), "C:/w64devkit/bin/gcc.exe", shutil.which("gcc"), shutil.which("cc"),
                   shutil.which("clang")])


def wasm_cc() -> str | None:
    from pepa.core import config
    roots = [config.get("WASI_SDK"), "C:/tools/wasi-sdk", "/opt/wasi-sdk"]
    return _first([Path(r) / "bin" / n for r in roots if r for n in ("clang.exe", "clang")])


# ---------------------------------------------------------------- backends
def _s32(v) -> int:
    v = int(v) & 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def ctypes_raw(path):
    import ctypes
    import numpy as np
    dll = ctypes.CDLL(str(path))
    fns = {}

    def raw(name, outs, *args):
        f = fns.get(name)
        if f is None:
            f = fns[name] = getattr(dll, name)
            f.restype = ctypes.c_int32
        cargs = []
        for a in args:
            if isinstance(a, np.ndarray):
                cargs.append(ctypes.c_void_p(a.ctypes.data))
            elif a is None:
                cargs.append(ctypes.c_void_p(0))
            else:
                cargs.append(ctypes.c_int32(_s32(a)))
        return f(*cargs)
    raw.backend = "native"
    raw.path = str(path)
    return raw


def wasmtime_raw(path):
    """The committed .wasm through the wasmtime package (pip install wasmtime), for command lines without a C
    compiler; None without the package or the file.  One instance a process: calls take turns."""
    if not Path(path).is_file():
        return None
    try:
        import wasmtime
    except ImportError:
        return None
    import ctypes
    import numpy as np
    engine = wasmtime.Engine()
    store = wasmtime.Store(engine)
    inst = wasmtime.Instance(store, wasmtime.Module.from_file(engine, str(path)), [])
    ex = inst.exports(store)
    mem = ex["memory"]
    base = (ex["__heap_base"].value(store) + 7) & ~7
    lock = threading.Lock()

    def raw(name, outs, *args):
        with lock:
            need, at = base, []
            for a in args:
                at.append(need)
                if isinstance(a, np.ndarray):
                    need += (a.nbytes + 7) & ~7
            short = need - mem.data_len(store)
            if short > 0:
                mem.grow(store, -(-short // 65536))
            p = ctypes.addressof(mem.data_ptr(store).contents)
            cargs = []
            for a, o in zip(args, at):
                if isinstance(a, np.ndarray):
                    ctypes.memmove(p + o, a.ctypes.data, a.nbytes)
                    cargs.append(o)
                else:
                    cargs.append(0 if a is None else _s32(a))
            r = ex[name](store, *cargs)
            p = ctypes.addressof(mem.data_ptr(store).contents)
            for i in outs:
                ctypes.memmove(args[i].ctypes.data, p + at[i], args[i].nbytes)
            return r
    raw.backend = "wasmtime"
    raw.path = str(path)
    return raw


def wasm_raw(js_call):
    """js_call(name, outMask, *args): ck.js CK.create(bytes).call (numpy arrays arrive as PyProxies)"""
    import numpy as np

    def raw(name, outs, *args):
        mask = 0
        for i in outs:
            mask |= 1 << i
        return int(js_call(name, mask, *[a if isinstance(a, np.ndarray) else (0 if a is None else _s32(a)) for a in args]))
    raw.backend = "wasm"
    return raw


_node = None
_node_lock = threading.Lock()


def node_raw(name: str):
    """raw() of lib `name` running its .wasm under Node (pepa/web/node/ck_node.cjs, one process for all libraries):
    the same arguments and results as a page's.  raw.ms sums the time spent in WebAssembly.  Needs node (config
    NODE)."""
    import base64
    import json
    import numpy as np
    global _node
    if _node is None or _node.poll() is not None:
        from pepa.core import config
        node = config.tool("NODE") or shutil.which("node")
        if not node:
            raise RuntimeError("node_raw: no node (config NODE)")
        js = Path(__file__).resolve().parents[1] / "web" / "node" / "ck_node.cjs"
        _node = subprocess.Popen([node, str(js)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def raw(name_, outs, *args):
        mask, enc = 0, []
        for i in outs:
            mask |= 1 << i
        for a in args:
            if isinstance(a, np.ndarray):
                enc.append({"b": base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()})
            else:
                enc.append(None if a is None else _s32(a))
        with _node_lock:                     # one pipe: callers on several threads (encode_many) take turns
            _node.stdin.write(json.dumps(dict(lib=name, name=name_, mask=mask, args=enc)) + "\n")
            _node.stdin.flush()
            rep = json.loads(_node.stdout.readline())
        if "error" in rep:
            raise RuntimeError("ck_node: " + rep["error"])
        for k, b in rep["outs"].items():
            a = args[int(k)]
            a.reshape(-1).view(np.uint8)[:] = np.frombuffer(base64.b64decode(b), np.uint8)
        raw.ms += rep["ms"]
        return int(rep["r"])
    raw.backend = "node"
    raw.ms = 0.0
    return raw


# ---------------------------------------------------------------- argument lists
class Call:
    """Collects converted arguments: i(int), a(array, dtype) an input, o(array, dtype) an output (a converted copy
    when the caller's array has another dtype or layout, written back after the call)."""

    def __init__(self):
        self.args, self.outs, self.back = [], [], []

    def i(self, v):
        self.args.append(int(v))
        return self

    def null(self):
        self.args.append(None)
        return self

    def a(self, x, dt):
        import numpy as np
        self.args.append(np.ascontiguousarray(np.asarray(x).reshape(-1), dt))
        return self

    def o(self, x, dt):
        import numpy as np
        flat = x.reshape(-1) if x.flags.c_contiguous else None
        if flat is not None and flat.dtype == dt:
            c = flat
        else:
            c = np.ascontiguousarray(x.reshape(-1), dt)
            self.back.append((x, c))
        self.outs.append(len(self.args))
        self.args.append(c)
        return self

    def run(self, raw, name):
        r = raw(name, self.outs, *self.args)
        for x, c in self.back:
            x[...] = c.reshape(x.shape)
        return r


def _main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "native", "status"])
    ap.add_argument("libs", nargs="*")
    a = ap.parse_args(argv)
    names = a.libs or available()
    for n in names:
        lb = lib(n)
        if a.cmd == "build":
            p = lb.build_wasm()
            print(f"{p}  {p.stat().st_size} bytes  src {lb.src_sha1()[:12]}")
        elif a.cmd == "native":
            print(f"{n}: {lb.build_native(force_build=True) or 'no compiler (CK_CC)'}")
        else:
            nat = lb.native_path()
            print(f"{n:12s} native {'built' if nat.is_file() else 'not built'} ({nat})  "
                  f"wasm {'fresh' if lb.wasm_fresh() else 'STALE or missing'}  enabled={enabled()}")


if __name__ == "__main__":
    sys.exit(_main())
