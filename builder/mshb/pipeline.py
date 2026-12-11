"""The MSHvSF build, from an untouched disc image to the patched image.

    stage      reads                                     writes (all under the work directory / the tool root)
    ---------  ----------------------------------------  ---------------------------------------------------------
    verify     the image (SHA-1, size)                   -
    extract    the image (ISO9660)                       G/work/loader/files/*, G/work/dsp/files/SP_PLxx.DSP,
                                                         G/work/lba_map.json, G/disc/SLUS_007.93
    sprites    G/work/dsp/files/SP_PLxx.DSP              G/work/dsp/<tier>/SP_PLxx.DSP (9 tiers: mshb/sprites.py)
    sound      G/work/loader/files/PLxx_10.A0            G/build/snd/*.pkl (every level of every character's bank:
                                                         tools/snd/sndbank.py, the cache mktag.py reads)
    arcade     the arcade ROM zip(s), the image          G/work/ap/content/ (tools/ap/build8.py; 8 MB variant only)
    disc       all of the above, data/mshvsf/blobs       the patched image as an Overlay (tools/tagload/mktag.py,
                                                         or tools/ap8/mkap8.py, which runs mktag.py inside)
    seal       -                                         EDC/ECC of every rewritten sector

G = <root>/games/mshvsf.  <root> is a copy of the project's tools (the same files the browser patcher carries in its
bundle; in the browser it is the unpacked bundle itself), so the tools run UNMODIFIED with their own relative paths:
their data directories (work/, build/, disc/) are filled from the user's disc in that copy, never in the repository.
The harness (class Tools)
  * hands the tools the user's image as their source (mktag.SRC_BIN) and an Overlay (copy-on-write, xvb/cdrom.py)
    when they copy and open the output image,
  * defers their per-sector EDC/ECC (fix_sector) to one vectorised pass,
  * takes ALL of our MIPS code from builder/data/mshvsf/blobs (PREBAKED below): the builder compiles nothing and runs
    no external program.  Words of the game inside our code are stored as references to the user's disc
    (xvb/gameref.py), filled in after the SHA-1 check.
So whatever those tools build, this builds, with the same bytes (work/mshvsf_release/record.py checks it).
"""
import builtins, contextlib, hashlib, importlib, io, json, os, shutil, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
BUILDER = os.path.abspath(os.path.join(HERE, ".."))
REPO = os.path.abspath(os.path.join(BUILDER, ".."))
if BUILDER not in sys.path: sys.path.insert(0, BUILDER)
from xvb import cdrom                                          # noqa: E402
from xvb.pipeline import BuildError, sha1_file, _enc, _dec, _plain_sha1, _LineLog, _argv, cue_text, pops_env, pops_suffix, POPS_MARK   # noqa: E402

GAME = "mshvsf"
DATA = os.path.join(BUILDER, "data", GAME)
BLOBS = os.path.join(DATA, "blobs")
G_REL = "games/mshvsf"
EXE = "SLUS_007.93"
NCHAR = 0x17
TITLE = "Marvel Super Heroes vs. Street Fighter (USA)"


def known():
    return json.load(open(os.path.join(DATA, "known.json")))


# ---------------------------------------------------------------- the tool root
# (directory, file filter, recursive): the files of the repository the build runs.  Shared with patcher/make.py
# (the browser bundle) - the command line copies exactly these into <work>/root.
def _py(f): return f.endswith(".py")


ROOT_SPEC = [
    ("builder/xvb", _py, False), ("builder/mshb", _py, False),
    ("builder/data/mshvsf", lambda f: f.endswith(".json"), True),
    ("tools", lambda f: _py(f) and not f.startswith("cold"), False),
    ("tools/snd", _py, False), ("tools/ap", _py, False),
    ("common/dsp", lambda f: f in ("dsp.py", "dsmpatch.py", "dsm2patch.py"), False),      # (1.2 2 MB --dsm2: dsm2patch, the DSM2 decoder's EXE units)
    ("games/mshvsf/tools", lambda f: f == "reloc.py", False),
    ("games/mshvsf/tools/tagload", lambda f: f in ("mktag.py", "tiercost.py", "lzb.py", "a0copy.json"), False),   # 1.2 load time: lzb (RZ copies), a0copy.json
    ("games/mshvsf/tools/ap8", lambda f: f == "mkap8.py", False),
    ("games/mshvsf/tools/ap", lambda f: f == "build8.py", False),
    ("games/mshvsf/tools/gameplay", lambda f: f in ("allpatches.py", "tagmode.py", "menuversion.py", "pad.py", "menus.py", "cyber.py", "training.py",
                                                    "cyswap.py", "exopt.py", "arcbal.py", "norimaro.py", "norijp.py", "endjp.py", "rndsel.py",
                                                    "exsc.py", "hero.py"), False),   # 1.1: Cyber-Akuma fix, EX OPTIONS, ARCADE BALANCE, Norimaro; 1.2 norijp, endjp, RANDOM, EX super cancel, HERO BATTLE
    ("games/mshvsf/tools/l2", lambda f: f in ("l2.py", "g2get.py", "g2pack.py"), False),                   # 1.1: packed frame groups (--l2g)
    ("games/mshvsf/tools/mtap", lambda f: f == "mtap4.py", False),                                         # 1.1: VERSUS CPU row (--vsmenu)
    ("common/mtap", lambda f: f in ("mtpatch.py", "mtbuild.py", "cvc.py"), False),                          # (shared VERSUS CPU core: its patch list; cvc: mktag's test-build guard)
    ("common/jingle", lambda f: f == "xa2spu.py", False),                                                   # (tools/jingle/mshjg.py imports it)
    ("common", lambda f: f == "bossbgm.py", False),                                                         # 1.2 TEAM VERSUS: KO music on the boss stage
    ("games/mshvsf/tools/logo", lambda f: f in ("mshcards.py", "mshcard2.bin"), False),
    ("games/mshvsf/tools/snd", lambda f: f in ("sndbank.py", "sndbuild.py", "sn8build.py", "arcvox.json"), False),   # 1.1 8 MB: voice streaming (+ arcade voices)
    ("games/mshvsf/tools/speed", lambda f: f in ("a0mem.py", "parse.py", "ahead.py", "meter.py", "slib.py"), False),
    ("games/mshvsf/tools/ach", lambda f: f in ("mshach.py", "set.py"), False),          # --ach (built-in achievements)
    ("games/mshvsf/tools/skip", lambda f: f == "mshskip.py", False),                    # START skips the end of a match
    ("tools/ach", lambda f: f in ("achbuild.py", "setc.py"), False),
    ("pylib/pepa", lambda f: f == "__init__.py", False), ("pylib/pepa/core", lambda f: f in ("__init__.py", "config.py"), False),    # (1.2 beta) the pinned
    ("pylib/pepa/engines", lambda f: f == "__init__.py", False),                                                                     # pepa modules the tools import
    ("pylib/pepa/engines/capcom_dsp", lambda f: f in ("__init__.py", "dsmpatch.py", "paths.py", "dlib.py"), False),                 # (mktag: dsmpatch; dsm2patch: dlib)
]
# record mode (developers): the tools compile our code, so their sources come along (everything but caches/objects)
RECORD_SPEC = [("games/mshvsf/tools", lambda f: not f.endswith((".pyc", ".o", ".elf")), True),
               ("common/dsp", lambda f: not f.endswith(".pyc"), True),
               ("common/mtap", lambda f: not f.endswith((".pyc", ".o", ".elf")), True),
               ("common/jingle", lambda f: not f.endswith(".pyc"), True),            # (1.2: snd.c / rdz.c include jgwait.h)
               ("tools", lambda f: not f.endswith(".pyc"), True),
               ("pylib/pepa", lambda f: not f.endswith(".pyc"), True)]      # (1.2 beta: the whole pinned pepa package while the tools compile)
