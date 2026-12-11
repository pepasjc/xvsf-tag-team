"""MvC record step: trace / classify / record of the three release configurations -> builder/data/mvc.

Recipes: tools/build.py (MVC_TIERS, MVC_FLAGS file, MVC_TITLE, MVC_EX, MVC_LOAD, MVC_ENV; 8 MB: MVC_D8X, MVC_ENV8 =
games/mvc/mk11tv8.sh).  The 8 MB release image is the dual image: the 2 MB image + the D8 build (builder/mvcb/dual.py).

  trace     a real build of each configuration in this checkout (mvc_trace.py: every file opened, every toolchain
            command, every module); the image must equal the reference build (games/mvc/build/<ref>.bin).
            one after the other (they share the game's build caches: games/mvc/build/snd, spustore; in parallel the
            2 MB image came out different)
  classify  every input -> builder/data/mvc/derived.json (stock file / effects / pairs / sprite tier recipes / byte
            diffs / our data files), rootfiles.json, configs.json; the tool caches (arcade frames, 8 MB voices) are
            dropped BEFORE the game-word pass (they are rebuilt at patch time; scanning them cost ~1 h); literals with
            game words -> disc references (cache: work/record/mvc_record/refcache_<disc>.json, made here, reused
            while the disc is the same); unreferenced blobs removed; blobs with game words -> .bref
  record    builds in a fresh tool root with the compiler (every toolchain command recorded, builder/data/mvc/tc),
            image == reference; dual(2 MB, D8) == the 8 MB release image; tool files frozen (data/mvc/tools) and
            their SHA-1s stored (data/mvc/sources.json) for stale()
Skipped when stale() is empty: no tool file, no traced input file and no recipe changed since the last record.
Needs this checkout's games/mvc/work (the finals' work data; the main checkout has it) and the effects tree
games/mvc/work/codec2/fxtree11 (linked from local_paths MVC_FXTREE when missing).
"""
import hashlib, json, os, re, sys, time
from common import REPO, WORK, arcade_zips, cfg, recipes, parallel, merge_manifests
import mvc_core as R
from mvcb import pipeline as P

TREE_REL = "games/mvc/work/codec2/fxtree11"


def ensure_fxtree():
    p = os.path.join(REPO, *TREE_REL.split("/"))
    if os.path.isdir(p): return p
    src = cfg("MVC_FXTREE", "")
    if not (src and os.path.isdir(src)): raise SystemExit("mvc record: %s missing and local_paths MVC_FXTREE not set" % TREE_REL)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    import _winapi
    _winapi.CreateJunction(src, p)
    return p


def configs():
    from common import tools_build
    TB = tools_build()                                  # tools/build.py: the release recipe
    flags = open(cfg("MVC_FLAGS")).read().split(":", 1)[1].split()
    flags = [f for f in flags if f != "--title"]
    tree = "<R>/" + TREE_REL
    env = dict(TB.MVC_ENV, MVC_FXW=tree + "/games/mvc/work/dsp", CUT_SHADOW=tree)
    argv = ["--fx", "--nostagefrag", TB.MVC_TIERS] + flags + ["--title=" + TB.MVC_TITLE] + TB.MVC_EX + ["--teamvs", "--random"] + TB.MVC_LOAD
    ref = {r["image"]: r for r in recipes()["images"] if r["game"] == "mvc"}
    return {
        "2mb": dict(tool="mktag", script="mktag.py", name="mvc_tag", ref=ref["2mb"]["ref"], arcade=None, variant="2mb",
                    argv=["mvc_tag"] + argv, env=dict(env)),
        "8mb": dict(tool="mkap8", script="mkap8.py", name="mvc_8_tag", ref=ref["8mb"]["d8_ref"], arcade=ref["8mb"]["arcade"], variant="8mb",
                    argv=["mvc_8_tag"] + argv, post=["--frames8"] + list(TB.MVC_D8X),
                    env=dict(env, MKTAG_LOCK="<R>/games/mvc/work/mktag8.lock", **TB.MVC_ENV8), dual=ref["8mb"]["ref"]),
    }


# venv files: pepa -> pylib/pepa (the tool root carries them), every other venv / site-packages file dropped
VENV = ".venv/lib/site-packages/"
_o_inputs = R.inputs


