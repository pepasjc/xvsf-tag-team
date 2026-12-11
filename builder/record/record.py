#!/usr/bin/env python3
"""One command for the builder's release work: record what changed, build every release image through the builder,
compare, write the reference hashes.  docs/RELEASE_CHECKLIST.md.

    uv run python builder/record/record.py                       # --game all --steps record,verify,known,scan
    uv run python builder/record/record.py --game mvc --steps verify
    uv run python builder/record/record.py --steps verify --page --legacy      # + the page path, + XvSF 1.0.1 / 1.1

Steps
  record   per game (rec_xvsf.py, rec_mshvsf.py, rec_mvc.py): only when its sources changed since the last record
           (--force: always).  The three games run in parallel, each in its own process (their tools set environment
           variables); within a game the record builds run one after the other (one manifest / toolchain record).
  verify   (verify.py) every release image built with the builder's command line, no compiler reachable, compared
           with recipes.json; + the no-arcade-set cases; --page: one image per game through the page's path (Node).
           Jobs run in parallel (--parallel N, default 3), each in its own work folder.
           A game whose verify fails because a piece of code is not prebaked is recorded (forced) and verified again.
  known    the verified SHA-1s -> builder/data/*/known.json (release entries; the earlier releases' entries -> "previous")
  scan     Option A scan (optA_scan.py): no stored byte string of builder/data holds game words (named exceptions:
           optA_scan.ACCEPTED)
With every game: the page builds and the scan start as soon as all record steps are over, beside the verify builds.
Everything is logged with times: work/record/<time>/record.log and timings.json (one row per step and build).
Run it under the build lock (C:\\playground\\xvsf-build.lock on the development machine) when other builds share the
machine; the jobs themselves never share files (work/record/<game>_<image>/).
"""
import argparse, json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import REPO, WORK, GAMES, Log, PY, parallel     # noqa: E402

REC = {"xvsf": "rec_xvsf", "mshvsf": "rec_mshvsf", "mvc": "rec_mvc"}


def forced(a, g):
    return a.force == "all" or g in a.force.split(",")


def record_game(game, log, force):
    import importlib
    m = importlib.import_module(REC[game])
    return m.record(log, force=force)


def record_proc(g, log, force):
    """one game's record step in its own process (python record.py --game G --steps record): the tools set
    environment variables (POPS_FORCE ...), so the games cannot share a process"""
    folder = os.path.join(log.folder, "record_" + g); t = time.time()
    cmd = [PY, os.path.abspath(__file__), "--game", g, "--steps", "record", "--log-dir", folder, "--child"] + (["--force"] if force else [])
    rc = subprocess.call(cmd, cwd=REPO, stdout=open(os.path.join(log.folder, "record_%s.out" % g), "w"), stderr=subprocess.STDOUT)
    tj = os.path.join(folder, "timings.json")
    for s in (json.load(open(tj))["steps"] if os.path.exists(tj) else []):
        s["start"] = round(s["start"] + t - log.t0, 1); s["end"] = round(s["end"] + t - log.t0, 1); log.steps.append(s)
    rj = os.path.join(folder, "result.json")
    log.say("record %s: exit %d, %.0f s" % (g, rc, time.time() - t))
    return json.load(open(rj)) if os.path.exists(rj) else [dict(id=g + "/record", status="FAIL", why="exit %d: see %s" % (rc, os.path.join(log.folder, "record_%s.out" % g)))]


def scan_key(g):
    """SHA-1 of everything the Option A scan of game g reads but the disc (fixed: the known dump): its builder data
    and the scan code.  Same key: the last clean result stands (work/record/scan/<game>.json)"""
    import hashlib
    D = os.path.join(REPO, "builder", "data")
    roots = {"xvsf": [os.path.join(D, "blobs")], "mshvsf": [os.path.join(D, "mshvsf")], "mvc": [os.path.join(D, "mvc")]}[g]
    h = hashlib.sha1()
    for f in [os.path.join(HERE, "optA_scan.py"), os.path.join(REPO, "builder", "xvb", "gameref.py")]:
        h.update(open(f, "rb").read())
    for r in roots:
        for d, sub, fs in os.walk(r):
            sub[:] = sorted(x for x in sub if x not in (".git", "__pycache__", "node_modules", "work"))
            for f in sorted(fs):
                p = os.path.join(d, f); h.update(os.path.relpath(p, r).encode() + b"\0"); h.update(open(p, "rb").read())
    return h.hexdigest()


