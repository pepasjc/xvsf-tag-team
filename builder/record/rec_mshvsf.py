"""MSHvSF record step.

  nori     builder/data/mshvsf/nori_en.json (the English Norimaro frames, baked from the arcade set): made again only
           when it is missing or games/mshvsf/tools/gameplay/norijp.py changed since (its SHA-1 is stored in the file);
           mshvsf and mshvsfu must give the same frames
  record   record-mode builds (the tools compile our code; results baked into builder/data/mshvsf/blobs) of the two
           release images and of the 8 MB loader without an arcade set (--ram8), in parallel (one process, tool root,
           work folder and manifest copy each; the copies merged afterwards), then the tool files are frozen into builder/data/mshvsf/tools.  Skipped when pipeline.stale_sources() is
           empty (the SHA-1 of every source at bake time; --force: always).  The --ram8 image's SHA-1 goes to known.json
           (the verify step must reproduce it without a compiler).
Holds games/mshvsf/work/mktag.lock while the tools' sources are read (the game's own build scripts take it too).
"""
import contextlib, hashlib, json, os, time
from common import REPO, WORK, images, arcade_zips, disc, recipes

LOCK = os.path.join(REPO, "games", "mshvsf", "work", "mktag.lock")
NORIJP = os.path.join(REPO, "games", "mshvsf", "tools", "gameplay", "norijp.py")


@contextlib.contextmanager
def lock():
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    t0 = time.time()
    while True:
        try: os.mkdir(LOCK); break
        except FileExistsError:
            if time.time() - t0 > 3600: raise SystemExit("games/mshvsf/work/mktag.lock held for an hour")
            time.sleep(5)
    try: yield
    finally: os.rmdir(LOCK)


def _norijp_sha():
    return hashlib.sha1(open(NORIJP, "rb").read().replace(b"\r\n", b"\n")).hexdigest()


def nori(log, force=False):
    from mshb import pipeline as P
    if os.path.exists(P.NORI_FILE) and not force:
        d = json.load(open(P.NORI_FILE))
        if d.get("tool_sha1") in (None, _norijp_sha()):
            log.say("mshvsf: nori_en.json current: kept"); return
    import sys
    G = os.path.join(REPO, "games", "mshvsf")
    sys.path[:0] = [os.path.join(G, "tools", "gameplay"), os.path.join(G, "tools", "ap"), os.path.join(REPO, "tools", "ap"),
                    os.path.join(REPO, "tools"), os.path.join(REPO, "common", "dsp")]
    import norijp
    from xvb import cdrom
    d = cdrom.Disc(disc("mshvsf")); stock = next(d.read(l, s) for n, l, s in d.walk() if n.split("/")[-1].startswith("SP_PL11.DSP"))
    a1, a2 = arcade_zips("mshvsf"), arcade_zips("mshvsfu")
    if not a1: raise SystemExit("mshvsf nori: needs the arcade set mshvsf (local_paths ARCADE_DIR)")
    e1 = norijp.english(a1, stock, log=log.say)
    if a2:
        e2 = norijp.english(a2, stock, log=log.say)
        assert (e1.tiles, e1.groups, e1.newoff) == (e2.tiles, e2.groups, e2.newoff), "mshvsf / mshvsfu frames differ"
    s = P.nori_save(e1, tool_sha1=_norijp_sha())
    log.say("mshvsf: nori_en.json made: %d tiles, sha1 %s" % (len(e1.tiles), s))


def stale():
    """sources changed since the record.  The tools' object folders (games/mshvsf/tools/**/objtv*/, git-ignored) are
    build outputs every MSHvSF build rewrites with its own image's defines: not sources (else every verify makes
    MSHvSF stale)"""
    from mshb import pipeline as P
    return [k for k in P.stale_sources() if "/objtv" not in k]


def one(image, aset, args, jobs, man_out, res_out):
    """one record-mode build in this process (own tool root and work folder: WORK/mshvsf_<image>), manifest to man_out"""
    from mshb import pipeline as P
    os.environ["BUILDER_MANIFEST_OUT"] = man_out
    pops, ram8 = "--pops" in args, "--ram8" in args
    arcade = arcade_zips(aset) if aset else []
    if aset and not arcade: raise SystemExit("mshvsf record: %s needs the arcade set %s (local_paths ARCADE_DIR)" % (image, aset))
    flags = P.tool_flags(ap8=ram8 or bool(aset))
    base = os.path.join(WORK, "mshvsf_%s" % image)
    root = os.path.join(base, "record_root"); P.make_root(root, True)
    lines = []; t = time.time()
    try:
        info = P.run(disc("mshvsf"), os.path.join(base, "work"), root=root, arcade=arcade, flags=flags, jobs=jobs, log=lines.append,
                     record=True, ap8=ram8, pops=pops)
        res = dict(sha1=info["overlay"].sha1(), size=info["overlay"].nsec * 2352, flags=sorted(flags), times=info.get("times", {}))
    except BaseException as ex:
        res = dict(sha1=None, why="%s: %s" % (type(ex).__name__, ex), tail="\n".join(map(str, lines[-30:])))
    res["secs"] = round(time.time() - t, 1)
    json.dump(res, open(res_out, "w"), indent=1)


