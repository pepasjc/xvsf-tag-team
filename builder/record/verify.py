"""Build every release image through the builder (no compiler reachable) and compare it with the release SHA-1s.

    uv run python builder/record/record.py --steps verify [--game G] [--parallel N] [--page] [--legacy]

Jobs (each in its own work folder work/record/<game>_<image>/ and output folder, so jobs never share files; the builder
data folders are only read):
  release    the 9 images of recipes.json; the 8 MB ones with the arcade set (local_paths ARCADE_DIR), skipped without it
  noarc      without an arcade set: MSHvSF --ram8 (the 8 MB loader; its SHA-1 from known.json); XvSF / MvC have no
             8 MB image without the set (checked: their command lines refuse --ram8)
  legacy     (--legacy) XvSF 1.0.1 (--tool-flag=--nospeed) and 1.1 (--tool-flag=--nosound): their known.json entries
  page       (--page) one image per game through the patcher page's path under Node (recipes.json "page"; needs node,
             local_paths PYODIDE_DIR and patcher/xvsf_bundle.zip, made here with patcher/make.py --bundle-only)
The work folders are kept: the builders' caches (sprite tiers, sound levels, arcade content, MvC derive) make the next
run of an unchanged image fast.
"""
import json, os, re, shutil, subprocess, time
from common import REPO, WORK, images, recipes, arcade_zips, run_cli, nogcc_env, parallel, cfg, disc, PY


def known_sha(game, variant, arcade_set, flags=None):
    import importlib
    P = importlib.import_module({"xvsf": "xvb.pipeline", "mshvsf": "mshb.pipeline", "mvc": "mvcb.pipeline"}[game])
    for e in P.known()["expected"]:
        if e["variant"] == variant and (e.get("arcade_set") or None) == (arcade_set or None) and (flags is None or sorted(e.get("flags") or []) == sorted(flags)):
            return e["sha1"]
    return None


def drop_out(w):
    """the verified image stays in <work>/record/<game>_<image>/out (0.4-0.7 GB each): the release process copies it (PSIO,
    MiSTer, VCDs) instead of building it again (owner, 2026-12-09).  RECORD_DROP_IMAGES=1 deletes it after hashing."""
    if os.environ.get("RECORD_DROP_IMAGES") == "1":
        shutil.rmtree(os.path.join(w, "out"), ignore_errors=True)


def jobs(game, log, legacy=False, page=False, jobs_per=4):
    """-> [(id, callable -> result dict)]"""
    env = nogcc_env()
    out = []
    for r in images(game):
        args = list(r["args"])
        jid = "%s/%s" % (r["game"], r["image"])
        if r["arcade"]:
            zs = arcade_zips(r["arcade"])
            if not zs:
                out.append((jid, lambda jid=jid, r=r: dict(id=jid, status="SKIP", why="no arcade set %s (local_paths ARCADE_DIR)" % r["arcade"]))); continue
            args += ["--arcade"] + zs

        def one(r=r, args=args, jid=jid):
            w = os.path.join(WORK, "%s_%s" % (r["game"], r["image"]))
            res = run_cli(r["game"], args, os.path.join(w, "work"), os.path.join(w, "out"), env=env, jobs=jobs_per, log=log)
            drop_out(w)
            res.update(id=jid, expected=r["sha1"], ref=r["ref"], status="PASS" if res["sha1"] == r["sha1"] else "FAIL")
            return res
        out.append((jid, one))
    if game in (None, "all", "mshvsf"):
        def ram8():
            from mshb import pipeline as M
            w = os.path.join(WORK, "mshvsf_8mb_noarc")
            res = run_cli("mshvsf", ["--ram8"], os.path.join(w, "work"), os.path.join(w, "out"), env=env, jobs=jobs_per, log=log)
            drop_out(w)
            exp = known_sha("mshvsf", "8mb", None, M.tool_flags(ap8=True))
            res.update(id="mshvsf/8mb_noarc", expected=exp, status="PASS" if exp and res["sha1"] == exp else "FAIL")
            if not exp: res["why"] = "no --ram8 entry in builder/data/mshvsf/known.json"
            return res
        out.append(("mshvsf/8mb_noarc", ram8))
    for g in ("xvsf", "mvc"):
        if game in (None, "all", g):
            def refuse(g=g):
                from common import CLI
                r = subprocess.run([PY, CLI[g], "--disc", disc(g), "--out", os.path.join(WORK, "refuse"), "--ram8"], capture_output=True, text=True, cwd=REPO)
                return dict(id="%s/8mb_noarc" % g, status="PASS" if r.returncode != 0 else "FAIL",
                            why="no 8 MB image without the arcade set (the command line refuses --ram8)")
            out.append(("%s/8mb_noarc" % g, refuse))
    if legacy and game in (None, "all", "xvsf"):
        for flag, rel in (("--nospeed", "1.0.1"), ("--nosound", "1.1")):
            def leg(flag=flag, rel=rel):
                w = os.path.join(WORK, "xvsf_legacy" + flag[2:])
                res = run_cli("xvsf", ["--tool-flag=" + flag], os.path.join(w, "work"), os.path.join(w, "out"), env=env, jobs=jobs_per, log=log)
                drop_out(w)
                ok = "OK - identical" in res.get("tail", "") or res["rc"] == 0
                res.update(id="xvsf/legacy_" + rel, status="PASS" if res["rc"] == 0 else "FAIL")
                return res
            out.append(("xvsf/legacy" + flag, leg))
    if page:
        for p in recipes()["page"]:
            if game not in (None, "all", p["game"]): continue
            r = next(x for x in images(p["game"]) if x["image"] == p["image"])
            out.append(("page:%s/%s" % (p["game"], p["image"]), lambda p=p, r=r: page_build(p, r, log)))
    return out