def inputs(traces):
    extra = set()
    for t in traces:
        start, opens, popen, mods = R.read_trace(t)
        for e in popen:
            args = e[1] if isinstance(e[1], list) else e[1].split()
            cwd = e[2] if len(e) > 2 else os.path.join(R.GAME, "tools", "tagload")
            for a in args:
                for q in ([a[2:]] if a.startswith(("-I", "-T")) else [a]):
                    p = q if os.path.isabs(q) else os.path.join(cwd, q)
                    r = R.relp(p)
                    if r and r.lower().startswith(VENV + "pepa/") and os.path.isfile(p): extra.add(os.path.dirname(R.real_case(r)))
        for m in mods:
            r = R.relp(m)
            if r and r.lower().startswith(VENV + "pepa/") and r.endswith(".py"): extra.add(R.real_case(r))
    data, tools = _o_inputs(traces)
    data = {k: v for k, v in data.items() if not k.lower().startswith(".venv/")}
    out = set()
    for t in tools:
        if t.lower().startswith("builder/record/"): continue     # the recorder itself (mvc_trace.py runs the traced build)
        if t.lower().startswith(".venv/"):
            if t.lower().startswith(VENV + "pepa/"): out.add("pylib/" + t[len(VENV):])
            continue
        out.add(t)
    for x in extra:
        if x.endswith(".py"): out.add("pylib/" + x[len(VENV):]); continue
        d = os.path.join(REPO, *x.split("/"))
        for f in os.listdir(d):
            if f.endswith(R.SRC_EXT): out.add("pylib/" + x[len(VENV):] + "/" + f)
    return data, out


R.inputs = inputs


class _Memo:
    """classify()'s expensive pure functions, keyed by the SHA-1s of their inputs (work/record/mvc_record/classify_cache.json):
    TR.describe (a sprite tier's recipe from its base) and TR.Index(pool).diff (byte diff against a pool).  Kept between
    runs and releases; an input that changed gets a new key."""
    def __init__(self):
        self.path = os.path.join(R.W, "classify_cache.json")
        try: self.d = json.load(open(self.path))
        except Exception: self.d = {}
        self.hits = self.miss = 0

    def key(self, *parts): return hashlib.sha1(b"|".join(hashlib.sha1(p).digest() if isinstance(p, (bytes, bytearray, memoryview)) else str(p).encode() for p in parts)).hexdigest()

    def install(self):
        TR = R.TR; memo = self
        o_desc, o_index = TR.describe, TR.Index

        def describe(src, pool, base):
            k = memo.key("describe", bytes(src), base, *[x for n in sorted(pool) for x in (n, bytes(pool[n]))])
            if k in memo.d:
                memo.hits += 1; v = memo.d[k]
                if isinstance(v, dict) and "__error__" in v: raise ValueError(v["__error__"])
                return v
            memo.miss += 1
            try: v = o_desc(src, pool, base)
            except Exception as ex: memo.d[k] = {"__error__": str(ex)}; raise
            memo.d[k] = json.loads(json.dumps(v)); return v

        class Index(o_index):
            def __init__(self, pool):
                super().__init__(pool); self._k = [x for n in sorted(pool) for x in (n, bytes(pool[n]))]

            def diff(self, src):
                k = memo.key("diff", bytes(src), *self._k)
                if k in memo.d: memo.hits += 1; return memo.d[k]
                memo.miss += 1; v = super().diff(src); memo.d[k] = json.loads(json.dumps(v)); return v
        TR.describe, TR.Index = describe, Index

    def save(self):
        json.dump(self.d, open(self.path, "w"), separators=(",", ":"))


CACHE = ("work/ap8fr/cache_", "build/snd8v2/")           # tool caches the builder rebuilds at patch time (from the arcade set)
# (the 1.1 8 MB select music games/mvc/work/ap8mus, tools/ap8/xamus.py: made from the stock disc only, minutes of work;
#  shipped as patch data, 5 MB - its cache name carries the disc's stat: builder/data/mvc/src_stat.json)


def _h(p): return hashlib.sha1(open(p, "rb").read().replace(b"\r\n", b"\n")).hexdigest()


def source_state():
    """what the baked data depends on: the tool files (rootfiles.json), the recipes -> dict"""
    tools = {}
    for rel in P._j("rootfiles.json", []):
        p = os.path.join(REPO, *rel.split("/"))
        if rel.startswith("pylib/"): p = os.path.join(P.pylib_src(), *rel[len("pylib/"):].split("/"))
        if os.path.isfile(p): tools[rel] = _h(p)
    for f in sorted(os.listdir(os.path.join(REPO, "builder", "mvcb"))):          # the builder's own record / replay logic
        if f.endswith(".py"): tools["builder/mvcb/" + f] = _h(os.path.join(REPO, "builder", "mvcb", f))
    return dict(tools=tools, recipe=hashlib.sha1(json.dumps(configs(), sort_keys=True).encode()).hexdigest())