def record(log, force=False, jobs=3):
    """the four record builds run in parallel, each a process of its own (the tools keep module state) with its own
    tool root, work folder and manifest copy (BUILDER_MANIFEST_OUT); the copies are merged into the manifest afterwards"""
    import subprocess, sys
    from common import parallel, merge_manifests
    from mshb import pipeline as P
    with log.step("mshvsf nori", game="mshvsf", kind="record"): nori(log)
    st = stale()
    if not (st or force):
        log.say("mshvsf: blobs current (no source changed): record skipped"); return []
    log.say("mshvsf: %s" % ("forced" if not st else "%d sources changed since the bake, e.g. %s" % (len(st), ", ".join(st[:5]))))
    todo = [(r["image"], r["arcade"], r["args"], r["sha1"]) for r in images("mshvsf")] + [("8mb_noarc", None, ["--ram8"], None)]

    def job(image, aset, args, want):
        base = os.path.join(WORK, "mshvsf_%s" % image); os.makedirs(base, exist_ok=True)
        mo, ro = os.path.join(base, "manifest.json"), os.path.join(base, "record_result.json")
        for f in (mo, ro):
            if os.path.exists(f): os.remove(f)
        with log.step("mshvsf record %s" % image, game="mshvsf", kind="record"):
            code = "import sys; sys.path[:0]=%r; import rec_mshvsf as R; R.one(%r, %r, %r, %d, %r, %r)" % (
                [os.path.dirname(os.path.abspath(__file__)), os.path.join(REPO, "builder"), os.path.join(REPO, "tools")],
                image, aset, list(args), jobs, mo, ro)
            r = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True)
        res = json.load(open(ro)) if os.path.exists(ro) else dict(sha1=None, why="exit %d" % r.returncode, tail=r.stdout[-1500:] + r.stderr[-2500:])
        sha = res.get("sha1")
        res.update(id="mshvsf/" + image, expected=want, manifest=mo, status="PASS" if sha and (want is None or sha == want) else "FAIL")
        log.say("  mshvsf record %-10s %s %5.0f s %s" % (image, sha, res.get("secs", 0),
                "" if want is None or not sha else "= release" if sha == want else "*** != %s" % want))
        if res["status"] == "FAIL": log.say("  *** %s\n%s" % (res.get("why", ""), res.get("tail", "")))
        return res
    with lock():
        with log.step("mshvsf record: %d builds in parallel" % len(todo), game="mshvsf", kind="record"):
            out = parallel([lambda t=t: job(*t) for t in todo], len(todo))
        out = [x if not isinstance(x, BaseException) else dict(id="mshvsf/record", status="FAIL", why=str(x)) for x in out]
        if any(x["status"] != "PASS" for x in out):                    # nothing merged or frozen from a failed bake
            from common import mark_unrecorded
            mark_unrecorded(os.path.join(P.BLOBS, "manifest.json"), log); return out
        merge_manifests(os.path.join(P.BLOBS, "manifest.json"), [x["manifest"] for x in out], log)
        r8 = next(x for x in out if x["id"] == "mshvsf/8mb_noarc")      # the fallback's reference: this record-mode image
        kn = P.known(); kf = r8["flags"]
        kn["expected"] = [x for x in kn["expected"] if not (x["variant"] == "8mb" and not x.get("arcade_set") and sorted(x.get("flags") or []) == kf)]
        kn["expected"].append(dict(variant="8mb", arcade_set=None, flags=kf, sha1=r8["sha1"], size=r8["size"], config="8mb_loader",
                                   sprites="encoded", release=recipes()["release"]["mshvsf"],
                                   what="8 MB loader without an arcade set (voices from the disc, no restored frames)"))
        json.dump(kn, open(os.path.join(P.DATA, "known.json"), "w"), indent=1)
        P.snapshot(); log.say("mshvsf: tool files frozen in builder/data/mshvsf/tools")
    return out
