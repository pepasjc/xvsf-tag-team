"""MvC record core (moved from work/mvcb/record_mvc.py; driven by builder/record/rec_mvc.py, which gives it the release
recipes of tools/build.py).  Bakes builder/data/mvc for the current finals:

One run = everything for a new final (finals change by flags / tools; the recipe is read from the agents' flags file):
  1. trace    a real build of each configuration in the repository (work/mvcb/trace.py: every file the tools open,
              every toolchain command, every module) -> work/mvcb/trace_<cfg>.jsonl; the image must equal the final
  2. classify every input the tools read -> builder/data/mvc/derived.json (stock file / half-res effects A0 / pair
              union / sprite tier recipe / byte diff / our data file), rootfiles.json (the tool files), tools/ (frozen)
  3. record   a build in a FRESH tool root (work/record/mvc_record/root_rec_<cfg>, the three in parallel) filled only from those recipes and the user's disc,
              with the real compiler: every toolchain command recorded (builder/data/mvc/tc); image == the final
  4. replay   the builder's own path (work/mvcb/root_rep, no compiler reachable) -> image == record == the final;
              known.json updated
The replay is builder/record/verify.py (the builder's command line, no compiler reachable).
"""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
import common as CM                                   # noqa: E402
GAME = os.path.join(REPO, "games", "mvc")
sys.path[:0] = [os.path.join(REPO, "builder"), os.path.join(REPO, "common", "dsp"), os.path.join(REPO, "tools")]
from mvcb import pipeline as P, tiers as TR, fxhalf as FX, pairs as PR, codecs as C       # noqa: E402
from xvb import cdrom                                                                       # noqa: E402
import builtins as _bi                                                                       # noqa: E402
_T0 = time.time(); _print = _bi.print
def print(*a, **k):                                   # (2026-11-26) every log line with [hh:mm:ss +elapsed]
    _print("[%s +%5.0fs]" % (time.strftime("%H:%M:%S"), time.time() - _T0), *a, **k)

DISC = CM.disc("mvc")
ARC = {}                                              # arcade set -> [zips]: rec_mvc.py fills it from local_paths ARCADE_DIR
TREE = "games/mvc/work/codec2/fxtree11"            # MVC_FXW / CUT_SHADOW of the finals (work/m8/mk8.sh)
TIERS = "--tiers=dsr_cut48,dsr_cut16,dsh_cut48,dsh_cut32,dsh_cut24,dsr,dsh_cut16,dsh_cut8,dsh,dsx,dsx_hot16,dsm,rle"
ENV = dict(L2="1", L1B="1", HIRES="", SPSFIX="1", SPSFLAGS="--spsfix", SPS_RELAX="1", FS05="1", STAGEANIM="1",
           INTRO="--introopt --nointro")
CONFIGS = {"2mb": dict(tool="mktag", script="mktag.py", name="mvc_tag", ref="mvc_1_0b", arcade=None),
           "8mb": dict(tool="mkap8", script="mkap8.py", name="mvc_8_tag", ref="mvc_8_1_0", arcade="mvsc")}
W = os.path.join(CM.WORK, "mvc_record")


def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""): h.update(b)
    return h.hexdigest()


def cfg_of(c, a):
    cf = dict(CONFIGS[c])
    flags = open(os.path.join(REPO, a.flags)).read().split(":", 1)[1].split() + (a.extra.split() if a.extra else [])
    per = a.extra2 if c == "2mb" else a.extra8                 # (2026-11-24) per-variant flags of the finals
    flags += per.split() if per else []
    cf["argv"] = [cf["name"], "--fx", "--nostagefrag", TIERS] + flags
    tree = "<R>/" + TREE
    cf["env"] = dict(ENV, MVC_FXW=tree + "/games/mvc/work/dsp", CUT_SHADOW=tree)
    for kv in ((a.env2 if c == "2mb" else a.env8) or "").split():   # e.g. --env8 "FR8_DBG=lazy" (mvc_8_fr10* finals)
        k_, v_ = kv.split("=", 1); cf["env"][k_] = v_
    if c == "2mb" and a.ref2: cf["ref"] = a.ref2
    if c == "8mb" and a.ref8: cf["ref"] = a.ref8
    cf["variant"] = c
    return cf