SKIP_DIRS = ("__pycache__", "obj", "mister", "test")


# The game's tool files the build runs are taken from a frozen copy, builder/data/mshvsf/tools (repository layout), made
# by work/mshvsf_release/record.py from the sources it baked: development in games/mshvsf/tools goes on without
# touching the release builder (and the blobs always match the tools that use them).
SNAP = os.path.join(DATA, "tools")
SNAP_PREFIXES = ("games/mshvsf/", "common/", "pylib/")       # (common/: dsp, mtap, jingle, bossbgm.py)


def pylib_src():
    """record mode: the installed pepa package (the project's uv environment) -> the directory that holds it"""
    import importlib.util
    spec = importlib.util.find_spec("pepa")
    if spec is None or not spec.submodule_search_locations: return None
    return os.path.dirname(list(spec.submodule_search_locations)[0])


def root_files(spec=ROOT_SPEC, repo=REPO, snapshot=True):
    """[(relative path, path on disk)] of the tool root, sorted (reproducible bundle).  snapshot: the game's tool
    files from SNAP (when it exists) instead of the repository"""
    out = {}
    for rel, keep, rec in spec:
        base = SNAP if snapshot and (rel + "/").startswith(SNAP_PREFIXES) and os.path.isdir(SNAP) else repo
        top = os.path.join(base, *rel.split("/"))
        if rel.startswith("pylib/") and base != SNAP:          # (1.2 beta) from the installed package
            if not pylib_src(): continue
            top = os.path.join(pylib_src(), *rel.split("/")[1:]); base = None
        if not os.path.isdir(top): continue
        for d, sub, files in os.walk(top):
            sub[:] = sorted(s for s in sub if s not in SKIP_DIRS) if rec else []
            for f in sorted(files):
                p = os.path.join(d, f)
                if keep(f): out[(os.path.relpath(p, base) if base else "pylib/" + os.path.relpath(p, pylib_src())).replace(os.sep, "/")] = p
    return sorted(out.items())


def make_root(root, record=False):
    """copy the tool root (CLI); record mode: the live sources the tools compile (repository), and local_paths.json"""
    files = dict(root_files(ROOT_SPEC, snapshot=not record))
    if record: files.update(root_files(RECORD_SPEC, snapshot=False))
    for rel, p in sorted(files.items()):
        dst = os.path.join(root, *rel.split("/"))
        if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(p) and open(dst, "rb").read() == open(p, "rb").read(): continue
        os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(p, dst)
    lp = os.path.join(root, "local_paths.json")
    if record and os.path.exists(os.path.join(REPO, "local_paths.json")): shutil.copyfile(os.path.join(REPO, "local_paths.json"), lp)
    elif not record and os.path.exists(lp): os.remove(lp)            # no compiler path in a normal build


def snapshot(repo=REPO):
    """record.py: freeze the game's tool files of the build (from the repository) into SNAP"""
    if os.path.isdir(SNAP): shutil.rmtree(SNAP)
    for rel, p in root_files(ROOT_SPEC, repo, snapshot=False):
        if rel.startswith(SNAP_PREFIXES):
            dst = os.path.join(SNAP, *rel.split("/")); os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(p, dst)


def gdir(root, *p): return os.path.join(root, *G_REL.split("/"), *p)


# ---------------------------------------------------------------- stage: verify
SYSTEM_CNF_SERIALS = {          # boot file -> (game, region text); identification of discs this builder does not take
    "SLUS_007.93": ("mshvsf", "USA"), "SLPS_011.42": ("mshvsf", "Japan"), "SLES_011.44": ("mshvsf", "Europe"),
    "SLPS_911.43": ("mshvsf", "Japan, PlayStation the Best"),
}


def identify(path, sha1=None, size=None):
    """-> dict(status ok | patched | region | notgame | notimage | baddump, message, sha1, size)"""
    kn = known(); inp = kn["input"]
    if sha1 is None: sha1, size = sha1_file(path)
    if sha1 == inp["sha1"]:
        return dict(status="ok", sha1=sha1, size=size, message=inp["title"], game=GAME)
    for e in kn.get("expected", []) + kn.get("previous", []):
        if sha1 == e["sha1"]:
            return dict(status="patched", sha1=sha1, size=size, game=GAME, message="This image is already patched (it is a %s image this builder made). "
                        "Use the original, unmodified disc image." % ("tag hack + restored frames" if e.get("arcade_set") else "tag hack with the 8 MB loader" if e["variant"] == "8mb" else "tag hack"))
    try:
        if size % cdrom.SECTOR: raise ValueError
        d = cdrom.Disc(path); names = {n: (l, s) for n, l, s in d.walk()}
    except Exception:
        return dict(status="notimage", sha1=sha1, size=size, message="This is not a raw PlayStation disc image (MODE2/2352 .bin).")
    if EXE not in names:
        return dict(status="notgame", sha1=sha1, size=size, message="This disc is not Marvel Super Heroes vs. Street Fighter (USA, %s)." % inp["serial"])
    l, s = names.get("DMY.DAT", (None, 0))
    patched = size != inp["size"]
    if l is not None and not patched:
        blk = d.sec(l)
        patched = any(blk)                       # stock DMY.DAT is padding (zeros); the tag hack puts its loader there
    if patched:
        return dict(status="patched", sha1=sha1, size=size, game=GAME, message="This looks like an image that already carries the tag hack (or another modification). "
                    "Use the original, unmodified disc image.")
    return dict(status="baddump", sha1=sha1, size=size, game=GAME, message="This is the right game (%s) but not the known good dump: its SHA-1 is %s, expected %s "
                "(size %d bytes). It may be modified or badly dumped; the patch is only applied to the exact original." % (inp["serial"], sha1, inp["sha1"], inp["size"]))


# ---------------------------------------------------------------- stage: extract
def extract(image, root):
    """the game files into the tool root -> lba map {name: [lba, size]} (the format of games/mshvsf/work/lba_map.json).
    Every file up to 8 MB goes to G/work/disc_files (blob references read from there); the tools' own file directory
    G/work/loader/files gets the set it has on the development machine (data/mshvsf/loader_files.json: the battle
    files; tools/speed/ahead.py scans that directory)"""
    d = cdrom.Disc(image); lmap = {}
    allf = gdir(root, "work", "disc_files"); os.makedirs(allf, exist_ok=True)
    files = gdir(root, "work", "loader", "files"); os.makedirs(files, exist_ok=True)
    dspd = gdir(root, "work", "dsp", "files"); os.makedirs(dspd, exist_ok=True)
    os.makedirs(gdir(root, "disc"), exist_ok=True)
    loader = set(json.load(open(os.path.join(DATA, "loader_files.json"))))
    for full, lba, sz in d.walk():
        n = full.split("/")[-1]
        assert n not in lmap, "duplicate file name " + n
        lmap[n] = [lba, sz]
        if sz <= 8 << 20:
            b = d.read(lba, sz)
            dsts = [os.path.join(allf, n)] + ([os.path.join(files, n)] if n in loader else []) +                    ([os.path.join(dspd, n)] if n.startswith("SP_PL") and n.endswith(".DSP") else []) + ([gdir(root, "disc", EXE)] if n == EXE else [])
            for p in dsts:
                with open(p, "wb") as f: f.write(b)
    with open(gdir(root, "work", "lba_map.json"), "w") as f: json.dump(lmap, f)
    hot = os.path.join(DATA, "hot")                   # our play-volume tables (tiercost.py, hot tiers)
    if os.path.isdir(hot):
        os.makedirs(gdir(root, "work", "dsp", "hot"), exist_ok=True)
        for f in sorted(os.listdir(hot)):
            shutil.copyfile(os.path.join(hot, f), gdir(root, "work", "dsp", "hot", f))
    return lmap


