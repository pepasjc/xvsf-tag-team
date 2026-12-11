"""Shared parts of builder/record: configuration, the release table, timing log, builder runs.

Machine paths come from local_paths.json (tools/cfg.py; keys in local_paths.example.json):
    ARCADE_DIR      folder with the FBNeo arcade zips (xmvsfu.zip, xmvsf.zip, mshvsf.zip, mvsc.zip ...)
    PYODIDE_DIR     a pyodide 0.25.1 folder (npm pyodide@0.25.1 node_modules/pyodide) for the page-path builds
    mips            the MIPS compiler prefix (record steps only)
    MVC_FLAGS, MVC_FXTREE   the MvC recipe's flags file / effects tree (MvC trace step only)
The discs are the project's own dumps (tools/paths.py GAMES: disc/xvsf.bin, games/<game>/disc/<game>.bin).
The reference images (for the trace steps) are in each game's build folder; the release SHA-1s are in recipes.json.
"""
import contextlib, glob, hashlib, json, os, re, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
BUILDER = os.path.dirname(HERE)
REPO = os.path.dirname(BUILDER)
TOOLS = os.path.join(REPO, "tools")
for p in (BUILDER, TOOLS):
    if p not in sys.path: sys.path.insert(0, p)

PY = sys.executable
CLI = {"xvsf": os.path.join(BUILDER, "build.py"), "mshvsf": os.path.join(BUILDER, "mshb", "cli.py"),
       "mvc": os.path.join(BUILDER, "mvcb", "cli.py")}
BUILD_DIR = {"xvsf": os.path.join(REPO, "build"), "mshvsf": os.path.join(REPO, "games", "mshvsf", "build"),
             "mvc": os.path.join(REPO, "games", "mvc", "build")}
GAMES = ("xvsf", "mshvsf", "mvc")
CCLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ccli.py")   # (2026-12-08) every CLI run with the C kernels
WORK = os.path.join(REPO, "work", "record")              # persistent work folders (caches kept between runs and releases)
# MSHvSF sprite tiers and sound levels: made once per content key for every work folder (mshb.pipeline._shared)
os.environ.setdefault("MSHB_SHARED_CACHE", os.path.join(WORK, "cache", "mshvsf"))


def cfg(key, default=""):
    import cfg as _c
    return _c.get(key, default)


def recipes():
    return json.load(open(os.path.join(HERE, "recipes.json"), encoding="utf-8"))


def images(game=None):
    return [r for r in recipes()["images"] if game in (None, "all", r["game"])]


def tools_build():
    """tools/build.py (the game builds' release recipes), loaded by its path: a bare `import build` finds
    builder/build.py instead once builder/ is first on sys.path"""
    import importlib.util
    if "tools_build" not in sys.modules:
        tools = os.path.join(REPO, "tools")
        if tools not in sys.path: sys.path.append(tools)                  # (its own imports: paths, toolenv ...)
        spec = importlib.util.spec_from_file_location("tools_build", os.path.join(tools, "build.py"))
        m = importlib.util.module_from_spec(spec); sys.modules["tools_build"] = m; spec.loader.exec_module(m)
    return sys.modules["tools_build"]


def disc(game):
    import paths
    return str(paths.GAMES[game]["image_bin"])


def arcade_zips(setname):
    """the zips of an arcade set (local_paths ARCADE_DIR) -> [paths] or [] when one is missing"""
    d = cfg("ARCADE_DIR", "")
    if not d: return []
    zs = [os.path.join(d, z) for z in recipes()["arcade_sets"][setname]]
    return zs if all(os.path.isfile(z) for z in zs) else []


def sha1_file(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""): h.update(b)
    return h.hexdigest()


def nogcc_env(base=None):
    """an environment in which no MIPS compiler can be found (the builder never compiles: proves it)"""
    e = dict(base or os.environ)
    nowhere = os.path.join(WORK, "no-such-compiler", "mipsel-none-elf-")
    e["XVSF_MIPS_PREFIX"] = e["PEPA_MIPS_PREFIX"] = nowhere
    e["PATH"] = os.pathsep.join(d for d in e.get("PATH", "").split(os.pathsep)
                                if not re.search("gcc|ps1dev|mips", d, re.I) and not glob.glob(os.path.join(d, "mips*-gcc*")))
    return e