# ---------------------------------------------------------------- 1. trace
def trace(c, cf):
    out = os.path.join(W, "trace_%s.jsonl" % c)
    env = dict(os.environ, **{k: v.replace("<R>", REPO.replace("\\", "/")) for k, v in cf["env"].items()}, TRACE_OUT=out)
    tl = os.path.join(GAME, "tools", "tagload")
    script = "mktag.py" if cf["tool"] == "mktag" else os.path.join("..", "ap8", "mkap8.py")
    argv = [a.replace("<R>", REPO.replace("\\", "/")) for a in cf["argv"]]
    if cf["arcade"]: argv += ["--arcade"] + ARC[cf["arcade"]]
    argv += cf.get("post", [])                            # (2026-12-07) flags after --arcade (mk11tv8.sh: --frames8 $D8X)
    lock = os.path.join(GAME, "work", "mktag.lock")
    t0 = time.time()
    if cf["tool"] == "mktag":
        while True:
            try: os.mkdir(lock); break
            except FileExistsError: time.sleep(10)
    try:
        with open(os.path.join(W, "trace_%s.log" % c), "w") as lf:
            r = subprocess.run([sys.executable, os.path.join(HERE, "mvc_trace.py"), script] + argv, cwd=tl, env=env, stdout=lf, stderr=subprocess.STDOUT)
    finally:
        if cf["tool"] == "mktag": os.rmdir(lock)
    img = os.path.join(GAME, "build", cf["name"] + ".bin")
    lockerr = "mktag.lock" in open(os.path.join(W, "trace_%s.log" % c), errors="replace").read()[-600:]
    assert r.returncode == 0 or lockerr and os.path.exists(img), "trace build failed: see %s" % os.path.join(W, "trace_%s.log" % c)
    s = sha1(img)
    for ext in (".bin", ".cue", ".patches.json", ".chd"):
        if os.path.exists(os.path.join(GAME, "build", cf["name"] + ext)): os.remove(os.path.join(GAME, "build", cf["name"] + ext))
    ref = sha1(os.path.join(GAME, "build", cf["ref"] + ".bin"))
    print("trace %s: %s %s (%.0f s)" % (c, s, "= %s" % cf["ref"] if s == ref else "*** differs from %s %s" % (cf["ref"], ref), time.time() - t0), flush=True)
    assert s == ref
    return out


def read_trace(path):
    opens = []; popen = []; mods = []; start = None
    for l in open(path, encoding="utf-8"):
        e = json.loads(l)
        if e[0] == "start": start = e[1]
        elif e[0] == "open": opens.append(e)
        elif e[0] == "popen": popen.append(e)
        elif e[0] == "mod": mods.append(e[2])
    return start, opens, popen, mods


# ---------------------------------------------------------------- 2. classify
TOOL_DIRS = ("games/mvc/tools/", "tools/", "common/", "builder/")
CACHE_DIRS = ("games/mvc/build/snd/", "games/mvc/build/spustore/", "games/mvc/build/snd8/", "work/nbcache/")
MADE = ("games/mvc/work/lba_map.json",)              # written by the extract stage
SRC_EXT = (".c", ".S", ".s", ".h", ".ld", ".inc")


def relp(p):
    p = os.path.normcase(os.path.abspath(p)); r = os.path.normcase(REPO)
    return os.path.relpath(p, r).replace("\\", "/") if p.startswith(r + os.sep) else None


def real_case(rel):
    """the repository's own spelling of a (normcased) relative path"""
    parts = rel.split("/"); cur = REPO; out = []
    for q in parts:
        try: names = os.listdir(cur)
        except OSError: return rel
        m = next((n for n in names if n.lower() == q.lower()), q); out.append(m); cur = os.path.join(cur, m)
    return "/".join(out)