# ---------------------------------------------------------------- shared cache (builder/record)
# MSHB_SHARED_CACHE (set by builder/record for its parallel builds): a folder where the sprite tiers and the sound levels
# of one key (SHA-1 of what they are made from) are kept once for every work folder.  The first build of a key makes
# them (holding <key>.lock), the others wait and copy.  Without the variable nothing changes.
def _shared(kind, key, local, compute, log=print):
    base = os.environ.get("MSHB_SHARED_CACHE")
    if not base: return compute()
    sd = os.path.join(base, kind, key); lk = sd + ".lock"
    os.makedirs(os.path.dirname(sd), exist_ok=True)
    while True:
        if os.path.exists(os.path.join(sd, ".done")):
            shutil.copytree(sd, local, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".done"))
            log("%s: from the shared cache %s" % (kind, key[:12])); return None
        try: os.mkdir(lk); break
        except FileExistsError:
            if time.time() - os.path.getmtime(lk) > 7200: shutil.rmtree(lk, ignore_errors=True)    # (a build that died)
            time.sleep(3)
    try:
        r = compute()
        tmp = "%s.tmp%d" % (sd, os.getpid())
        shutil.copytree(local, tmp, dirs_exist_ok=True)
        open(os.path.join(tmp, ".done"), "w").write(key)
        if os.path.exists(sd): shutil.rmtree(sd, ignore_errors=True)
        os.rename(tmp, sd)
        return r
    finally:
        shutil.rmtree(lk, ignore_errors=True)


# ---------------------------------------------------------------- stage: sprites
TIERS = ["dsh_cut", "dsh", "dsh_hot4", "dsh_hot8", "dsh_hot16", "dsh_hot32", "dsm", "dsm_hot16", "dsm_hot32", "dsm_hot64"]     # = mktag.TIERDIRS
TIERS_2MB = ["dsh_cut", "dsh", "dsh_hot4", "dsh_hot8", "dsh_hot16", "dsh_hot32", "dsm2", "dsm2_hot16", "dsm2_hot32", "dsm2_hot64",
             "dsh2_cut", "dsh2", "dsh2_hot4", "dsh2_hot8", "dsh2_hot16", "dsh2_hot32"]   # 1.2 2 MB (--dsm2 --dshfast): DSM2 + the H8 DSH files


def tiers_out(variant):
    """the tier directories a build's sprite stage leaves (TIERS_2MB for the 2 MB image)"""
    return TIERS_2MB if variant == "2mb" else TIERS


def sprite_key(root, variant="8mb"):
    """the stock sprite files + the encoder sources + their data (parameters, hot tiles) + the variant's tier set ->
    cache key of the tiers"""
    key = hashlib.sha1()
    if variant == "2mb": key.update(b"tiers 2mb dsm2 h8")             # (the 8 MB key is the one before)
    files = gdir(root, "work", "dsp", "files")
    for f in sorted(os.listdir(files)): key.update(f.encode() + open(os.path.join(files, f), "rb").read())
    for d in (HERE, os.path.join(DATA, "hot"), DATA):
        if not os.path.isdir(d): continue
        for f in sorted(os.listdir(d)):
            if f.endswith((".py", ".json")) and f != "known.json": key.update(f.encode() + open(os.path.join(d, f), "rb").read().replace(bytes((13, 10)), bytes((10,))))
    return key.hexdigest()


def stage_sprites(root, jobs=1, progress=None, log=print, reference=None, variant="8mb"):
    """the sprite tiers of every character -> G/work/dsp/<tier>/ (variant "2mb": DSH + DSM2 + H8, "8mb": DSH + DSM1).
    reference (developers): copy the tiers from that directory (games/mshvsf/work/dsp) instead of encoding them"""
    TIERS = tiers_out(variant)
    out = gdir(root, "work", "dsp")
    files = gdir(root, "work", "dsp", "files")
    if reference:
        for t in TIERS:
            os.makedirs(os.path.join(out, t), exist_ok=True)
            for c in range(NCHAR):
                p = os.path.join(reference, t, "SP_PL%02X.DSP" % c)
                if os.path.exists(p): shutil.copyfile(p, os.path.join(out, t, "SP_PL%02X.DSP" % c))
            if os.path.exists(os.path.join(reference, t, "stats.json")): shutil.copyfile(os.path.join(reference, t, "stats.json"), os.path.join(out, t, "stats.json"))
        log("sprites: copied from %s" % reference)
        return dict(reference=True)
    key = sprite_key(root, variant)
    stamp = os.path.join(out, "tiers.stamp")
    if os.path.exists(stamp) and open(stamp).read() == key:
        log("sprites: tiers in the work directory are current (cache)"); return dict(cached=True)
    t0 = time.time()
    tiers = os.path.join(out, "tiers")                  # (the shared cache copies this folder's tier directories only)

    def compute():
        from mshb import sprites, kernels
        assert list(sprites.TIERS) == globals()["TIERS"]
        if kernels.backend == "python": kernels.auto_backend()       # numba when it is there (the browser installs its JavaScript kernels)
        P = (lambda d, n, t, c, secs: progress(d / n, "%s %02X" % (t, c))) if progress else None
        sprites.encode_all(files, out, progress=P, jobs=jobs, variant=variant)
    if os.environ.get("MSHB_SHARED_CACHE"):
        def compute_tiers():
            compute()
            os.makedirs(tiers, exist_ok=True)
            for t in TIERS: shutil.copytree(os.path.join(out, t), os.path.join(tiers, t), dirs_exist_ok=True)
        _shared("sprites", key, tiers, compute_tiers, log)
        for t in TIERS: shutil.copytree(os.path.join(tiers, t), os.path.join(out, t), dirs_exist_ok=True)
        shutil.rmtree(tiers, ignore_errors=True)
    else:
        compute()
    open(stamp, "w").write(key)
    log("sprites: %.1f s" % (time.time() - t0))
    return dict(cached=False, seconds=time.time() - t0)


# ---------------------------------------------------------------- stage: sound
def _snd_job(a):
    root, c = a
    sb = _import_sndbank(root)
    t0 = time.time(); sb.levels(c)
    return c, time.time() - t0


def _import_sndbank(root):
    p = gdir(root, "tools", "snd")
    if p not in sys.path: sys.path.insert(0, p)
    t = os.path.join(root, "tools")
    if t not in sys.path: sys.path.insert(0, t)
    import sndbank
    assert os.path.normcase(os.path.dirname(os.path.abspath(sndbank.__file__))) == os.path.normcase(os.path.abspath(p)), sndbank.__file__
    return sndbank


NBANK = NCHAR + 1                                       # the 23 character banks + COMMON.SE (sndbank.COMMON = 0x17)


def stage_sound(root, jobs=1, progress=None, log=print):
    """every level of every bank (characters + COMMON), into the cache sndbank.py keeps (G/build/snd); mktag.py then
    finds them.  The banks do not depend on each other: the command line builds them in parallel processes."""
    if os.environ.get("MSHB_SHARED_CACHE"):            # sndbank.py keys each file by its content: the shared folder is keyed by
        key = hashlib.sha1()                            # the stock files and the encoder's sources
        for d in (gdir(root, "tools", "snd"), os.path.join(root, "tools", "snd"), gdir(root, "work", "disc_files")):
            if not os.path.isdir(d): continue
            for f in sorted(os.listdir(d)):
                q = os.path.join(d, f)
                if os.path.isfile(q) and (f.endswith(".py") or "disc_files" in d): key.update(f.encode() + open(q, "rb").read())
        return _shared("sound", key.hexdigest(), gdir(root, "build", "snd"), lambda: _stage_sound(root, jobs, progress, log), log)
    return _stage_sound(root, jobs, progress, log)


