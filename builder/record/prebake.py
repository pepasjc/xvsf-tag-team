"""Pre-bake step: the release images the page assembles from data (recipes.json "prebaked": the 2 MB images, and the
8 MB images keyed to their arcade set) -> builder/data/prebaked/<game>_<image>/ (builder/xvb/prebaked.py).

Made again only when the release SHA-1 in recipes.json or the format changed (or with --force): the image is built
with the builder's command line (no compiler reachable, the verify step's work folder work/record/<game>_<image>/work,
so its caches are warm), checked against the release SHA-1, encoded against the original disc, decoded again and
compared, and the image file deleted.
"""
import os, shutil, time
from common import WORK, images, recipes, run_cli, disc, arcade_zips

def rows():
    want = recipes().get("prebaked", [])
    return [r for g, i in (x.split("/") for x in want) for r in images(g) if r["image"] == i]


def stale():
    from xvb import prebaked as PB
    out = []
    for r in rows():
        ix = PB.index(r["game"], r["image"])
        if not ix or ix.get("format") != PB.FORMAT or ix.get("sha1") != r["sha1"]: out.append("%s/%s" % (r["game"], r["image"]))
    return out


def _corpus(path):
    from xvb import cdrom, gameref
    D = cdrom.Disc(path)
    files = {full.split(";")[0].lstrip("/"): D.read(lba, size) for full, lba, size in D.walk()}
    exe = [n for n in files if n.upper().startswith(("SLUS", "SCUS"))]
    return gameref.Corpus(files, first=exe, cache_all=True)


def page_flags(game, image):
    """the flags the page sends for this image (patcher/make.py release_flags; MvC: none)"""
    if game == "xvsf":
        from xvb import pipeline as X; return X.tool_flags(image == "8mb")
    if game == "mshvsf":
        from mshb import pipeline as M; return M.tool_flags(ap8=image == "8mb")
    return []


def output_name(game, image):
    """the page's file name for the image (8 MB: with the arcade set)"""
    if game == "xvsf":
        from xvb import pipeline as X; return X.output_name(image == "8mb")
    if game == "mshvsf":
        from mshb import pipeline as M
        return M.output_name(image == "8mb", M.version_text(flags=page_flags(game, image)), image == "8mb")
    from mvcb import pipeline as V; return V.output_name(image)


def known_set(game, sha1):
    """the arcade set name known.json gives the release image (what the page's expected() looks up)"""
    import json
    from common import REPO
    p = {"xvsf": "builder/data/known.json", "mshvsf": "builder/data/mshvsf/known.json", "mvc": "builder/data/mvc/known.json"}[game]
    for e in json.load(open(os.path.join(REPO, p))).get("expected", []):
        if e.get("sha1") == sha1: return e.get("arcade_set")
    return None


def one(r, log, force=False):
    from xvb import prebaked as PB
    from verify import nogcc_env
    g, i = r["game"], r["image"]
    ix = PB.index(g, i)
    if not force and ix and ix.get("format") == PB.FORMAT and ix.get("sha1") == r["sha1"]:
        log.say("  prebake %s/%s: current" % (g, i)); return dict(id="prebake:%s/%s" % (g, i), status="PASS", sha1=r["sha1"], why="current")
    w = os.path.join(WORK, "%s_%s" % (g, i)); out = os.path.join(w, "prebake_out")
    t = time.time()
    zips = arcade_zips(r["arcade"]) if r.get("arcade") else []
    if r.get("arcade") and not zips:
        return dict(id="prebake:%s/%s" % (g, i), status="SKIP", why="needs the arcade set %s (local_paths ARCADE_DIR)" % r["arcade"])
    res = run_cli(g, list(r["args"]) + (["--arcade"] + zips if zips else []), os.path.join(w, "work"), out, env=nogcc_env(), jobs=4, log=log)
    if res["sha1"] != r["sha1"]:
        shutil.rmtree(out, ignore_errors=True)
        return dict(id="prebake:%s/%s" % (g, i), status="FAIL", sha1=res["sha1"], why="the builder made %s, not the release %s" % (res["sha1"], r["sha1"]), tail=res.get("tail"))
    img = os.path.join(out, "img.bin")
    corpus = _corpus(disc(g))
    runs, payload, nout = PB.encode(img, disc(g), corpus, log.say)
    meta = dict(game=g, image=i, variant="8mb" if i.startswith("8mb") else "2mb", flags=page_flags(g, i), sha1=r["sha1"],
                size=nout * PB.SECTOR, sectors=nout, name=output_name(g, i), ref=r.get("ref"))
    key = None
    if zips:                                              # content made from the ROM: keyed to it
        meta.update(arcade=PB.key_spec(zips), arcade_set=known_set(g, r["sha1"])); key = PB.arcade_key(meta["arcade"], zips)
    PB.save(g, i, meta, runs, payload, corpus, log.say, key=key)
    ov, _ = PB.build(g, i, disc(g), log=log.say, arcade=zips)     # decode again: the same image
    sha = ov.sha1(); ov.src.close()
    shutil.rmtree(out, ignore_errors=True)
    ok = sha == r["sha1"]
    log.say("  prebake %s/%s: %s, %.0f s" % (g, i, "decoded image = release" if ok else "*** decoded image %s != %s" % (sha, r["sha1"]), time.time() - t))
    if not ok: shutil.rmtree(PB.folder(g, i), ignore_errors=True)
    return dict(id="prebake:%s/%s" % (g, i), status="PASS" if ok else "FAIL", sha1=sha, secs=round(time.time() - t, 1))
