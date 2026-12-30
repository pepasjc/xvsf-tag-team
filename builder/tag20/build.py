"""Builds the 2.0 image of a game from the user's disc and arcade set (command line; the page does the same with its own
workers, patcher/src/app.js).

    verify   the disc by SHA-1, the arcade set by the CRCs of its ROMs (data/tag20/known.json)
    root     the tool files of builder/data/tag20 in <work>/<game>_<region>; words of the game in their text come from the disc
    steps    tools/recipe20.py, each as soon as the steps it needs are done, on --jobs processes
    image    the disc with the changed sectors -> SHA-1, compared with the recorded one
"""
import hashlib
import json
import multiprocessing
import os
import pickle
import shutil
import struct
import sys
import time
import traceback
import zipfile

from tag20 import engine, kernels
from tag20.engine import BuildError, DATA, REPO
from xvb import cdrom


def data(name, default=None, base=None):
    p = os.path.join(base or DATA, name)
    if not os.path.isfile(p): return default
    with open(p, encoding="utf-8") as f: return json.load(f)


def known(): return data("known.json", dict(images=[], discs=[]))


# ---------------------------------------------------------------- the inputs
def sha1_file(path, progress=None):
    h = hashlib.sha1(); n = 0; size = os.path.getsize(path)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b); n += len(b)
            if progress: progress(n / size)
    return h.hexdigest(), size


def by_name():
    """boot file of a disc -> (game, region)"""
    return {e["exe"]: (g, r) for g, rs in engine.recipe().REGIONS.items() for r, e in rs.items()}


def identify(path, progress=None):
    """-> dict(status, game, region, title, serial, sha1, message).  status: ok, notready (a disc whose image is not recorded),
    patched, baddump, other (a disc of another game or region), notimage"""
    R = engine.recipe()
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f: head = f.read(16)
        if size % cdrom.SECTOR or head[:12] != b"\0" + b"\xff" * 10 + b"\0": raise ValueError
        files = {n: (l, s) for n, l, s in cdrom.Disc(path).walk()}
    except Exception:
        return dict(status="notimage", message="This file is not a raw PlayStation disc image (.bin with 2352 bytes per sector).")
    hit = [(e, gr) for e, gr in by_name().items() if e in files]
    if not hit:
        return dict(status="other", message="This disc is not one of the discs the patcher knows.")
    game, region = hit[0][1]; e = R.REGIONS[game][region]
    out = dict(game=game, region=region, title=e["title"], serial=e["serial"], size=size)
    if e["size"] and size != e["size"]:
        return dict(out, status="patched", message="This is %s, but the size of the image differs from the original disc. Use the untouched original." % e["title"])
    out["sha1"], _ = sha1_file(path, progress)
    if out["sha1"] != e["sha1"]:
        return dict(out, status="baddump", message="This is %s, but not the known good copy: its SHA-1 is %s, expected %s." % (e["title"], out["sha1"], e["sha1"]))
    if not image(game, region):
        return dict(out, status="notready", message="This is %s. The patcher cannot build its image yet." % e["title"])
    return dict(out, status="ok", message=e["title"])


def image(game, region, arcade=None):
    """the recorded image of a disc (known.json) made with an arcade set (default: any)"""
    return next((e for e in known()["images"] if (e["game"], e["region"]) == (game, region) and (arcade is None or arcade in e["arcade"])), None)


ARCADE_TITLES = {"xvsf": "X-Men vs. Street Fighter", "mshvsf": "Marvel Super Heroes vs. Street Fighter", "mvc": "Marvel vs. Capcom"}


def check_arcade(game, paths):
    """the zips (a set merged or not, or a clone and its parent; any file names) -> dict(set, roms).  ROMs are found by their
    CRC and size.  With several complete sets in the zips the first of arcade.json counts: the one the images were made with"""
    have = {}
    for p in paths:
        try:
            with zipfile.ZipFile(p) as z:
                for i in z.infolist(): have.setdefault(("%08x" % i.CRC, i.file_size), (p, i.filename))
        except Exception as ex: raise BuildError("%s is not a zip file (%s)." % (os.path.basename(p), ex), "arcade")
    sets = data("arcade.json", {}).get(game, {}).get("sets"); best = None
    if not sets: raise BuildError("no arcade set of %s is recorded" % game, "toolchain")
    for name, roms in sets.items():
        bad = [f for f, c in roms.items() if tuple(c) not in have]
        if not bad: return dict(set=name, roms={f: have[tuple(c)] for f, c in roms.items()})
        if best is None or len(bad) < len(best[1]): best = name, bad
    if len(best[1]) == len(sets[best[0]]): raise BuildError("This is not an arcade set of %s." % ARCADE_TITLES[game], "arcade")
    raise BuildError("The arcade set is not complete, or not a version the patcher knows. Closest set: %s. Missing or different: %s. A clone also needs its "
                     "parent zip." % (best[0], ", ".join(sorted(best[1])[:8])), "arcade")