def stale():
    """-> list of reasons (empty: builder/data/mvc is current)"""
    rec = P._j("sources.json", None)
    if not rec: return ["no data/mvc/sources.json (never recorded by builder/record)"]
    now = source_state(); out = []
    if now["recipe"] != rec.get("recipe"): out.append("recipe (tools/build.py / MVC_FLAGS) changed")
    out += sorted(k for k in now["tools"] if rec["tools"].get(k) != now["tools"][k])
    for e in P._j("derived.json", []):                   # the traced input files (work data of the finals)
        p = os.path.join(REPO, *e["path"].split("/"))
        if isinstance(e, dict) and e.get("sha1") and os.path.isfile(p) and hashlib.sha1(open(p, "rb").read()).hexdigest() != e["sha1"]:
            out.append(e["path"])
    return out


def fix_data(log):
    """no game data in builder/data/mvc (was work/mvcb/fix_mvc_data.py, after the cache drop of classify())"""
    from xvb import cdrom, gameref
    ents = P._j("derived.json")
    used = {e["blob"] for e in ents if isinstance(e, dict) and e.get("blob")}
    gone = 0
    for f in os.listdir(P.FILES):
        if f.split(".")[0] not in used: os.remove(os.path.join(P.FILES, f)); gone += 1
    d = cdrom.Disc(R.DISC); names = {}
    for full, lba, sz in d.walk():
        if sz <= 8 << 20: names[full.split("/")[-1].split(";")[0]] = d.read(lba, sz)
    corpus = gameref.Corpus(names, cache_all=True); nb = 0
    blobs = {s: open(os.path.join(P.FILES, s), "rb").read() for s in sorted(used) if os.path.exists(os.path.join(P.FILES, s))}
    corpus, _nw = R.prefind(corpus, list(blobs.values()))          # one pass over the disc for every file
    for s, b in blobs.items():
        p = os.path.join(P.FILES, s)
        if gameref.literal_runs(b, corpus):
            segs = gameref.encode(b, corpus)
            assert gameref.resolve(segs, lambda n, o, k: names[n][o:o + k]) == b
            json.dump(segs, open(p + ".bref", "w"), separators=(",", ":")); os.remove(p); nb += 1
    rf = P._j("rootfiles.json")
    rf2 = sorted(set(x for x in rf if not any(t in x.split("/")[-1] for t in (".pre_", ".bak", ".v1", ".orig"))) | {"games/mvc/tools/codec2/dsr.py"})
    json.dump(rf2, open(os.path.join(P.DATA, "rootfiles.json"), "w"), indent=0)
    log.say("  mvc data: %d unreferenced blobs removed, %d stored as disc references, rootfiles %d" % (gone, nb, len(rf2)))


def classify_key(data):
    """everything classify() reads: the data files (content), the assists' tier files next to them, the disc, and the
    code that classifies (mvc_core.py, builder/mvcb)"""
    h = hashlib.sha1()
    dirs = set()
    for r, p in sorted(data.items()):
        h.update(r.encode() + hashlib.sha1(open(p, "rb").read()).digest())
        if re.search(r"/assist/data/DA[0-9A-F]{2}/", r): dirs.add(r[:r.rfind("/")])
    for d in sorted(dirs):
        q = os.path.join(REPO, *d.split("/"))
        for f in sorted(os.listdir(q)):
            if f.endswith(".DSP"): h.update((d + "/" + f).encode() + hashlib.sha1(open(os.path.join(q, f), "rb").read()).digest())
    h.update(repr((os.path.getsize(R.DISC), os.path.getmtime(R.DISC))).encode())
    code = [R.__file__] + sorted(os.path.join(REPO, "builder", "mvcb", f) for f in os.listdir(os.path.join(REPO, "builder", "mvcb")) if f.endswith(".py"))
    for f in code: h.update(_h(f).encode())
    return h.hexdigest()