def _stage_sound(root, jobs=1, progress=None, log=print):
    todo = [(root, c) for c in range(NBANK)]; done = 0
    if jobs > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(min(jobs, NCHAR)) as ex:
            for c, s in ex.map(_snd_job, todo):
                done += 1; log("sound: bank %02X %.1f s" % (c, s))
                if progress: progress(done / NBANK, "bank %d of %d" % (done, NBANK))
    else:
        for j in todo:
            c, s = _snd_job(j); done += 1; log("sound: bank %02X %.1f s" % (c, s))
            if progress: progress(done / NBANK, "bank %d of %d" % (done, NBANK))


# ---------------------------------------------------------------- arcade sets
def arcade_sets():
    return json.load(open(os.path.join(DATA, "arcade_sets.json")))


def check_arcade(paths, root):
    """identify an arcade set -> (set name or "unknown set", desc); raises BuildError"""
    b8 = _tool(root, "games/mshvsf/tools/ap", "build8")
    try: prg, roms, desc = b8.read_arcade(list(paths))
    except b8.Fail as ex: raise BuildError(str(ex), code="arcade")
    del prg, roms
    for name, e in arcade_sets().items():
        if all(desc.get(k) == v for k, v in e["roms"].items()): return e["title"], desc
    return None, desc


def _tool(root, rel, name):
    """a tool module of this game by its path, under its own module name ("mshb_tool_" + name): XvSF has tools of the
    same name (tools/ap/build8.py) and both builders may run in one interpreter (the patcher page)"""
    p = os.path.join(root, *rel.split("/"))
    for q in (p, os.path.join(root, "tools", "ap"), os.path.join(root, "tools"), os.path.join(root, "common", "dsp")):
        if q not in sys.path: sys.path.insert(0, q)
    key = "mshb_tool_" + name
    m = sys.modules.get(key)
    f = os.path.join(p, name + ".py")
    if m is None or os.path.normcase(os.path.abspath(m.__file__)) != os.path.normcase(os.path.abspath(f)):
        import importlib.util
        spec = importlib.util.spec_from_file_location(key, f); m = importlib.util.module_from_spec(spec)
        sys.modules[key] = m; spec.loader.exec_module(m)
    return m


def stage_arcade(root, arcade, image, outdir, log=print, flags=()):
    """flags: the disc's tool flags (1.2 --norijp: Norimaro's English balloon frames first in the restored SP_PL11)"""
    b8 = _tool(root, "games/mshvsf/tools/ap", "build8")
    if os.path.isdir(outdir): shutil.rmtree(outdir)
    try:
        with _argv("build8.py"): b8.main(["build8.py", "--arcade", *arcade, "--disc", image, "--out", outdir]
                                         + (["--norijp"] if "--norijp" in flags else []))
    except b8.Fail as ex: raise BuildError(str(ex), code="arcade")
    man = json.load(open(os.path.join(outdir, "manifest.json")))
    bad = {k: v["error"] for k, v in man["chars"].items() if "error" in v}
    if bad: log("arcade: characters kept stock: %s" % bad)


# ---------------------------------------------------------------- prebaked blobs (our own MIPS code)
# Every function of the tools that generates OUR code (the compiler / assembler runs inside them), with the module
# it lives in.  Their recorded results are in builder/data/mshvsf/blobs, keyed by function + arguments + context.
# attributes a prebaked function sets on itself besides its result (the tools read them through the module's name, which is
# the wrapper): recorded in the manifest entry as "state" and set on the wrapper on replay.  1.2: the RD rewrite
# (mktag.rd_sections: our glue.S sections) that mktag.exe_patches adds.
FN_ATTRS = {"mktag.build_blob": ("rd",), "mkap8.build_blob8": ("rd",)}
# module globals a prebaked function sets (recorded as "state" "mod:NAME", set on the module on replay).  1.2 --achsplit:
# mshach.code -> build() sets mshach.MODULE, the menu module mktag.py writes after the OPE.ARC copy (else the RAM-watch
# test pattern module_fill() goes there).
MOD_ATTRS = {"mshach.code": ("MODULE",)}

PREBAKED = [
    ("mktag", "build_blob"),        # loader blob + resident glue + GPU pool cap (tools/tagload: tagload.c, glue.S, snd.c)
    ("mkap8", "build_blob8"),       # the 8 MB loader blob (tools/ap8: ap8.c, entry8.S + the 2 MB loader)
    ("mkap8", "menu_part"),         # 8 MB menu code (ap8menu.S)
    ("mkap8", "build_s8"),          # 1.1 8 MB voice streaming engine (tools/ap8/s8: s8.c, snd8e.c), a disc file
    ("sndbuild", "hook"),           # sound unload hook (unlhook.S)
    ("meter", "parts"),             # speed meter (meter.S)
    ("allpatches", "patches"), ("allpatches", "overlay_patches"),       # gameplay layer (tagmode, pad, menus, cyber, version line)
    ("pepa.engines.capcom_dsp.dsmpatch", "patches"),        # sprite decoders (dsmdec.S; 1.2 beta: pepa's, imported by mktag.py)
    ("a0mem", "patches"), ("parse", "patches"), ("ahead", "patches"),   # speed modules
    ("mshcards", "card1"), ("mshcards", "card2_stub"),                 # boot card stubs (the card 2 picture is composed at build time)
    ("mshach", "code"),             # built-in achievements (--ach; tools/ach runtime + games/mshvsf/tools/ach)
    ("mshskip", "code"),            # START skips the end of a match (games/mshvsf/tools/skip; default on, --noskip)
    ("cyswap", "build"),            # 1.1 --cyswap: post-boss scene with the partner on point (gameplay/cyswap.S)
    ("exopt", "exe_build"), ("exopt", "screen"),     # 1.1 --exopt: EX OPTIONS / pause rows / FRAME SKIP / STAGE ANIM / ARCADE BALANCE
    ("l2", "image"), ("l2", "gate"), ("l2", "_asm"),  # 1.1 --l2g: packed frame groups (g2get image, gate, reader sites)
    ("mtpatch", "code"),            # 1.1 --vsmenu: the VERSUS CPU core (common/mtap + games/mshvsf/tools/mtap)
    ("dsm2patch", "patches"),       # 1.2 2 MB --dsm2: the DSM2 decoder's EXE units (common/dsp/dsm2dec.S)
]
KEY_ARGS = {                        # call-key arguments that would carry a machine path: made relative to the tool root
    "mtpatch.code": lambda T, args, kw: (({"cfg_sha1": hashlib.sha1(json.dumps(_enc(dict(args[0], dir=os.path.relpath(args[0]["dir"], T.root).replace(os.sep, "/"))),
                                                                                sort_keys=True).encode()).hexdigest()},) + tuple(args[1:]), kw),   # (the cfg holds stock words: only its SHA-1 goes into the manifest)
}
def _no_zip_path(x):
    """(1.2 beta) the arcade zip's path in a call key / the manifest -> "--noriarc" (machine-independent, no user path)"""
    if isinstance(x, str): return "--noriarc" if x.startswith("--noriarc=") else x
    if isinstance(x, tuple): return tuple(_no_zip_path(v) for v in x)
    if isinstance(x, list): return [_no_zip_path(v) for v in x]
    if isinstance(x, dict): return {k: _no_zip_path(v) for k, v in x.items()}
    return x


