"""Every file the C kernels make, checked against the reference, in a whole XvSF build.

    uv run python builder/tests/check_ckernels.py [2mb|8mb] [--work DIR]

Runs builder/build.py (command line) with XVK_DUAL=1: every kernel call (the sprite encoders of all 19 characters and
the effects file, every ADPCM encoder / resampler job of the sound banks, every LZ4 stage copy) runs both in C and in
the reference (numba / Python) on the same inputs, and the outputs are compared byte for byte (a difference stops the
build).  The LZ4 cache (work/rzcache) is bypassed so that every copy is compressed.  Then the image's SHA-1 must be
the release one.  Prints the number of calls compared per kernel.  One process (--jobs 1): the counts stay here.
"""
import os, sys, tempfile, time, json
HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.dirname(HERE); ROOT = os.path.dirname(B)
sys.path[:0] = [B, os.path.join(B, "record"), os.path.join(ROOT, "tools")]


def main():
    image = next((a for a in sys.argv[1:] if a in ("2mb", "8mb")), "2mb")
    os.environ["XVK_DUAL"] = "1"
    from common import images, disc, arcade_zips
    r = next(x for x in images("xvsf") if x["image"] == image)
    import rdzpatch                                    # tools/rdzpatch.py: its LZ4 cache -> an empty folder
    cache_root = tempfile.mkdtemp(prefix="ckrz_"); os.makedirs(os.path.join(cache_root, "work"))
    rdzpatch.ROOT = cache_root
    import build
    from xvb import ckernels
    out = tempfile.mkdtemp(prefix="ckout_")
    argv = ["--disc", os.path.realpath(disc("xvsf")), "--out", out, "--jobs", "1"]
    if r.get("arcade"): argv += ["--arcade"] + [os.path.realpath(z) for z in arcade_zips(r["arcade"])]
    if "--work" in sys.argv: argv += ["--work", sys.argv[sys.argv.index("--work") + 1]]
    t = time.time()
    rc = build.main(argv)
    print("dual-mode calls compared (C == reference):", json.dumps(ckernels.DUAL, sort_keys=True))
    print("release sha1", r["sha1"], "build rc", rc, "in %.0f s" % (time.time() - t))
    need = ["xvm_parse_acc", "xvh_parse_acc", "cost_argmin", "hufflens_many", "snd_encode"] + (["lzb_compress"] if image == "2mb" else [])   # (8 MB: no LZ4 copies)
    missing = [k for k in need if not ckernels.DUAL.get(k)]
    if missing: print("NOT EXERCISED:", missing); return 1
    print("CHECK_CKERNELS", image, "PASS" if rc == 0 else "FAIL")
    return rc


if __name__ == "__main__":
    sys.exit(main())