def trace_key(c, cf, trace):
    """what a trace depends on: every git-tracked file the traced build read (content), the other files it read and did
    not write (size + time; content-keyed caches and Python packages left out), the disc, the arcade set, the recipe and
    the flags file.  The same key: the build would read the same and make the same (it is deterministic),
    so the trace is kept (also with --force: the key covers every input; MVC_RETRACE=1 traces anyway)"""
    import subprocess
    if not os.path.exists(trace): return None
    tracked = {l.lower() for l in subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True).stdout.splitlines()}
    _start, opens, _popen, mods = R.read_trace(trace)
    wrote = {os.path.normcase(e[1]) for e in opens if any(m in (e[2] if len(e) > 2 else "r") for m in "wa+")}
    paths = {e[1] for e in opens if not any(m in (e[2] if len(e) > 2 else "r") for m in "wa+")} | set(mods)
    h = hashlib.sha1(json.dumps([c, cf, [(os.path.getsize(z), os.path.getmtime(z)) for z in R.ARC.get(cf.get("arcade"), [])],
                                 (os.path.getsize(R.DISC), os.path.getmtime(R.DISC)), open(cfg("MVC_FLAGS")).read()], sort_keys=True).encode())
    for p in sorted(paths):
        r = R.relp(p) if isinstance(p, str) else None
        if r is None or os.path.normcase(p) in wrote: continue          # outside the repository (Python, disc); made by the build
        q = os.path.join(REPO, *r.split("/"))
        if r.lower() in tracked:
            h.update(r.lower().encode() + (hashlib.sha1(open(q, "rb").read()).digest() if os.path.isfile(q) else b"-"))
        elif not r.lower().startswith((".venv/",) + tuple(d.lower() for d in R.CACHE_DIRS)) and "__pycache__" not in r:
            h.update(r.lower().encode() + (repr((os.path.getsize(q), os.path.getmtime(q))).encode() if os.path.isfile(q) else b"-"))
                                                                          # (work inputs, e.g. the codec fxtree: size + time)
    return h.hexdigest()


def one(c, root, jobs, res_out, tc_out):
    """one record-mode build (a process of its own: the tools set environment variables and module state)"""
    os.environ["MVCB_TC_OUT"] = tc_out
    C_ = configs()
    if C_[c]["arcade"]: R.ARC[C_[c]["arcade"]] = arcade_zips(C_[c]["arcade"])
    s, ov, H = R.build(c, C_[c], True, root, jobs=jobs)
    json.dump(dict(sha1=s, n_cmd=H.tb.n_cmd), open(res_out, "w"))


def _record_proc(c, jobs, log):
    import subprocess
    C_ = configs()
    root = os.path.join(R.W, "root_rec_" + c)
    import shutil
    shutil.rmtree(root, ignore_errors=True)               # a FRESH root: only the recipes and the disc (proves they are complete)
    ro, to = os.path.join(R.W, "record_%s.json" % c), os.path.join(R.W, "tc_%s.json" % c)
    for f in (ro, to):
        if os.path.exists(f): os.remove(f)
    with log.step("mvc record " + c, game="mvc", kind="record"):
        code = "import sys; sys.path[:0]=%r; import rec_mvc; rec_mvc.one(%r, %r, %d, %r, %r)" % (
            [os.path.dirname(os.path.abspath(__file__)), os.path.join(REPO, "builder"), os.path.join(REPO, "tools")], c, root, jobs, ro, to)
        r = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True)
    ref = R.sha1(os.path.join(R.GAME, "build", C_[c]["ref"] + ".bin"))
    s = json.load(open(ro))["sha1"] if os.path.exists(ro) else None
    log.say("  record %s %s %s" % (c, s, "= %s" % C_[c]["ref"] if s == ref else "*** differs from %s %s\n%s" % (C_[c]["ref"], ref, (r.stdout + r.stderr)[-2500:])))
    return dict(id="mvc/" + c, sha1=s, expected=ref, status="PASS" if s == ref else "FAIL", tc_out=to)


