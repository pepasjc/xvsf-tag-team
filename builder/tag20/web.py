"""What the page's workers (patcher/src/worker.js) call inside Pyodide.

One worker is the page's front desk: it checks the user's files (identify, arcade, plain) and puts the finished image
together (finish).  The others run the steps, one task at a time (start, main, job).  Files go from worker to worker as
Blobs: outputs() names what a task wrote, the worker mounts what the others wrote and links it into its folder (link).
The rules which task comes next are in worker.js, the same as build.Plan.
"""
import concurrent.futures
import json
import os
import pickle
import shutil
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.dirname(HERE) not in sys.path: sys.path.insert(0, os.path.dirname(HERE))
if sys.platform == "emscripten": concurrent.futures.ProcessPoolExecutor = concurrent.futures.ThreadPoolExecutor      # (its module needs processes; engine.hooks puts its own there)

from tag20 import build as B, engine, kernels                  # noqa: E402

ROOT = "/w/root"
_S = None


# ---------------------------------------------------------------- the front desk
def identify(path, progress=None): return json.dumps(B.identify(path, progress))


def arcade(game, region, paths, out):
    """checks the zips and writes the plain set to `out` -> {status, set, message}"""
    try:
        found = B.check_arcade(game, json.loads(paths))
        B.plain_set(found, out)
        return json.dumps(dict(status="ok", set=found["set"], message=found["set"], known=B.image(game, region, found["set"]) is not None))
    except B.BuildError as ex: return json.dumps(dict(status="bad", message=str(ex)))


def plan(game, region, arcade_set):
    """the steps, the work each one took when the image was recorded, the expected image, the names of the output"""
    R = engine.recipe(); exp = B.image(game, region, arcade_set) or {}; name = B.output_name(game, region)
    return json.dumps(dict(steps=[dict(key=s.key, title=s.title, needs=list(s.needs), work=(exp.get("work") or {}).get(s.key, 1), jobs=(exp.get("jobs") or {}).get(s.key, [])) for s in R.steps(game, region)],
                           sha1=exp.get("sha1", ""), name=name, cue=B.cue_text(name), ovl=R.image_path(game, R.NAME[game], ROOT)[:-4] + ".ovl"))


def finish(disc, ovl, progress=None):
    """-> {sha1, crc32, size, base, runs}: the image in order, runs of the disc and of the .ovl file (its data starts at `base`)"""
    import hashlib
    B.check_image(disc, ovl); ov = engine.load(disc, ovl); rs = engine.runs(ov); h = hashlib.sha1(); c = 0; done = 0; size = ov.nsec * engine.SEC
    with open(disc, "rb") as src, open(ovl, "rb") as new:
        for kind, first, n in rs:
            g, at = (src, first * engine.SEC) if kind == "src" else (new, ov.base + first * engine.SEC); g.seek(at); left = n * engine.SEC
            while left:
                b = g.read(min(left, 1 << 23)); assert b, "the image ends early"
                left -= len(b); done += len(b); h.update(b); c = zlib.crc32(b, c)
                if progress: progress(done / size)
    return json.dumps(dict(sha1=h.hexdigest(), crc32=c, size=size, base=ov.base, sector=engine.SEC, runs=rs))


# ---------------------------------------------------------------- the workers of the steps
def start(image, arcade_zip, game, region, kernel_call, pepa_calls, log):
    """the folder of the build and the session in it; kernel_call: xvk.wasm's call(), pepa_calls: {library: call()}"""
    global _S
    from xvb import ckernels as CK
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    pepa_calls = pepa_calls.to_py(depth=1) if hasattr(pepa_calls, "to_py") else dict(pepa_calls)
    kernels.install(CK.wasm_raw(kernel_call), pepa_calls); B.make_root(ROOT, game, region, image)
    tree = shutil.copytree

    def copytree(src, dst, symlinks=False, ignore=None, copy_function=None, **k): return tree(src, dst, symlinks, ignore, copy_function or shutil.copy2, **k)
    shutil.copytree = copytree                                 # (its default copies past the session)
    _S = engine.Session(ROOT, game, region, image, [arcade_zip], log=log, workers=8)       # (more than one: the tools ask for a pool)


def link(files, gone):
    """files: [[path, mounted file], ...] written by other workers, in order; gone: paths they removed"""
    for p in json.loads(gone):
        if os.path.lexists(p): os.remove(p)
    for p, src in json.loads(files):
        if os.path.lexists(p): os.remove(p)
        else: os.makedirs(os.path.dirname(p), exist_ok=True)
        os.symlink(src, p)


def main(key, maps):
    """a step, with the results of its maps so far -> {time, files, gone, fork: count}; the jobs of a fork: jobs()"""
    global _jobs
    r = _S.main(key, [[bytes(x) for x in m] for m in (maps.to_py() if hasattr(maps, "to_py") else maps)])
    _jobs = [(pickle.dumps(t[2]), t[3]) for t in r.pop("fork", [])] if "fork" in r else None
    return json.dumps(dict(time=r["time"], files=r["files"], gone=r["gone"], fork=None if _jobs is None else len(_jobs)))


def jobs(i): return _jobs[i]


def job(key, fn, args):
    """one job of a fork -> ({time, files, gone}, result)"""
    b = lambda x: bytes(x.to_py() if hasattr(x, "to_py") else x)
    r = _S.job(key, pickle.loads(b(fn)), b(args))
    return json.dumps(dict(time=r["time"], files=r["files"], gone=r["gone"])), r["value"]