def disc_index():
    d = cdrom.Disc(DISC); by = {}; names = {}
    for full, lba, sz in d.walk():
        n = full.split("/")[-1].split(";")[0]
        if sz <= 8 << 20:
            b = d.read(lba, sz); names[n] = b; by.setdefault(hashlib.sha1(b).hexdigest(), n)
    return names, by


def inputs(traces):
    """-> (data files {rel: abs}, tool files set) from the traces"""
    data = {}; tools = set()
    for t in traces:
        start, opens, popen, mods = read_trace(t)
        written = set()
        for e in opens:
            r = relp(e[1])
            if r is None: continue
            m = re.match(r"(.*)/__pycache__/([^/.]+)\.cpython-\d+\.pyc$", r)
            if m:
                py = m.group(1) + "/" + m.group(2) + ".py"
                if os.path.isfile(os.path.join(REPO, *py.split("/"))) and not py.startswith("work/"): tools.add(real_case(py))
                continue
            if "__pycache__" in r: continue
            mode = e[2]
            if any(c in mode for c in "wax+"): written.add(r); continue
            if r in written: continue
            if not os.path.isfile(e[1]): continue
            if os.path.getmtime(e[1]) >= start - 1: continue          # made by the build (toolchain outputs)
            if r.endswith(".py"): tools.add(real_case(r)); continue
            if r == "local_paths.json" or r.startswith(CACHE_DIRS) or r == P.SRC_REL or r in MADE: continue
            rr = real_case(r)
            if rr.startswith(TOOL_DIRS): tools.add(rr)
            else: data[rr] = os.path.join(REPO, *rr.split("/"))
        for m in mods:
            r = relp(m)
            if r and r.endswith(".py") and not r.startswith("work/"): tools.add(real_case(r))
        for e in popen:
            args = e[1] if isinstance(e[1], list) else e[1].split()
            cwd = e[2] if len(e) > 2 else os.path.join(GAME, "tools", "tagload")
            for a in args:
                for q in ([a[2:]] if a.startswith(("-I", "-T")) else [a]):
                    p = q if os.path.isabs(q) else os.path.join(cwd, q)
                    r = relp(p)
                    if r and os.path.isfile(p) and r.startswith(TOOL_DIRS) and r.endswith(SRC_EXT): tools.add(real_case(r))
                    if r and os.path.isdir(p) and r.startswith(TOOL_DIRS): tools.add(real_case(r) + "/")
    # sources: every C / asm / header / linker file in the directories of the compiled sources (their #includes)
    dirs = {os.path.dirname(t) for t in tools if t.endswith(SRC_EXT)} | {t[:-1] for t in tools if t.endswith("/")}
    tools = {t for t in tools if not t.endswith("/")}
    for d in sorted(dirs):
        for f in os.listdir(os.path.join(REPO, *d.split("/"))):
            if f.endswith(SRC_EXT) and ".pre_" not in f and ".bak" not in f: tools.add(d + "/" + f)
    # every Python file of the MvC tool tree (tools load modules by path, which no trace sees) and of the dirs used
    pyd = set() if os.environ.get("MVCB_EXACT_PY", "1") == "1" else {"games/mvc/tools"} | {os.path.dirname(t) for t in tools if t.endswith(".py")}
    for d in sorted(pyd):
        top = os.path.join(REPO, *d.split("/"))
        rec = d == "games/mvc/tools"
        for dp, sub, fs in os.walk(top):
            sub[:] = sorted(x for x in sub if x not in ("__pycache__", "cold", "test", "tests", "mister", "obj", "obj4")) if rec else []
            for f in fs:
                if f.endswith(".py"): tools.add(os.path.relpath(os.path.join(dp, f), REPO).replace("\\", "/"))
    return data, tools