def scan(games, log):
    """Option A scan of each game's builder data, the games in parallel -> True when clean.  A game whose inputs did
    not change since its last clean scan (scan_key) is not scanned again"""
    cache = os.path.join(WORK, "scan"); os.makedirs(cache, exist_ok=True)

    def one(g):
        key = scan_key(g); cf = os.path.join(cache, g + ".json")
        old = json.load(open(cf)) if os.path.exists(cf) else {}
        if old.get("key") == key and old.get("ok"):
            return g, True, "(inputs unchanged since the clean scan of %s: not scanned again)" % old.get("when", "?")
        t = time.time()
        r = subprocess.run([PY, os.path.join(HERE, "optA_scan.py"), "--game", g], capture_output=True, text=True, cwd=REPO)
        ok = r.returncode == 0
        if ok: json.dump(dict(key=key, ok=True, when=time.strftime("%Y-%m-%d %H:%M"), secs=round(time.time() - t)), open(cf, "w"))
        return g, ok, r.stdout.strip() + "\n(%.0f s)" % (time.time() - t)
    ok = True
    with log.step("Option A scan"):
        for res in parallel([lambda g=g: one(g) for g in games], len(games)):
            if isinstance(res, BaseException): ok = False; log.say("  *** scan: %s: %s" % (type(res).__name__, res)); continue
            g, good, out = res
            log.say("  %s: %s" % (g, out.replace("\n", "\n    ")))
            if not good: ok = False; log.say("  *** game words in builder data (%s)" % g)
    return ok


def prebake_step(games, log, a):
    """the pre-baked page images (prebake.py) of these games that are not current, in parallel"""
    import prebake
    rows = [r for r in prebake.rows() if r["game"] in games]
    with log.step("prebake: %d images" % len(rows), kind="record"):
        res = parallel([lambda r=r: prebake.one(r, log, forced(a, r["game"]) and "record" in a.steps) for r in rows], len(rows) or 1)
    return [r if not isinstance(r, BaseException) else dict(id="prebake", status="FAIL", why="%s: %s" % (type(r).__name__, r)) for r in res]


