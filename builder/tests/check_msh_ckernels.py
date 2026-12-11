"""Every file the C kernels make in a whole MSHvSF build, checked against the reference (as check_ckernels.py for XvSF).

    uv run python builder/tests/check_msh_ckernels.py [2mb|8mb]

builder/mshb/cli.py in one process (--jobs 1), every kernel call (mshb + xvb sprite kernels, sound cores, LZ4, the
other C loops) run in C and in numba / Python and compared byte for byte; then the image SHA-1 must be the release one.
"""
import os, sys, tempfile, time, json, hashlib, glob
HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.dirname(HERE); ROOT = os.path.dirname(B)
sys.path[:0] = [B, os.path.join(B, "record"), os.path.join(ROOT, "tools")]


def main():
    image = next((a for a in sys.argv[1:] if a in ("2mb", "8mb")), "2mb")
    from common import images, disc, arcade_zips
    r = next(x for x in images("mshvsf") if x["image"] == image)
    from xvb import ckernels as CK
    CK.install_dual()
    CK.install_msh(CK.native_raw(), dual=True)
    from mshb import kernels as MK
    MK._chosen = True
    from mshb import cli
    out = tempfile.mkdtemp(prefix="ckmsh_")
    argv = ["--disc", os.path.realpath(disc("mshvsf")), "--out", out, "--jobs", "1"]
    if r.get("arcade"): argv += ["--arcade"] + [os.path.realpath(z) for z in arcade_zips(r["arcade"])]
    t = time.time()
    rc = cli.main(argv)
    bins = glob.glob(os.path.join(out, "*.bin"))
    sha = hashlib.sha1(open(bins[0], "rb").read()).hexdigest() if bins else None
    print("dual-mode calls compared (C == reference):", json.dumps(CK.DUAL, sort_keys=True))
    print("sha1", sha, "release", r["sha1"], "rc", rc, "in %.0f s" % (time.time() - t))
    ok = sha == r["sha1"] and CK.DUAL.get("msk_dsh_emit") and CK.DUAL.get("msk_dsm_emit")
    print("CHECK_MSH_CKERNELS", image, "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
