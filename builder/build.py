#!/usr/bin/env python3
"""From your own disc image and arcade set to the patched image.

    python builder/build.py --disc "X-Men vs. Street Fighter (USA).bin" --arcade xmvsfu.zip --out OUTDIR

The game and its region are recognised by the disc: X-Men vs. Street Fighter, Marvel Super Heroes vs. Street Fighter,
Marvel vs. Capcom.  One image per disc; it runs on consoles with 2 MB and with 8 MB of RAM.  Writes OUTDIR/NAME.bin and
.cue (and .chd with --chd).  Both inputs are checked first, and nothing but the known original disc is accepted.
Needs Python 3.11 or newer, numpy, and a C compiler or the wasmtime package.  See builder/README.md.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from tag20 import build as B, engine, kernels                  # noqa: E402


def resolve(path):
    """a .cue names its .bin (one track)"""
    if path.lower().endswith(".cue"):
        with open(path, errors="replace") as f: names = [l.split('"')[1] for l in f if l.strip().upper().startswith("FILE") and '"' in l]
        if len(names) != 1: raise B.BuildError("The cue sheet must name exactly one .bin file.")
        path = os.path.join(os.path.dirname(os.path.abspath(path)), names[0])
    if not os.path.isfile(path): raise B.BuildError("File not found: %s" % path)
    return path


def chdman(given):
    c = given or os.environ.get("XVSF_CHDMAN") or shutil.which("chdman")
    return c if c and (os.path.isfile(c) or shutil.which(c)) else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--disc", required=True, help="your original disc image (.bin, or the .cue that names it)")
    ap.add_argument("--arcade", nargs="+", default=[], help="your arcade ROM set (zip; a clone followed by its parent)")
    ap.add_argument("--out", help="folder for the image")
    ap.add_argument("--name", help="base name of the output files")
    ap.add_argument("--work", help="folder for the intermediate files (kept); default: a temporary one")
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1), help="processes (default %(default)s)")
    ap.add_argument("--chd", action="store_true", help="also write a .chd (needs chdman: XVSF_CHDMAN, PATH or --chdman)")
    ap.add_argument("--chdman", help="path of chdman")
    ap.add_argument("--check", action="store_true", help="build, compare the SHA-1, write no image")
    ap.add_argument("--verbose", action="store_true", help="print what the tools print")
    a = ap.parse_args(argv)
    if not a.out and not a.check: ap.error("--out is needed")
    t0 = time.time(); work = a.work or tempfile.mkdtemp(prefix="taghack_"); os.makedirs(work, exist_ok=True)
    if a.out: os.makedirs(a.out, exist_ok=True)
    logf = open(os.path.join(a.out or work, "build.log"), "w", encoding="utf-8", errors="replace")

    def log(s):
        logf.write(s + "\n"); logf.flush()
        if a.verbose or s.startswith("step "): print("  " + s, flush=True)
    try:
        print("* Checking the disc and the arcade set", flush=True); what = kernels.install(); kernels.uninstall()
        info = B.build(resolve(a.disc), a.arcade, work, jobs=a.jobs, log=log)
        exp = B.image(info["game"], info["region"], info["arcade_set"]) or dict(sha1="(none recorded for this set)"); name = a.name or B.output_name(info["game"], info["region"]); t1 = time.time()
        print("* %s, arcade set %s, %s" % (info["title"], info["arcade_set"], what), flush=True)
        path = None if a.check else os.path.join(a.out, name + ".bin")
        sha = engine.write_image(resolve(a.disc), info["ovl"], path)
        info["times"]["write"] = time.time() - t1
        if path:
            with open(path[:-4] + ".cue", "w", newline="\n") as f: f.write(B.cue_text(name))
        if a.chd and path:
            c = chdman(a.chdman)
            if c: subprocess.check_call([c, "createcd", "-i", path[:-4] + ".cue", "-o", path[:-4] + ".chd", "-f"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else: print("  no chdman found: no .chd (set XVSF_CHDMAN or give --chdman PATH)")
    except (B.BuildError, kernels.KernelError) as ex:
        print("\nERROR: %s" % ex); logf.write("ERROR: %s\n" % ex); return 2
    finally:
        logf.close()
        if not a.work: shutil.rmtree(work, ignore_errors=True)
    if path: print("%s" % path)
    print("SHA-1     %s\nexpected  %s  %s" % (sha, exp["sha1"], "same" if sha == exp["sha1"] else "*** DIFFERENT ***"))
    for k, v in sorted(info["work"].items(), key=lambda x: -x[1]): print("  %-12s %7.1f s of work" % (k, v))
    print("  %-12s %7.1f s" % ("total", time.time() - t0))
    return 0 if sha == exp["sha1"] else 1


if __name__ == "__main__": sys.exit(main())