def classify(data, log=print):
    """-> derived.json entries (ordered), our data files {sha: bytes}"""
    names, by = disc_index()
    src = {}                                          # rel -> bytes (the repository copy = what the builder must make)
    for r, p in data.items(): src[r] = open(p, "rb").read()
    for r in list(src):                               # helper sources: the assists' tier files (their .pix / .tab / variants are slices)
        if re.search(r"/assist/data/DA[0-9A-F]{2}/", r):
            d = r[:r.rfind("/")]
            for f in os.listdir(os.path.join(REPO, *d.split("/"))):
                if f.endswith(".DSP") and d + "/" + f not in src: src[d + "/" + f] = open(os.path.join(REPO, *d.split("/"), f), "rb").read()
    ents = []; files = {}; done = set()

    def add(e, b):
        e["sha1"] = hashlib.sha1(b).hexdigest(); ents.append(e); done.add(e["path"])
    # 1. stock files
    for r in sorted(src):
        n = by.get(hashlib.sha1(src[r]).hexdigest())
        if n: add(dict(path=r, kind="disc", name=n), src[r])
    # 2. half-res effects A0s
    for r in sorted(src):
        if r in done or not r.endswith(".A0"): continue
        n = r.split("/")[-1].upper()
        if n not in names: continue
        try:
            fl = FX.flagged_of(src[r])
            if fl and FX.build(names[n], fl) == src[r]: add(dict(path=r, kind="fx", src="disc:" + n, flagged=fl), src[r])
        except Exception: pass
    fxp = {e["path"].split("/")[-1].upper(): e["path"] for e in ents if e["kind"] == "fx"}
    # 3. store-once pairs
    for r in sorted(src):
        m = re.search(r"pair_([0-9A-F]{2})_([0-9A-F]{2})\.json$", r, re.I)
        if not m: continue
        b, u = int(m.group(1), 16), int(m.group(2), 16)
        top = r[:r.rfind("/")]
        ap = top + "/games/mvc/work/dsp/files/PL%02X_10.A0" % b
        ba, ua = fxp.get("PL%02X_10.A0" % b), fxp.get("PL%02X_10.A0" % u)
        A, j = PR.build(src[ba], src[ua], b, u)
        assert j.encode() == src[r], r
        add(dict(path=r, kind="pair", part="json", b=b, u=u, b_a0=ba, u_a0=ua), src[r])
        if ap in src and ap not in done:
            assert A == src[ap], ap
            add(dict(path=ap, kind="pair", b=b, u=u, b_a0=ba, u_a0=ua), A)
    # 3b. the assists' stock sprite files (section 1 of DAxx_11.A0): byte diffs, the bases of their tiers
    for r in sorted(src):
        m = re.search(r"/DA([0-9A-F]{2})/rle\.DSP$", r)
        if not m or r in done: continue
        srcs = {"D0": "disc:DA%s_11.A0" % m.group(1)}
        segs = TR.Index({k: view(v, src, names) for k, v in srcs.items()}).diff(src[r])
        add(dict(path=r, kind="diff", sources=srcs, segs=segs), src[r])
    # 4. sprite tiers (kind-8 DSPs with a codec / RLE)
    for r in sorted(src):
        if r in done or not r.upper().endswith(".DSP"): continue
        if struct.unpack_from("<I", src[r], 0)[0] != 8: continue
        n = r.split("/")[-1].upper(); a0 = n.replace(".DSP", ".A0")
        cands = []
        m = re.match(r"(.*)/games/mvc/work/dsp/[^/]+/[^/]+$", r)
        if m:
            p = m.group(1) + "/games/mvc/work/dsp/files/" + r.split("/")[-1].replace(".DSP", ".A0")
            pp = next((e["path"] for e in ents if e["path"].lower() == p.lower()), None)
            if pp: cands.append(pp + "#dsp")
        if a0 in names: cands.append("disc:" + a0 + "#dsp")
        d = r[:r.rfind("/")]
        if r.split("/")[-1] != "rle.DSP" and d + "/rle.DSP" in done: cands.append(d + "/rle.DSP")
        ok = None
        for c in cands:
            pool = {"B": view(c, src, names)}
            try:
                rec = TR.describe(src[r], pool, "B"); ok = (c, rec); break
            except Exception as ex:
                last = ex
        if ok is None:
            log("tier %s: no recipe (%s)" % (r, last if cands else "no base")); continue
        add(dict(path=r, kind="tier", sources={"B": ok[0]}, recipe=ok[1]), src[r])
    # 5. byte diffs against the stock / derived files of the same directory + the disc file family; else our data
    for r in sorted(src):
        if r in done: continue
        d = r[:r.rfind("/")]
        srcs = {}
        for e in ents:
            if e["path"].startswith(d + "/") and e["path"].count("/") == r.count("/"): srcs["F%d" % len(srcs)] = e["path"]
        m = re.search(r"/DA([0-9A-F]{2})/", r)
        if m:
            for n in ("DA%s_11.A0" % m.group(1), "DA%s_21.A0" % m.group(1)):
                if n in names: srcs["D%d" % len(srcs)] = "disc:" + n
        pool = {k: view(v, src, names) for k, v in srcs.items()}
        segs = TR.Index(pool).diff(src[r]) if pool else [src[r].hex()]
        lit = TR.literal_bytes(segs)
        if pool and lit < len(src[r]) * 0.5:
            add(dict(path=r, kind="diff", sources=srcs, segs=segs), src[r])
        else:
            s = hashlib.sha1(src[r]).hexdigest(); files[s] = src[r]
            add(dict(path=r, kind="data", blob=s), src[r])
    return ents, files