ARGS_IGNORED = {"sndbuild.hook"}                       # its arguments are the compiler prefix and an object directory
CONTEXT_FLAGS = ("--nospeed", "--noahead", "--meter", "--meteron", "--stockmeter", "--nodsh", "--nologo",
                 "--mcfix", "--exopt", "--frameskip", "--stageanim", "--achpop", "--fpsmeter", "--l2g", "--cyswap", "--arcbal", "--vsmenu",
                 "--sndverify", "--pstall",      # 1.1 (absent before: the 1.0 keys are unchanged)
                 "--nori", "--infmeter", "--nosmrow", "--sn8full",    # 1.1 final (m11_f6 / mshvsf_ap8_f5)
                 "--excard",                                          # 1.1 final 2026-11-24: EX OPTIONS rows in the card save
                 "--galfix",                                          # 2026-11-25 m11_gf1: a0mem.py GALFIX (read at import)
                 "--work2",                                           # GitHub #23
                 "--teamvs", "--norijp", "--endjp", "--random", "--noriarc",   # 1.2 (--noriarc = any --noriarc=SOURCE: the arcade set or the baked frames)
                 "--exsc", "--hero", "--heronori", "--achsplit", "--achhero",  # 1.2 release (m12_final2 / mshvsf_ap8_final3)
                 "--dsm2", "--dshfast")                               # 1.2 2 MB m12_dsm2: DSM2 tiers + decoder, H8 DSH files + dsh7dec.S
CONTEXT_ENV = ("POPS_FORCE",)                                         # 1.2: the PS2 / PS3 twin (m12_finalp3): loader + VERSUS core built -DPOPS_FORCE
FILE_BLOBS = {"dshdec.bin": ("work", "dsp", "dsh", "dshdec.bin"),     # the DSH1 decoder (common/dsp/dsh.py build mshvsf)
              "dsh2dec.bin": ("work", "dsp", "dsh2", "dshdec.bin")}   # (1.2 2 MB --dshfast) the H8 decoder dsh7dec.S (speed/dshfast/dsh2.py bin)


def manifest():
    p = os.path.join(BLOBS, "manifest.json")
    if not os.path.exists(p): return dict(format=1, calls={}, files={}, resolved={}, sources={})
    return json.load(open(p))


def _blob(sha):
    b = open(os.path.join(BLOBS, sha), "rb").read()
    if hashlib.sha1(b).hexdigest() != sha.split(".")[0]: raise BuildError("builder/data/mshvsf/blobs/%s is damaged (SHA-1 mismatch)" % sha, code="toolchain")
    return b


def source_hashes(repo=REPO):
    """SHA-1 of every source our code is made from (newlines normalised)"""
    out = {}
    for rel, p in root_files(RECORD_SPEC, repo, snapshot=False):
        if not rel.endswith((".py", ".c", ".S", ".h", ".ld", ".bin", ".json")) or rel.startswith("tools/") and not rel.startswith(("tools/logo/", "tools/snd/", "tools/speed/frame/")):
            continue
        out[rel] = hashlib.sha1(open(p, "rb").read().replace(b"\r\n", b"\n")).hexdigest()
    me = os.path.abspath(__file__)                       # the builder's own record / replay logic
    if os.path.isfile(me): out["builder/mshb/pipeline.py"] = hashlib.sha1(open(me, "rb").read().replace(b"\r\n", b"\n")).hexdigest()
    return out


def stale_sources(repo=REPO):
    rec = manifest().get("sources", {}); now = source_hashes(repo)
    return sorted(k for k in now if rec.get(k) != now[k])