def plain_set(found, path):
    """the ROMs of check_arcade() as one uncompressed zip under the names the tools know: the same input whatever the user's zips
    looked like, and no step has to unpack them again"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as out:
        for f, (p, member) in sorted(found["roms"].items()):
            with zipfile.ZipFile(p) as z:
                try: b = z.read(member)
                except Exception as ex: raise BuildError("%s in %s cannot be read (%s)." % (member, os.path.basename(p), ex), "arcade")
            out.writestr(zipfile.ZipInfo(f, (1996, 1, 1, 0, 0, 0)), b)
    return path


# ---------------------------------------------------------------- the root
def make_root(root, game, region, image, base=None):
    """the tool files of the snapshot (data/tag20/root), the words of the game in them filled in from the disc"""
    from tag20 import textref
    base = base or DATA; spec = data("%s_%s.json" % (game, region), base=base)
    if spec is None: raise BuildError("the image of this disc is not recorded in builder/data/tag20", "toolchain")
    disc = cdrom.Disc(image); files = {n: (l, s) for n, l, s in disc.walk()}; us = engine.us_files(game, region, disc, files, base)

    def read(name, off, n):
        if name in us: return us[name][off:off + n]
        lba, size = files[name]; return disc.read(lba + off // 2048, off % 2048 + n)[off % 2048:]
    refs = data("textref.json", {}, base); mine = "%s_%s" % (game, region)
    for rel in spec["files"]:
        with open(os.path.join(base, "root", *rel.split("/")), "rb") as f: b = f.read()
        if rel in refs:
            b = textref.fill(b, refs[rel].get(mine, []), read)
            for other in refs[rel].values(): b = textref.blank(b, other)
        put(os.path.join(root, *rel.split("/")), b)
    for d in spec["dirs"]: os.makedirs(os.path.join(root, *d.split("/")), exist_ok=True)
    put(os.path.join(root, "local_paths.example.json"), b"{}\n")      # pepa.core.config.project_root() stops here: --work may lie in a git clone
    return len(spec["files"])


def put(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)


# ---------------------------------------------------------------- the steps on several processes
_S = None


def _start(args, queue):
    global _S
    import signal
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    kernels.install(); _S = engine.Session(*args[:5], log=queue.put, **args[5])


def _run(task):
    try: return True, _S.run_task(task)
    except BaseException as ex:
        return False, ("%s: %s" % (type(ex).__name__, ex), getattr(ex, "code", "tool"), traceback.format_exc())


class Plan:
    """which task comes next.  The page's worker.js follows the same rules.

    A whole step goes before jobs, as others wait for it.  Among the rest the one with the most work behind it goes first: its
    own time plus the longest way from its step to the end.  The times are the ones of the recording (known.json: work, jobs)."""
    SAME = 2.0                                                   # seconds a task of the step this process did last is worth: its modules are loaded

    def __init__(self, steps, workers=4, known=None, apart=()):
        """apart: steps that write the same files, so one waits for the other (each worker of the page has its own files)"""
        self.apart = set(apart)
        self.steps = steps; self.done = set(); self.started = set(); self.ready = []; self.maps = {}; self.time = {}; self.jobs = {}
        work, self.known = (known or {}).get("work") or {}, (known or {}).get("jobs") or {}; self.tail = {}
        for s in reversed(steps):
            forks = self.known.get(s.key) or []; w = work.get(s.key, 1); own = max(w / workers, sum(max(f, default=0) for f in forks)) if forks else w
            self.tail.setdefault(s.key, 0)
            for n in s.needs: self.tail[n] = max(self.tail.get(n, 0), own + self.tail[s.key])

    def rank(self, task, where, last):
        if task[0] == "main": return 1e9 + self.tail[task[1]]
        forks = self.known.get(task[1]) or []; k = len(self.maps[task[1]]); t = forks[k][where[1]] if k < len(forks) and where[1] < len(forks[k]) else 1
        return t + self.tail[task[1]] + (self.SAME if task[1] == last else 0)

    def next(self, last=None):
        """-> (task, where), or None when everything that can start has started"""
        for s in self.steps:
            if s.key not in self.started and set(s.needs) <= self.done and not (s.key in self.apart and self.apart & self.started - self.done):
                self.started.add(s.key); self.maps[s.key] = []; self.ready.append((("main", s.key, []), None))
        if not self.ready: return None
        return self.ready.pop(max(range(len(self.ready)), key=lambda i: (self.rank(*self.ready[i], last), -i)))

    def finished(self, task, where, r):
        key = task[1]; self.time[key] = self.time.get(key, 0) + r["time"]
        if task[0] == "job":
            got, i = where; got[i] = r["value"]; self.jobs[key][len(self.maps[key])][i] = round(r["time"], 1)
            if None not in got: self.maps[key].append(got); self.ready.append((("main", key, list(self.maps[key])), None))
        elif "fork" in r:
            got = [None] * len(r["fork"]); self.jobs.setdefault(key, []).append([0] * len(got))
            self.ready += [(j, (got, i)) for i, j in enumerate(r["fork"])]
            if not got: self.maps[key].append([]); self.ready.append((("main", key, list(self.maps[key])), None))
        else: self.done.add(key)


def run_steps(session_args, steps, jobs, log=print, progress=None, taken=None, known=None):
    """the steps on `jobs` processes -> the Plan with its times; known: the entry of known.json; taken(task, result) sees every result (recording)"""
    plan = Plan(steps, jobs, known, engine.recipe().APART.get(session_args[1], ())); ctx = multiprocessing.get_context("spawn"); queue = ctx.Manager().Queue(); running = {}
    with ctx.Pool(jobs, _start, (session_args, queue)) as pool:
        while len(plan.done) < len(steps):
            while len(running) < jobs and (got := plan.next()):
                t, where = got; running[pool.apply_async(_run, (t,))] = t, where
            time.sleep(0.02)
            while not queue.empty(): log(queue.get())
            for a in [a for a in running if a.ready()]:
                t, where = running.pop(a); ok, r = a.get()
                if not ok:
                    log(r[2]); raise BuildError(r[0], r[1])
                if taken: taken(t, r)
                plan.finished(t, where, r)
                if t[1] in plan.done: log("step %s: %.1f s of work" % (t[1], plan.time[t[1]]))
                if progress: progress(len(plan.done) / len(steps), next((s.title for s in steps if s.key == t[1]), ""))
    return plan


def build(disc, arcade, work, name=None, jobs=4, log=print, progress=None, keep=False):
    """-> dict(ovl, image, name, game, region, sha1 of nothing yet, times)"""
    idn = identify(disc)
    if idn["status"] != "ok": raise BuildError(idn["message"], idn["status"])
    game, region = idn["game"], idn["region"]; info = dict(idn, times={})
    if not arcade: raise BuildError("The arcade set is needed too: --arcade FILE.zip", "arcade")
    found = check_arcade(game, arcade); info["arcade_set"] = found["set"]
    R = engine.recipe(); root = os.path.join(os.path.abspath(work), "%s_%s" % (game, region)); t0 = time.time()
    if os.path.isdir(root) and not keep: shutil.rmtree(root)
    make_root(root, game, region, disc); arcade = plain_set(found, os.path.join(root, found["set"] + ".zip")); info["times"]["root"] = time.time() - t0
    inner = R.NAME[game]; steps = R.steps(game, region)
    args = (root, game, region, os.path.abspath(disc), [arcade], dict(name=inner, workers=jobs))
    info["work"] = run_steps(args, steps, jobs, log, progress, known=image(game, region, found["set"])).time
    info["times"]["steps"] = time.time() - t0
    info["ovl"] = R.image_path(game, inner, root)[:-4] + ".ovl"; check_image(disc, info["ovl"])
    return info


def check_image(disc, ovl):
    """the achievement module of the finished image and the file table entry that loads it belong together (recipe20.SYNC)"""
    d = cdrom.Disc(disc); files = {n: (l, s) for n, l, s in d.walk()}; R = engine.recipe()
    key = next((gr for e, gr in by_name().items() if e in files), None); s = getattr(R, "SYNC", {}).get(key)
    if not s: return
    ov = engine.load(disc, ovl); data = lambda lba: bytes(ov.read_sector(lba))[24:2072]; exe = files[R.REGIONS[key[0]][key[1]]["exe"]][0]
    at = s["entry"] - struct.unpack_from("<I", data(exe), 0x18)[0] + 0x800; m, sec, f, _, got = struct.unpack("<4BI", (data(exe + at // 2048) + data(exe + at // 2048 + 1))[at % 2048:][:8])
    bcd = lambda x: (x >> 4) * 10 + (x & 15); lba = (bcd(m) * 60 + bcd(sec)) * 75 + bcd(f) - 150; n = (files[s["file"]][1] + 2047) // 2048
    first = struct.unpack("<8I", data(lba + n)[:32]) if 0 < lba and lba + n < ov.nsec else (0,) * 8
    want = n + (s["sectors"] if "sectors" in s else min(first[s["size"]] + 2047, 1 << 16) // 2048 if first[0] == s["magic"] else 1)
    b = b"".join(data(lba + i) for i in range(n, want)) if 0 < lba and lba + want <= ov.nsec else bytes(16); w = struct.unpack("<%dI" % (len(b) // 4), b); whole = w[0] == s["magic"]
    if "count" in s: k = w[s["count"][0]] * s["count"][1] // 4; whole = whole and 4 < k <= len(w) and sum(w[4:k]) & 0xFFFFFFFF == w[2]
    else: whole = whole and w[-1] == s["magic"]
    if not whole or (got + 2047) // 2048 != want:
        raise BuildError("The achievement module is not complete in the image: the file table loads %d bytes of %s, %d sectors are needed, and the module %s there."
                         % (got, s["file"], want, "is" if whole else "is not"), "toolchain")


def output_name(game, region):
    R = engine.recipe(); e = R.REGIONS[game][region]
    return "%s [%s]" % (e["title"], R.TITLE.title())


def cue_text(name): return 'FILE "%s.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n' % name