def view(spec, src, names):
    if spec.startswith("disc:"):
        n = spec[5:].replace("#dsp", ""); b = names[n]
    else: b = src[spec.replace("#dsp", "")]
    return b[struct.unpack_from("<I", b, 12)[0]:] if spec.endswith("#dsp") else b


# ---------------------------------------------------------------- 2b. literals with game words -> disc references
def prefind(corpus, datas):
    """(builder/record) Corpus.find walks every corpus file once per call: once per literal / file that is hours.  Every
    window of every one of datas is looked up in one pass instead; the corpus returned answers find() from that table
    (the same lists: find() is per value, in the corpus order, capped the same way) -> (corpus, number of windows)"""
    import numpy as np
    from xvb import gameref
    allw = np.unique(np.concatenate([gameref._windows(b) for b in datas] or [np.zeros(0, np.uint64)]))
    table = gameref.Corpus.find(corpus, allw)

    class _Pre(gameref.Corpus):
        def find(self, values):
            return {v: table[v] for v in np.unique(np.asarray(values, np.uint64)).tolist() if v in table}
    pre = _Pre.__new__(_Pre); pre.__dict__.update(corpus.__dict__)
    return pre, len(allw)


def add_refs(ents):
    """every hex literal of the recipes in which the Option A rule finds game words (codec models whose repetitive
    context maps coincide with pixel data, diff literals) -> {"__bref__": gameref segments}; the builder fills them in
    from the user's disc (pipeline._unref)"""
    from xvb import gameref
    names, by = disc_index()
    corpus = gameref.Corpus(names, first=(P.EXE,), cache_all=True)
    n = [0, 0]
    cp = os.path.join(W, "refcache_%s.json" % hashlib.sha1(json.dumps(sorted((k, len(v)) for k, v in names.items())).encode()).hexdigest()[:12])
    cache = json.load(open(cp)) if os.path.exists(cp) else {}          # (2026-11-26) literal sha1 -> segments | None (same disc)
    hit = [0]
    todo = []                                           # literals not in the cache: looked up in one pass (prefind)
    def lits(x):
        if isinstance(x, str) and len(x) >= 16 and len(x) % 2 == 0 and all(c in "0123456789abcdef" for c in x):
            if hashlib.sha1(x.encode()).hexdigest() not in cache: todo.append(x)
        elif isinstance(x, list):
            for v in x: lits(v)
        elif isinstance(x, dict):
            for v in x.values(): lits(v)
    for e in ents: lits(e)
    if todo:
        t0 = time.time()
        corpus, nw = prefind(corpus, [bytes.fromhex(x) for x in todo])
        print("disc references: %d literals, %d windows looked up in one pass (%.0f s)" % (len(todo), nw, time.time() - t0), flush=True)
    def walk(x):
        if isinstance(x, str) and len(x) >= 16 and len(x) % 2 == 0 and all(c in "0123456789abcdef" for c in x):
            k = hashlib.sha1(x.encode()).hexdigest()
            if k in cache: hit[0] += 1; r = cache[k]
            else:
                b = bytes.fromhex(x)
                r = gameref.encode(b, corpus) if gameref.literal_runs(b, corpus) else None
                cache[k] = r
            if r is not None:
                n[0] += 1; n[1] += len(x) // 2; return {"__bref__": r}
            return x
        if isinstance(x, list): return [walk(v) for v in x]
        if isinstance(x, dict): return {k: walk(v) for k, v in x.items()}
        return x
    out = [walk(e) for e in ents]
    json.dump(cache, open(cp, "w"))
    print("literals with game words stored as disc references: %d (%d bytes); %d of the literals from the cache" % (n[0], n[1], hit[0]), flush=True)
    return out