class Tools:
    """the project's disc tools, imported from the tool root, with the output image virtual and our code prebaked"""

    def __init__(self, root, image, record=False, log=print):
        self.root = os.path.abspath(root); self.image = os.path.abspath(image); self.log = log; self.record = record
        self.G = gdir(self.root)
        self.overlays = {}; self.cache_events = []; self.man = manifest()
        self._corpus = None; self._files = {}
        self.purge()
        for p in [os.path.join(self.G, "tools", d) for d in ("tagload", "ap8", "ap", "gameplay", "speed", "snd", "logo", "ach", "skip", "l2", "mtap")] + \
                 [self.G + "/tools", os.path.join(self.root, "tools"), os.path.join(self.root, "common", "dsp"), os.path.join(self.root, "common", "mtap"),
                  os.path.join(self.root, "pylib")]:
            if p not in sys.path: sys.path.insert(0, p)
        self.mods = {}

    KEEP = ("xvb", "mshb", "games", "snd")               # stateless libraries (snd: the browser puts its JavaScript kernels into it)

    def purge(self):
        """forget the tool modules imported before (another build, the other game): fresh module state per build"""
        r = os.path.normcase(self.root)
        for n, m in list(sys.modules.items()):
            if n.split(".")[0] in self.KEEP: continue
            f = getattr(m, "__file__", None)
            if f and os.path.normcase(os.path.abspath(f)).startswith(r): del sys.modules[n]
            elif n.split(".")[0] == "pepa": del sys.modules[n]          # (1.2 beta) pepa from the tool root's pylib, not the environment
        for n in ("parse", "meter", "ahead", "reloc", "tagmode", "menus", "pad", "cyber", "slib", "deadcode", "dsp", "sndbank", "sndbuild"):
            m = sys.modules.get(n)                        # same names elsewhere (XvSF tools/speed ...): must come from the tool root
            if m is not None and not os.path.normcase(os.path.abspath(getattr(m, "__file__", "") or "")).startswith(r): del sys.modules[n]

    def _key(self, p): return os.path.normcase(os.path.abspath(p))

    def _open(self, path, mode="r", *a, **k):
        ov = self.overlays.get(self._key(path)) if isinstance(path, str) else None
        if ov is None:
            if isinstance(path, str) and self._key(path) == self._key(self.image) and mode == "rb" and not a and not k:
                return builtins.open(path, "rb", buffering=cdrom.READ_AHEAD)
            return builtins.open(path, mode, *a, **k)
        assert "b" in mode
        return cdrom.OverlayFile(ov)

    def _copyfile(self, src, dst):
        if self._key(src) == self._key(self.image):
            self.overlays[self._key(dst)] = cdrom.Overlay(self.image); return dst
        return shutil.copyfile(src, dst)

    def _getsize(self, p):
        ov = self.overlays.get(self._key(p))
        return ov.nsec * cdrom.SECTOR if ov is not None else os.path.getsize(p)

    def mod(self, name):
        if name in self.mods: return self.mods[name]
        m = importlib.import_module(name)
        f = os.path.normcase(os.path.abspath(m.__file__))
        assert f.startswith(os.path.normcase(self.root)), "%s imported from %s, not from the tool root" % (name, m.__file__)
        if hasattr(m, "shutil"):
            sh = type("shutil_shim", (), {"__getattr__": lambda s, n: getattr(shutil, n)})()
            sh.copyfile = self._copyfile; m.shutil = sh
        if hasattr(m, "subprocess"): m.subprocess = _Subprocess(self, name)
        if name in ("mktag", "mkap8"):
            m.open = self._open
            osm = type("os_shim", (), {"__getattr__": lambda s, n: getattr(os, n)})()
            pth = type("path_shim", (), {"__getattr__": lambda s, n: getattr(os.path, n)})()
            pth.getsize = self._getsize; osm.path = pth; m.os = osm
        if name == "mktag":
            m.fix_sector = cdrom.mark_for_seal
            m.SRC_BIN = self.image
        self.mods[name] = m
        return m

    # ---- prebaked blobs -------------------------------------------------------------------------------
    def read_game(self, name, off, n):
        if name not in self._files:
            p = gdir(self.root, "work", "disc_files", name)
            if os.path.isfile(p): self._files[name] = builtins.open(p, "rb").read()
            else:
                lmap = json.load(builtins.open(gdir(self.root, "work", "lba_map.json")))
                if name not in lmap: raise BuildError("builder/data/mshvsf/blobs refers to %s, which is not a file of the disc image" % name, code="toolchain")
                self._files[name] = tuple(lmap[name])
        f = self._files[name]
        if isinstance(f, bytes): return f[off:off + n]
        lba, size = f
        if off + n > size: return b""
        return cdrom.Disc(self.image).read(lba + off // 2048, off % 2048 + n)[off % 2048:]

    def ref(self, data):
        from xvb import gameref
        if self._corpus is None:
            fd = gdir(self.root, "work", "disc_files")
            self._corpus = gameref.Corpus({n: builtins.open(os.path.join(fd, n), "rb").read() for n in sorted(os.listdir(fd))}, first=(EXE,), cache_all=True)
        return gameref.encode(data, self._corpus)

    def load_blob(self, sha, resolved, what):
        res = _dec(json.loads(_blob(sha)), self.read_game)
        if resolved and _plain_sha1(res) != resolved:
            raise BuildError("%s: the code filled in from the disc image does not match the recorded result (blob %s)" % (what, sha[:12]), code="toolchain")
        return res

    def store_blob(self, res):
        b = json.dumps(_enc(res, self.ref), separators=(",", ":")).encode()
        sha = hashlib.sha1(b).hexdigest() + ".json"
        os.makedirs(BLOBS, exist_ok=True)
        if not os.path.exists(os.path.join(BLOBS, sha)): builtins.open(os.path.join(BLOBS, sha), "wb").write(b)
        assert _plain_sha1(_dec(json.loads(b), self.read_game)) == _plain_sha1(res)
        return sha, len(b), _plain_sha1(res)

    def context(self):
        menus = sys.modules.get("menus")
        ap8 = getattr(menus, "AP8", None) if menus else None
        ctx = dict(argv=sorted(set(a.split("=")[0] if a.startswith("--noriarc=") else a for a in sys.argv if a in CONTEXT_FLAGS or a.startswith("--noriarc="))),
                   ap8=list(ap8) if ap8 else None)
        env = {k: os.environ[k] for k in CONTEXT_ENV if os.environ.get(k)}
        if env: ctx["env"] = env                          # (absent unless set: the earlier keys are unchanged)
        return ctx

    def prebake(self, m, fname):
        orig = getattr(m, fname)
        if getattr(orig, "_mshb_prebaked", None) is self: return
        orig = getattr(orig, "_mshb_orig", orig)
        fn = m.__name__ + "." + fname

        def after(res, state=None):                       # side effects of the original that the tools rely on
            for k, v in (state or {}).items():
                if k.startswith("mod:"): setattr(m, k[4:], _dec(v, self.read_game))
                else: setattr(wrapped, k, _dec(v, self.read_game))
            if fn == "mkap8.build_blob8":
                sym = res[2]
                if "--exopt" not in sys.argv:            # (as mkap8.build_blob8: the 1.1 EX OPTIONS build has no OPTION line)
                    sys.modules["menus"].AP8 = (sym["tl_dbg"] + 13, sym["tl_dbg"] + 15)
                wrapped.sym = sym
            return res

        def wrapped(*args, **kw):
            ka = () if fn in ARGS_IGNORED else args; kk = {} if fn in ARGS_IGNORED else kw
            if fn in KEY_ARGS: ka, kk = KEY_ARGS[fn](self, ka, kk)
            ka = _no_zip_path(ka)                       # (1.2 beta) --noriarc=<the user's zip path> in an argv argument: keyed as --noriarc
            ctx = self.context()
            key = hashlib.sha1(json.dumps([fn, _enc(tuple(ka)), _enc(dict(kk)), ctx], sort_keys=True).encode()).hexdigest()
            if self.record:
                res = orig(*args, **kw)
                # (build_blob8 sets build_blob8.sym = this wrapper's attribute, and menus.AP8, itself)
                sha, size, rsha = self.store_blob(res)
                self.man["calls"][key] = dict(function=fn, args=_enc(tuple(ka)), kwargs=_enc(dict(kk)), context=ctx, blob=sha, size=size, resolved=rsha)
                st = {k: _enc(getattr(wrapped, k), self.ref) for k in FN_ATTRS.get(fn, ()) if hasattr(wrapped, k)}
                st.update({"mod:" + k: _enc(getattr(m, k), self.ref) for k in MOD_ATTRS.get(fn, ()) if getattr(m, k, None) is not None})
                if st: self.man["calls"][key]["state"] = st
                self.cache_events.append((fn, "baked")); self.log("%s: baked %s" % (fn, sha[:12]))
                return res
            e = self.man["calls"].get(key)
            if e is None:
                if os.environ.get("MSHB_DUMP_MISSING"):
                    json.dump([fn, _enc(tuple(ka)), _enc(dict(kk)), ctx], open(os.environ["MSHB_DUMP_MISSING"], "w"))
                raise BuildError("This combination of options needs our code %s(%s), which is not prebaked in builder/data/mshvsf/blobs "
                                 "(the builder never compiles; work/mshvsf_release/record.py bakes it)." % (fn, ", ".join(repr(x)[:40] for x in ka)), code="toolchain")
            self.cache_events.append((fn, "prebaked")); self.log("%s: prebaked %s" % (fn, e["blob"][:12]))
            return after(self.load_blob(e["blob"], e.get("resolved"), fn), e.get("state"))
        wrapped._mshb_prebaked = self; wrapped._mshb_orig = orig
        setattr(m, fname, wrapped)

    def prebake_all(self, ap8=False):
        """(called with the build's argv in sys.argv: mktag.py reads --l2g / --nodsh at import)"""
        if "--l2g" in sys.argv: self.prebake(self.mod("l2"), "image")      # mktag.py runs l2.image() at import
        mods = ["mktag"] + (["mkap8"] if ap8 else [])
        for n in mods: self.mod(n)
        if "--norijp" in sys.argv: nori_baked_hook(self.mod("norijp"))      # (1.2) --noriarc=@baked: the frames from data/mshvsf
        if "--endjp" in sys.argv: endjp_dsm2_hook(self.mod("endjp"))         # (1.2 2 MB --dsm2) SP_END1 coded with mshb/dsm2.py
        for mn, fn in PREBAKED:
            if mn == "mkap8" and not ap8: continue
            self.prebake(self.mod(mn), fn)
        for name, rel in FILE_BLOBS.items():           # our prebuilt files the tools read
            dst = gdir(self.root, *rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if self.record:
                src = os.path.join(REPO, G_REL, *rel)
                b = builtins.open(src, "rb").read()
                sha, size, rsha = self.store_blob(b)
                self.man["files"][name] = sha; self.man["resolved"][name] = rsha
            sha = self.man["files"].get(name)
            if sha is None: raise BuildError("the prebuilt %s is not in builder/data/mshvsf/blobs" % name, code="toolchain")
            builtins.open(dst, "wb").write(self.load_blob(sha, self.man["resolved"].get(name), name))

    def save_manifest(self):
        if not self.record: return
        self.man.update(format=1, sources=source_hashes(), note="our own MIPS code, made by work/mshvsf_release/record.py; blob name = SHA-1 of the blob")
        os.makedirs(BLOBS, exist_ok=True)
        out = os.environ.get("BUILDER_MANIFEST_OUT") or os.path.join(BLOBS, "manifest.json")   # (builder/record: parallel record
        json.dump(self.man, builtins.open(out, "w"), indent=1, sort_keys=True)                 #  builds, merged afterwards)

    def finish(self, name):
        ov = self.overlays[self._key(gdir(self.root, "build", name + ".bin"))]
        t0 = time.time(); n = ov.seal_marked(); self.seal_time = time.time() - t0
        self.log("sealed %d sectors (EDC/ECC); %d sectors differ from or follow the original image" % (n, len(ov.dirty)))
        return ov


class _Subprocess:
    """the builder runs no external program; only record mode passes the calls through"""
    def __init__(self, tools, name): self.t = tools; self.name = name

    def __getattr__(self, n):
        import subprocess
        f = getattr(subprocess, n)
        if n not in ("check_call", "check_output", "run", "call", "Popen"): return f

        def run(cmd, *a, **k):
            prog = cmd[0] if isinstance(cmd, (list, tuple)) else cmd
            if not self.t.record:
                raise BuildError("%s tried to run %s: the builder never compiles; this code must be prebaked in builder/data/mshvsf/blobs."
                                 % (self.name, os.path.basename(str(prog))), code="toolchain")
            return f(cmd, *a, **k)
        return run


INTERNAL = {"2mb": "mshvsf_tag", "8mb": "mshvsf_ap8"}


# ---------------------------------------------------------------- Norimaro's English frames (1.2 --norijp)
NORI_FILE = os.path.join(DATA, "nori_en.json")


def nori_save(ext, path=NORI_FILE, tool_sha1=None):
    """(developers, work/release14/record_msh.py) norijp.Ext made from an arcade set -> data/mshvsf/nori_en.json.  The
    arcade's English balloon "AUTOGRAPH PLEASE!" (4 frames) and hyper text "I WARNED YOU!": 5 sprite groups + their RLE
    tiles, the same for every MSHvSF set (program ROM .09 and the graphics ROMs are shared by all regions); the owner
    approved shipping them in the patch (2026-12-07), so the 2 MB images carry them without an arcade set."""
    d = dict(format=1, what="MSHvSF Norimaro: English balloon / hyper text frames (games/mshvsf/tools/gameplay/norijp.py Ext)",
             tiles=[[r.hex(), h] for r, h in ext.tiles], groups=ext.groups.hex(), newoff={"%x" % k: v for k, v in sorted(ext.newoff.items())})
    if tool_sha1: d["tool_sha1"] = tool_sha1             # (builder/record: made again when norijp.py changes)
    d["sha1"] = hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest()
    json.dump(d, open(path, "w"), indent=1, sort_keys=True)
    return d["sha1"]


def nori_load(norijp, path=NORI_FILE):
    d = json.load(open(path))
    sha = d.pop("sha1")
    if hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest() != sha:
        raise BuildError("builder/data/mshvsf/nori_en.json is damaged (SHA-1 mismatch)", code="toolchain")
    return norijp.Ext([(bytes.fromhex(r), h) for r, h in d["tiles"]], bytes.fromhex(d["groups"]),
                      {int(k, 16): v for k, v in d["newoff"].items()}, {"set": "baked"})


def nori_baked_hook(norijp):
    """norijp.english(["@baked"], stock) -> the baked frames (checked against the disc's SP_PL11 as the arcade path does)"""
    if getattr(norijp.english, "_mshb_baked", False): return
    orig = norijp.english

    def english(arcade, stock, log=print, ctx=None):
        if list(arcade) != [NORI_BAKED]: return orig(arcade, stock, log=log, ctx=ctx)
        ext = nori_load(norijp)
        if os.path.join(norijp.ROOT, "common", "dsp") not in sys.path: sys.path.insert(0, os.path.join(norijp.ROOT, "common", "dsp"))
        import dsp as D                                  # (the same check norijp.english makes on the arcade path)
        n = D.DSP(stock); n.decode_all()
        if len(n.sec[1]) != norijp.SEC1_STOCK or len(n.tiles) != norijp.NTILES_STOCK:
            raise BuildError("norijp: SP_PL11.DSP is not the stock file", code="toolchain")
        log("norijp: English balloon / hyper text from the builder's data: %d new tiles (%d B RLE), %d groups (%d B)" % (
            len(ext.tiles), sum(len(r) for r, h in ext.tiles), len(ext.newoff), len(ext.groups)))
        return ext
    english._mshb_baked = True
    norijp.english = english


def endjp_dsm2_hook(endjp):
    """(1.2 2 MB, mktag --dsm2 sets endjp.DSM2) endjp's SP_END1 re-encode with the builder's DSM2 port (mshb/dsm2.py,
    the same bytes as common/dsp/dsm2tier.py: the tool's search, K 4/6/8/12/16 x penalty 0/4/8, smallest wins)"""
    if getattr(endjp._backend, "_mshb_dsm2", False): return
    orig = endjp._backend

    def _backend():
        if not getattr(endjp, "DSM2", False): return orig()
        from mshb import dspfile, dsm2

        def enc(x, rle): return dsm2.encode_search(x, ENDJP_DSM2_KS, ENDJP_DSM2_PENS, rle=rle)[0]

        def streams(x):
            x.decode_all(); return [(i, int(x.off[i]), int(x.clen[i])) for i in range(x.n)]
        return dspfile.DSP, enc, streams
    _backend._mshb_dsm2 = True
    endjp._backend = _backend


ENDJP_DSM2_KS, ENDJP_DSM2_PENS = (4, 6, 8, 12, 16), (0, 4, 8)        # = games/mshvsf/tools/gameplay/endjp.py _backend (DSM2)


def stage_disc(T, flags, content=None, ap8=False, arcade=()):
    """tools/tagload/mktag.py NAME [flags]  or  tools/ap8/mkap8.py NAME [--content DIR] [flags]  -> Overlay.
    ap8 without content: the 8 MB loader without restored frames (all four characters full from upper RAM, stock voices).
    Norimaro's English frames (--norijp): --noriarc=<the arcade set>, or --noriarc=@baked without one."""
    ap8 = ap8 or content is not None
    name = INTERNAL["8mb" if ap8 else "2mb"]
    flags = list(flags)
    if "--norijp" in flags and not any(a.startswith("--noriarc=") for a in flags) and not (ap8 and arcade):
        k = next((i for i, a in enumerate(flags) if a.startswith("--title=")), len(flags))     # (tools/build.py M12 order)
        flags.insert(k, "--noriarc=" + ("|".join(arcade) if arcade else NORI_BAKED))
    if ap8:
        argv = ["mkap8.py", name] + (["--content", content] if content else []) + flags + (
            ["--sn8arc"] + list(arcade) if content and arcade else [])          # the arcade voices from the same set (mkap8 adds --noriarc)
        with _argv(*argv): T.prebake_all(ap8); T.mod("mkap8").main(argv)
    else:
        argv = ["mktag.py", name] + flags
        with _argv(*argv): T.prebake_all(ap8); T.mod("mktag").main(argv)
    return T.finish(name)


# ---------------------------------------------------------------- configurations
RELEASE = "1.2"
RELEASE_TITLE = "TAG HACK 1.2"                          # 2 MB = games/mshvsf/build/m12_dsm2 (was m12_final2), 8 MB = mshvsf_ap8_final5 (docs/RELEASE_FINAL2.md)
RELEASE_FLAGS = ["--meter"]                            # the meter is built (its flag word holds the EX option bytes); 1.2 has no row for it
RELEASE_11 = ["--mcfix", "--exopt", "--stageanim", "--l2g", "--cyswap", "--arcbal", "--teamvs", "--nori", "--infmeter", "--nosmrow",
              "--excard", "--galfix"]                  # the 1.1 set with --teamvs (1.2 TEAM VERSUS) in place of --vsmenu
RELEASE_12 = ["--norijp", "--endjp", "--random", "--exsc", "--hero", "--heronori"]      # 1.2 (tools/build.py M12_FLAGS; + --noriarc=)
RELEASE_12_ACH = ["--achsplit", "--achhero"]          # 1.2: achievements core + menu module (needs --ach)
RELEASE_12_DSM2 = ["--dsm2", "--dshfast"]              # 1.2 2 MB m12_dsm2 (tools/build.py --extra=--dsm2 --dshfast): DSM2 sprite codec + H8 DSH files
RELEASE8_TITLE = RELEASE_TITLE                          # 8 MB (--ram8 / --arcade) = mshvsf_ap8_final5's recipe (tools/build.py MSH8_FLAGS; no --teamvs / --l2g ...)
RELEASE8 = ["--mcfix", "--stageanim", "--cyswap", "--nori", "--nosmrow", "--galfix"]
RELEASE8_12 = ["--norijp", "--endjp", "--sn8full", "--work2"]       # + voice streaming (arcade voices with an arcade set, else stock)
RELEASE8_11 = ["--exopt", "--arcbal", "--infmeter", "--excard", "--teamvs", "--random", "--exsc", "--hero", "--heronori"]   # every 1.2 feature of the 2 MB image (mshvsf_ap8_final5, msh8all; --l2g is 2 MB only)
# --work2 (GitHub #23, mshvsf_ap8_i23e): a code slot keeps one character per boot, others run from the 2 MB area (emulators
# with a block cache missed the upper-RAM rewrites).
NORI_BAKED = "@baked"                                   # --noriarc=@baked: Norimaro's English frames from data/mshvsf/nori_en.json (no arcade set)


def tool_flags(logo=True, meter="off", extra=(), achievements=True, ap8=False):
    """the builder's options -> flags of tools/tagload/mktag.py (and tools/ap8/mkap8.py, which hands them on).
    meter: "off" (in the OPTION menu, off at boot; the release), "on" (on at boot), "none" (no meter code).
    2 MB = the 1.2 release m12_final2 (its EX OPTIONS menu needs the meter: "none" is refused); ap8 (8 MB) = mshvsf_ap8_final5.
    Norimaro's English balloon / hyper text (--norijp) are always in: from the arcade set when one is given (stage_disc
    puts --noriarc=SET there), else the frames baked in data/mshvsf/nori_en.json (--noriarc=@baked)."""
    f = []
    if meter in ("off", "on"): f.append("--meter")
    if meter == "on": f.append("--meteron")
    if not logo: f.append("--nologo")
    if achievements: f.append("--ach")                    # built-in achievements (CLI opt-out --no-achievements)
    if meter == "none": raise BuildError("--meter none: the 1.2 image keeps its EX option bytes in the meter's flag word; use --meter off.", code="option")
    if meter == "on": raise BuildError("--meter on: the 1.2 release has no speed meter (development builds only).", code="option")
    if ap8:
        f += RELEASE8 + (["--achpop"] if achievements else []) + RELEASE8_12 + (RELEASE_12_ACH if achievements else []) + RELEASE8_11
    else:
        f += RELEASE_11 + (["--achpop"] if achievements else []) + RELEASE_12 + (RELEASE_12_ACH if achievements else [])
    f += ["--title=" + (RELEASE8_TITLE if ap8 else RELEASE_TITLE)]
    if not ap8: f += RELEASE_12_DSM2
    return f + list(extra)


def version_text(root=None, flags=()):
    t = next((a.split("=", 1)[1] for a in flags if a.startswith("--title=")), None)
    if t: return t
    try:
        return importlib.import_module("menuversion").DEFAULT
    except Exception:
        return "TAG HACK"


def output_name(arcade, ver="TAG HACK 0.1", ap8=False):
    return "%s [%s%s]" % (TITLE, ver.title(), " + Restored Frames" if arcade else " 8 MB" if ap8 else "")


STAGES = [("verify", "Checking the disc image"), ("extract", "Reading the game files"), ("sprites", "Re-encoding the character graphics"),
          ("sound", "Rebuilding the sound banks"), ("arcade", "Restoring animation frames from the arcade set"), ("disc", "Assembling the patched disc")]


def expected(variant, setname, flags):
    for e in known().get("expected", []):
        if e["variant"] == variant and e.get("arcade_set") == setname and e["flags"] == sorted(flags): return e
    return None


def run(disc, work, root=None, arcade=(), flags=(), name=None, jobs=1, progress=None, log=print, record=False, known_sha1=None,
        sprite_ref=None, skip_sound=False, arcade_built=False, ap8=False, pops=False):
    """-> dict(overlay=Overlay, name=..., variant, arcade_set, times).  root: the tool root (default <work>/root, made
    here); the browser passes its unpacked bundle.  ap8: the 8 MB loader without an arcade set (an arcade set implies
    it).  progress(stage, fraction, text); log(line)."""
    if pops and (arcade or ap8): raise BuildError("The PS2 / PS3 version is a 2 MB image: build it without --ram8 / an arcade set.", code="option")
    times = {}; info = dict(times=times, flags=list(flags))
    P = (lambda s, f, t="": progress(s, f, t)) if progress else (lambda s, f, t="": None)

    def stage(key):
        @contextlib.contextmanager
        def cm():
            t0 = time.time(); P(key, 0.0)
            yield
            times[key] = times.get(key, 0) + time.time() - t0; P(key, 1.0)
        return cm()
    os.makedirs(work, exist_ok=True)
    if root is None:
        root = os.path.join(work, "root"); make_root(root, record)
    with stage("verify"):
        idn = identify(disc, *(known_sha1 or sha1_file(disc, lambda f: P("verify", f))))
        if idn["status"] != "ok": raise BuildError(idn["message"], code=idn["status"])
        log("input: %s  sha1 %s" % (idn["message"], idn["sha1"])); info["input"] = idn
    with stage("extract"):
        stamp = gdir(root, "work", "extract.stamp")
        if os.path.exists(stamp) and open(stamp).read() == idn["sha1"]: log("extract: files are current")
        else:
            lmap = extract(disc, root); log("extracted %d files" % len(lmap))
            open(stamp, "w").write(idn["sha1"])
    if arcade:
        with stage("verify"):
            setname, desc = check_arcade(arcade, root)
            info["arcade_set"] = setname or "unknown set"; log("arcade set: %s" % info["arcade_set"])
    with stage("sprites"):
        info["sprites"] = stage_sprites(root, jobs, lambda f, t="": P("sprites", f, t), log, reference=sprite_ref,
                                        variant="8mb" if (arcade or ap8) else "2mb")
    if not skip_sound:
        with stage("sound"):
            stage_sound(root, jobs, lambda f, t="": P("sound", f, t), log)
    buf = _LineLog(log)
    content = None
    if arcade:
        content = gdir(root, "work", "ap", "content")
        if arcade_built: log("arcade: content built before (%s)" % content)
        else:
            with stage("arcade"), contextlib.redirect_stdout(buf):
                stage_arcade(root, list(arcade), disc, content, log, flags)
    T = Tools(root, disc, record, log)
    with stage("disc"), contextlib.redirect_stdout(buf), pops_env(pops):
        ov = stage_disc(T, list(flags), content, ap8, list(arcade))
        ver = version_text(flags=flags)
    buf.flush()
    T.save_manifest()
    # (1.2) no dual composition: tools/ap8/mkap8.py makes the whole 8 MB disc (in 2 MB mode its loader blob runs the 2 MB
    # loader; mshvsf_ap8_final3 is mkap8.py's output as it is).  The 1.1 dual images (mshb/dual.py) are not built any more.
    times["seal"] = T.seal_time; times["disc"] -= T.seal_time
    variant = "8mb" if (arcade or ap8) else "2mb"
    info.update(overlay=ov, name=name or output_name(bool(arcade), ver, ap8) + pops_suffix(pops), blobs=T.cache_events, variant=variant,
                pops=bool(pops))
    info.setdefault("arcade_set", None)
    return info