def pipelines(games, log, a):
    """per game, in parallel: record (if anything changed) -> verify of that game's images.  A game that needed no
    record starts verifying at once; the slow MvC record does not hold up the other games' builds.  Once every game's
    record step is over (the bundle and the scan need all the recorded data), the page builds (--page) and the scan
    (steps "scan") start too, beside the verify builds still running.  -> ({game: (record, verify)}, scan ok or None)"""
    import threading, verify
    out = {}; recorded = threading.Semaphore(0); scan_ok = [None]

    def lane(g):
        try: rec = record_proc(g, log, forced(a, g)) if "record" in a.steps else []
        finally: recorded.release()
        if any(r["status"] == "FAIL" for r in rec):
            log.say("record %s failed: its verify is skipped" % g); out[g] = (rec, []); return
        ver = verify.verify(g, log, a.lane_parallel, a.legacy, False) if "verify" in a.steps else []
        out[g] = (rec, ver)

    def after_records():
        for g in games: recorded.acquire()
        if "prebake" in a.steps: out["prebake"] = prebake_step(games, log, a)     # (before the bundle and the scan)
        side = []
        if "scan" in a.steps: side.append(threading.Thread(target=lambda: scan_ok.__setitem__(0, scan(games, log))))
        for t in side: t.start()
        if a.page and "verify" in a.steps:                 # the page's path (a fresh bundle: it carries the new data)
            out["page"] = verify.page_only(games, log, a.parallel, a.page8)
        for t in side: t.join()
    th = [threading.Thread(target=lane, args=(g,)) for g in games] + [threading.Thread(target=after_records)]
    for t in th: t.start()
    for t in th: t.join()
    pg = out.pop("page", []) + out.pop("prebake", [])
    for g in games: out[g] = (out[g][0], out[g][1] + [r for r in pg if r["id"].split(":", 1)[-1].startswith("%s/" % g)])
    return out, scan_ok[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="all", choices=("all",) + GAMES)
    ap.add_argument("--steps", default="record,verify,known,scan")      # (2026-12-08) no prebake: the page builds every image itself
    ap.add_argument("--force", nargs="?", const="all", default="", metavar="GAMES",
                    help="record even when nothing changed: every game, or the games listed (--force xvsf,mshvsf)")
    ap.add_argument("--parallel", type=int, default=3, help="verify jobs at a time, one game (default %(default)s)")
    ap.add_argument("--lane-parallel", type=int, default=2, help="verify jobs at a time per game when the games run in parallel (default %(default)s)")
    ap.add_argument("--page", action="store_true", help="verify: also one image per game through the page's path (Node)")
    ap.add_argument("--page8", action="store_true", help="with --page: also each game's 8 MB image (with its arcade set) through the page's path "
                    "(slow: not part of the warm run)")
    ap.add_argument("--legacy", action="store_true", help="verify: also XvSF 1.0.1 / 1.1")
    ap.add_argument("--json", help="write the verify results here")
    ap.add_argument("--log-dir", help="log folder (default work/record/<time>)")
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    steps = a.steps.split(",")
    games = GAMES if a.game == "all" else (a.game,)
    log = Log(a.log_dir or os.path.join(WORK, time.strftime("%Y%m%d_%H%M%S")))
    log.say("record.py --game %s --steps %s (log %s)" % (a.game, a.steps, log.folder))
    if a.child or len(games) == 1:                       # the record builds in this process: with the C kernels (ccli.py)
        import ccli
        w = ccli.install(games[0])
        if w: log.say("C kernels: " + w)
    ok = True; results = []; ver = []
    if len(games) > 1 and not a.child and ("record" in steps or "verify" in steps):
        a.steps = steps
        with log.step("record + verify, games in parallel"):
            res, scanned = pipelines(games, log, a)
            for g, (rec, v) in res.items(): results += rec; ver += v
        if scanned is not None:
            ok = ok and scanned; steps = [x for x in steps if x != "scan"]
        for r in results + ver:
            if r["status"] == "FAIL": ok = False; log.say("  *** %s %s %s" % (r["id"], r.get("sha1"), r.get("why", "")))
        if a.json: json.dump(ver, open(a.json, "w"), indent=1)
        json.dump(ver, open(os.path.join(log.folder, "verify.json"), "w"), indent=1)
        steps = [x for x in steps if x not in ("record", "verify")]
    if "record" in steps:
        if a.child or len(games) == 1:                         # one game in this process
            with log.step("record " + games[0]):
                try: r = record_game(games[0], log, forced(a, games[0]))
                except SystemExit as ex: r = [dict(id=games[0] + "/record", status="FAIL", why=str(ex))]
            json.dump(r, open(os.path.join(log.folder, "result.json"), "w"), indent=1)
            results += r
        bad = [r for r in results if r["status"] == "FAIL"]
        for r in bad: log.say("  *** record %s: %s %s" % (r["id"], r.get("sha1"), r.get("why", "")))
        if bad: ok = False
    if "verify" in steps:
        import verify
        ver = verify.verify(None if a.game == "all" else a.game, log, a.parallel, a.legacy, a.page)
        notbaked = sorted({r["id"].split("/")[0] for r in ver if r["status"] == "FAIL" and "not prebaked" in (r.get("tail") or "")})
        if notbaked and "record" in steps:
            log.say("not prebaked in %s: recording them (forced) and verifying again" % ", ".join(notbaked))
            for g in notbaked:
                with log.step("record %s (forced)" % g): record_game(g, log, True)
                again = verify.verify(g, log, a.parallel, a.legacy, a.page)
                ver = [r for r in ver if not r["id"].startswith(g + "/") and not r["id"].startswith("page:" + g)] + again
        if a.json: json.dump(ver, open(a.json, "w"), indent=1)
        json.dump(ver, open(os.path.join(log.folder, "verify.json"), "w"), indent=1)
        if any(r["status"] == "FAIL" for r in ver): ok = False
    if "prebake" in steps and len(games) == 1 and not a.child:
        pb = prebake_step(games, log, a); ver += pb
        if any(r["status"] == "FAIL" for r in pb): ok = False
    if "known" in steps and ver:
        import known
        with log.step("known.json"): known.write(ver, log)
    if "scan" in steps:
        ok = scan(games, log) and ok
    tot = time.time() - log.t0
    log.say("RESULT %s  total %.0f s (%.1f min)" % ("OK" if ok else "FAILED", tot, tot / 60))
    for s in log.steps: log.say("  %-55s %7.1f s" % (s["step"], s["seconds"]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