def record(log, force=False, jobs=6):           # (sound encoder processes; the machine is otherwise idle by then)
    st = stale()
    if not (st or force):
        log.say("mvc: builder/data/mvc current: record skipped"); return []
    log.say("mvc: %s" % ("forced" if not st else "%d changes, e.g. %s" % (len(st), ", ".join(st[:5]))))
    ensure_fxtree()
    C_ = configs()
    for c in C_.values():
        if c["arcade"]:
            zs = arcade_zips(c["arcade"])
            if not zs: raise SystemExit("mvc record: the 8 MB image needs the arcade set %s (local_paths ARCADE_DIR)" % c["arcade"])
            R.ARC[c["arcade"]] = zs
    os.makedirs(R.W, exist_ok=True)
    R.print = lambda *a, **k: log.say(*a)
    cfgs = ["2mb", "8mb"]                                # (no PS2 image: the 2 MB image takes the POPS path by itself)
    traces = {}
    for c in cfgs:                                       # one after the other: the builds share games/mvc/build caches
        tf = os.path.join(R.W, "trace_%s.jsonl" % c); kf = tf + ".key"
        if os.environ.get("MVC_RETRACE") != "1" and os.path.exists(kf) and open(kf).read() == trace_key(c, C_[c], tf):
            log.say("  mvc trace %s: nothing it read changed: kept" % c); traces[c] = tf; continue
        with log.step("mvc trace " + c, game="mvc", kind="record"):   # (snd, spustore: two at once gave a different image)
            traces[c] = R.trace(c, C_[c])
    for c in cfgs:                                       # (after all three: a later trace rewrites files an earlier one read)
        tf = traces[c]; open(tf + ".key", "w").write(trace_key(c, C_[c], tf))
    with log.step("mvc classify", game="mvc", kind="record"):
        data, tools = inputs([traces[c] for c in cfgs])
        log.say("  inputs: %d data files, %d tool files" % (len(data), len(tools)))
        data = {k: v for k, v in data.items() if not any(c in k for c in CACHE)}       # caches out before anything else
        ck = classify_key(data); cdir = os.path.join(R.W, "classify"); cj_ = os.path.join(cdir, ck + ".json")
        if os.path.exists(cj_):                          # the same inputs and code: the same result
            c_ = json.load(open(cj_)); ents = c_["ents"]
            files = {h: open(os.path.join(cdir, "files", h), "rb").read() for h in c_["files"]}
            log.say("  classify: inputs unchanged (%s): result from the cache" % ck[:12])
        else:
            memo = _Memo(); memo.install()
            ents, files = R.classify(data, log=log.say)
            memo.save(); log.say("  classify cache: %d hits, %d computed" % (memo.hits, memo.miss))
            os.makedirs(os.path.join(cdir, "files"), exist_ok=True)
            for h, b_ in files.items(): open(os.path.join(cdir, "files", h), "wb").write(b_)
            json.dump(dict(ents=ents, files=sorted(files)), open(cj_ + ".tmp", "w")); os.replace(cj_ + ".tmp", cj_)
        os.makedirs(P.FILES, exist_ok=True)
        for s, b in files.items(): open(os.path.join(P.FILES, s), "wb").write(b)
        kinds = {}
        for e in ents: kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        log.say("  derived: %s, our data files %d, %d B" % (kinds, len(files), sum(len(b) for b in files.values())))
    with log.step("mvc game words -> disc references", game="mvc", kind="record"):
        ents = R.add_refs(ents)
        json.dump(ents, open(os.path.join(P.DATA, "derived.json"), "w"), separators=(",", ":"))
        json.dump(sorted(set(tools) | set(P.FRAMES_TOOLS)), open(os.path.join(P.DATA, "rootfiles.json"), "w"), indent=0)
        cj = {c: {k: v for k, v in C_[c].items() if k != "dual"} for c in cfgs}
        cj["8mb"]["dual"] = C_["8mb"]["dual"]
        json.dump(cj, open(os.path.join(P.DATA, "configs.json"), "w"), indent=1)
        fix_data(log)
        st_ = os.stat(R.DISC)                            # xamus.py's cache key (size, int(mtime)) as the traces saw it
        json.dump(dict(size=st_.st_size, mtime=int(st_.st_mtime)), open(os.path.join(P.DATA, "src_stat.json"), "w"))
    out = parallel([lambda c=c: _record_proc(c, jobs, log) for c in cfgs], len(cfgs))   # own root, process and manifest copy each
    out = [x if not isinstance(x, BaseException) else dict(id="mvc/record", status="FAIL", why=str(x)) for x in out]
    if any(x["status"] != "PASS" for x in out):
        for x in out:
            if x.get("tc_out") and os.path.exists(x["tc_out"]): os.remove(x["tc_out"])
        sj = os.path.join(P.DATA, "sources.json")
        if os.path.exists(sj): os.remove(sj)                  # (stale: the next run records again)
        log.say("  *** a record build failed: toolchain manifest not merged, sources.json removed"); return out
    merge_manifests(os.path.join(P.TC, "manifest.json"), [x["tc_out"] for x in out], log, sections=("cmds",))
    with log.step("mvc freeze tool files", game="mvc", kind="record"):
        with R.fast_corpus_find(): refs = P.snapshot(R.DISC)       # (one index of the disc for every tool file's text)
        json.dump(source_state(), open(os.path.join(P.DATA, "sources.json"), "w"), indent=0, sort_keys=True)
        log.say("  tool files frozen; %d with game words stored as disc references" % len(refs))
    return out