# ---------------------------------------------------------------- 3 / 4. record + replay builds
def build(c, cf, record, root, jobs=int(os.environ.get("MVCB_JOBS", "2"))):
    t0 = time.time()
    os.makedirs(root, exist_ok=True)
    P.make_root(root, record)
    P.extract(DISC, root)
    if not record: P.fill_root(root)
    P.stage_derive(root, P._j("derived.json"), log=print)
    ts = time.time(); P.stage_sound(root, cf, jobs=jobs, log=lambda l: None); print("sound %.0f s" % (time.time() - ts), flush=True)
    t1 = time.time()
    H = P.Harness(root, DISC, record=record, log=lambda l: None)
    arcade = ARC[cf["arcade"]] if cf["arcade"] else []
    logf = open(os.path.join(W, "%s_%s.log" % ("record" if record else "replay", c)), "w", encoding="utf-8")
    import contextlib
    with contextlib.redirect_stdout(logf):
        ov = P.stage_disc(H, cf, root, arcade)
    if record:
        H.tb.keep_read_outputs(); H.tb.save()
    s = ov.sha1()
    print("%s %s: %s  derive %.0f s, disc %.0f s, %d toolchain commands" % ("record" if record else "replay", c, s, t1 - t0, time.time() - t1, H.tb.n_cmd), flush=True)
    return s, ov, H


def indexed_find(corpus):
    """(builder/record) Corpus.find over a sorted index of every aligned word of the corpus: one sort, then a binary
    search per query (Corpus.find walks every file per call).  The same answer: per value the hits in the corpus order,
    ascending offsets, capped at gameref.MAX_CAND."""
    import numpy as np
    from xvb import gameref
    V, F, O = [], [], []
    for i, name in enumerate(corpus.order):
        w = corpus.aligned(name)
        V.append(w); F.append(np.full(len(w), i, np.int32)); O.append(np.arange(len(w), dtype=np.int64) * 4)
    V = np.concatenate(V) if V else np.zeros(0, np.uint64); F = np.concatenate(F) if F else np.zeros(0, np.int32)
    O = np.concatenate(O) if O else np.zeros(0, np.int64)
    k = np.lexsort((O, F, V)); V, F, O = V[k], F[k], O[k]; del k

    def find(values):
        q = np.unique(np.asarray(values, np.uint64))
        lo, hi = np.searchsorted(V, q, "left"), np.searchsorted(V, q, "right")
        out = {}
        for v, a, b in zip(q.tolist(), lo.tolist(), hi.tolist()):
            if b > a: out[v] = [(corpus.order[int(F[j])], int(O[j])) for j in range(a, min(b, a + gameref.MAX_CAND))]
        return out
    return find


def fast_corpus_find():
    """context: gameref.Corpus.find answered from indexed_find (one index per corpus)"""
    import contextlib
    from xvb import gameref

    @contextlib.contextmanager
    def cm():
        orig = gameref.Corpus.find

        def find(self, values):
            if "_idx_find" not in self.__dict__: self._idx_find = indexed_find(self)
            return self._idx_find(values)
        gameref.Corpus.find = find
        try: yield
        finally: gameref.Corpus.find = orig
    return cm()