def ensure_bundle(log):
    b = os.path.join(REPO, "patcher", "xvsf_bundle.zip")
    t = time.time()
    subprocess.run([PY, os.path.join(REPO, "patcher", "make.py"), "--bundle-only"], check=True, capture_output=True, cwd=REPO)
    log.say("  patcher bundle made (%.0f s)" % (time.time() - t))
    return b


def page_build(p, r, log):
    """the page's build path under Node (Pyodide + the page's JavaScript kernels + the page's bundle)"""
    pyo = cfg("PYODIDE_DIR", "")
    node = shutil.which("node")
    jid = "page:%s/%s" % (p["game"], p["image"])
    if not (pyo and os.path.isdir(pyo) and node):
        return dict(id=jid, status="SKIP", why="needs node and local_paths PYODIDE_DIR (npm pyodide@0.25.1)")
    env = dict(os.environ, PYODIDE_DIR=pyo, FULL="1")          # (2026-12-08) as the page: the full build, no pre-baked data,
    if os.environ.get("XVK_BACKEND", "c") == "c": env["CK"] = "1"   # with the C kernels (WebAssembly)
    if "--pops" in r["args"]: env["POPS"] = "1"
    zs = []
    if r.get("arcade"):                                 # the 8 MB image: the arcade set as the page gets it (the harness adds
        from common import arcade_zips                  #  the 8 MB release flags when a set is given)
        zs = [os.path.realpath(z) for z in arcade_zips(r["arcade"])]
        if not zs: return dict(id=jid, status="SKIP", why="needs the arcade set %s (local_paths ARCADE_DIR)" % r["arcade"])
    t = time.time()
    rr = subprocess.run([node, "--max-old-space-size=8192", os.path.join(REPO, *p["harness"].split("/")), os.path.realpath(disc(p["game"]))] + zs,   # (real path: Node cannot mount through a junction)
                        capture_output=True, text=True, env=env, cwd=REPO)
    secs = time.time() - t
    hashes = re.findall(r"\b[0-9a-f]{40}\b", rr.stdout.split("identify:")[-1].split("\n", 1)[-1])
    ok = r["sha1"] in hashes
    log.say("  %s  %s  %5.0f s" % (jid, "= " + r["ref"] if ok else "*** no %s in the output" % r["sha1"], secs))
    return dict(id=jid, status="PASS" if ok else "FAIL", secs=round(secs, 1), expected=r["sha1"], sha1=r["sha1"] if ok else (hashes[-1] if hashes else None),
                tail="" if ok else (rr.stdout[-1500:] + rr.stderr[-1500:]))


def verify(game, log, parallel_n=3, legacy=False, page=False, bundle=True):
    """-> list of result dicts (status PASS / FAIL / SKIP)"""
    if page and bundle and any(p["game"] in (game, "all") or game in (None, "all") for p in recipes()["page"]):
        with log.step("page bundle"): ensure_bundle(log)
    js = jobs(game, log, legacy, page)
    with log.step("verify %s: %d jobs (%d in parallel)" % (game or "all", len(js), parallel_n), game=game, kind="verify"):
        res = parallel([f for i, f in js], parallel_n)
    out = []
    for (jid, f), r in zip(js, res):
        if isinstance(r, BaseException): r = dict(id=jid, status="FAIL", why="%s: %s" % (type(r).__name__, r))
        out.append(r)
        log.say("  %-22s %-4s %s %s" % (jid, r["status"], r.get("sha1") or "", r.get("why", "")))
        if r["status"] == "FAIL" and r.get("tail"): log.say("    " + r["tail"].replace("\n", "\n    "))
    return out


def page_only(games, log, parallel_n=3, page8=False):
    """the page's path for the games' recipes.json "page" rows, with a fresh bundle; page8: also each game's 8 MB image
    (with its arcade set) through the same harness"""
    with log.step("page bundle"): ensure_bundle(log)
    js = []
    for p0 in recipes()["page"]:
        if p0["game"] not in games: continue
        for p in [p0] + ([dict(p0, image="8mb")] if page8 and p0["image"] != "8mb" else []):
            r = next(x for x in images(p["game"]) if x["image"] == p["image"])
            js.append(("page:%s/%s" % (p["game"], p["image"]), lambda p=p, r=r: page_build(p, r, log)))
    with log.step("page builds: %d (%d in parallel)" % (len(js), parallel_n), kind="verify"):
        res = parallel([f for i, f in js], parallel_n)
    out = []
    for (jid, f), r in zip(js, res):
        if isinstance(r, BaseException): r = dict(id=jid, status="FAIL", why="%s: %s" % (type(r).__name__, r))
        out.append(r); log.say("  %-22s %-4s %s %s" % (jid, r["status"], r.get("sha1") or "", r.get("why", "")))
    return out
