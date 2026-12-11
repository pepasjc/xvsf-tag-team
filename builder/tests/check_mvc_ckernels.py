"""Every file the MvC C kernels (builder/mvcb/ckernels) make, checked against the reference, in a whole MvC build.

    uv run python builder/tests/check_mvc_ckernels.py [2mb|8mb] [--work DIR] [--jobs N]

Runs the MvC command-line build (builder/mvcb/cli.py) with MVK_DUAL=1: every patched call (the sprite tiers' RLE
contents, DSM1 model recovery and DSR1 emitter of the derive step, the G2 frame-group packer of the disc step) runs
both in C and in the Python reference on the same inputs and the results are compared (a difference stops the build).
The derive step is forced (its stamp is removed) so every tier is rebuilt; the sound cache of a kept --work folder is
reused (the sound encoder is xvb.ckernels': builder/tests/check_ckernels.py).  Then the image's SHA-1 must be the
release one.  Prints the number of calls compared per kernel.
"""
import os, sys, time, json, glob
HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.dirname(HERE); ROOT = os.path.dirname(B)
sys.path[:0] = [B, os.path.join(B, "record"), os.path.join(ROOT, "tools")]


def main():
    image = next((a for a in sys.argv[1:] if a in ("2mb", "8mb")), "2mb")
    os.environ["MVK_DUAL"] = "1"
    from common import images, disc, arcade_zips
    r = next(x for x in images("mvc") if x["image"] == image)
    work = sys.argv[sys.argv.index("--work") + 1] if "--work" in sys.argv else os.path.join(ROOT, "work", "mvck", "cliwork")
    jobs = sys.argv[sys.argv.index("--jobs") + 1] if "--jobs" in sys.argv else "8"
    for st in glob.glob(os.path.join(work, "root", "games", "mvc", "work", "derive.stamp")): os.remove(st)
    from mvcb import cli, ckernels
    from xvb import ckernels as XC
    assert ckernels.install_cli() == "c+reference", "no C compiler"     # (builder/mvcb/pipeline.py does not install them itself:
    print("xvb C kernels:", XC.install_cli())                           # its source is part of builder/record's state)
    out = os.path.join(work, "out"); os.makedirs(out, exist_ok=True)
    argv = ["--disc", os.path.realpath(disc("mvc")), "--out", out, "--work", work, "--jobs", jobs]
    if r.get("arcade"): argv += ["--arcade"] + [os.path.realpath(z) for z in arcade_zips(r["arcade"])]
    t = time.time()
    rc = cli.main(argv)
    print("dual-mode calls compared (C == reference):", json.dumps(ckernels.DUAL, sort_keys=True))
    print("release sha1", r["sha1"], "build rc", rc, "in %.0f s" % (time.time() - t))
    need = ["_contents", "rle_written", "dsm_model", "dsr_batch", "g2_pack", "l1b_pack", "spsvar_order"]
    missing = [k for k in need if not ckernels.DUAL.get(k)]
    if missing: print("NOT EXERCISED:", missing); return 1
    print("CHECK_MVC_CKERNELS", image, "PASS" if rc == 0 else "FAIL")
    return rc


if __name__ == "__main__":
    sys.exit(main())