class Log:
    """record.log (every line, time-stamped) + timings.json (every step: name, seconds, start, end)"""
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.folder = folder; self.t0 = time.time(); self.lock = threading.Lock()
        self.f = open(os.path.join(folder, "record.log"), "a", encoding="utf-8")
        self.steps = []

    def say(self, *a):
        s = "[%s +%5.0fs] %s" % (time.strftime("%H:%M:%S"), time.time() - self.t0, " ".join(str(x) for x in a))
        with self.lock:
            print(s, flush=True); self.f.write(s + "\n"); self.f.flush()

    @contextlib.contextmanager
    def step(self, name, **info):
        t = time.time(); self.say("> " + name)
        ok = False
        try:
            yield; ok = True
        finally:
            d = time.time() - t
            with self.lock:
                self.steps.append(dict(step=name, seconds=round(d, 1), start=round(t - self.t0, 1), end=round(t - self.t0 + d, 1), ok=ok, **info))
                json.dump(dict(started=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.t0)), total=round(time.time() - self.t0, 1),
                               steps=self.steps), open(os.path.join(self.folder, "timings.json"), "w"), indent=1)
            self.say("< %s %s %.0f s" % (name, "ok" if ok else "FAILED", d))


def run_cli(game, args, work, out, env=None, name="img", jobs=3, log=None):
    """one builder command-line run -> dict(sha1, rc, secs, times {stage: s}, tail)"""
    os.makedirs(out, exist_ok=True)
    cmd = [PY, CCLI, game, CLI[game], "--disc", disc(game), "--out", out, "--work", work, "--name", name, "--jobs", str(jobs)] + list(args)
    t = time.time()
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, cwd=REPO)
    secs = time.time() - t
    sha = next((l.split()[1] for l in r.stdout.splitlines() if l.startswith("SHA-1")), None)
    times = {}
    tab = r.stdout.split("stage                seconds")[-1] if "stage                seconds" in r.stdout else ""
    for l in tab.splitlines():
        m = re.match(r"\s+(\S+)\s+([\d.]+)$", l)
        if m: times[m.group(1)] = float(m.group(2))
    m = re.search(r"\((\d+) bytes, ", r.stdout)
    res = dict(sha1=sha, rc=r.returncode, secs=round(secs, 1), times=times, cmd=" ".join(args), size=int(m.group(1)) if m else None,
               tail=(r.stdout[-1500:] + r.stderr[-2500:]) if (sha is None or r.returncode not in (0, 1)) else "")
    if log: log.say("  %s %-18s %s  %5.0f s  %s" % (game, " ".join(args) or "(release)", sha, secs, " ".join("%s %.0f" % kv for kv in times.items())))
    return res


def parallel(jobs, n):
    """run callables in up to n threads -> results in order (an exception is returned as the result)"""
    out = [None] * len(jobs); it = iter(range(len(jobs))); lk = threading.Lock()

    def worker():
        while True:
            with lk:
                i = next(it, None)
            if i is None: return
            try: out[i] = jobs[i]()
            except BaseException as ex: out[i] = ex
    ts = [threading.Thread(target=worker) for _ in range(max(1, n))]
    for t in ts: t.start()
    for t in ts: t.join()
    return out


def merge_manifests(base_path, parts, log=None, sections=("calls", "files", "resolved")):
    """parallel record builds each wrote their own manifest (BUILDER_MANIFEST_OUT, all starting from the same base):
    their calls / files / resolved entries are added to the base (a new entry replaces one with the same key)"""
    base = json.load(open(base_path)) if os.path.exists(base_path) else dict(format=1, calls={}, files={}, sources={})
    orig = json.loads(json.dumps(base))                  # every part starts as a copy of this: only what a part changed
    n = 0                                                # is taken from it (else a later part's untouched copy of an
    for p in parts:                                      # entry would undo what an earlier part re-recorded)
        if not os.path.exists(p): continue
        m = json.load(open(p))
        for sec in sections:
            if sec in m:
                d = base.setdefault(sec, {}); o = orig.get(sec, {})
                ch = {k: v for k, v in m[sec].items() if o.get(k) != v}
                n += len(ch); d.update(ch)
        for k in ("sources", "format", "note"):
            if k in m and k not in sections: base[k] = m[k]
        os.remove(p)
    json.dump(base, open(base_path, "w"), indent=1, sort_keys=True)
    if log: log.say("  manifest: %d entries new or changed (%d parallel builds)" % (n, len(parts)))
    return n


def mark_unrecorded(man_path, log=None):
    """a record that failed: forget the sources table, so stale() lists every source and the next run records again"""
    if not os.path.exists(man_path): return
    m = json.load(open(man_path)); m["sources"] = {}
    json.dump(m, open(man_path, "w"), indent=1, sort_keys=True)
    if log: log.say("  sources table cleared: the next run records this game again")
