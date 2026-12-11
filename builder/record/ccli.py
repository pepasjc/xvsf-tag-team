"""A builder command line with the C kernels: python ccli.py GAME SCRIPT ARGS...

record.py / verify.py run every build through this (common.run_cli) so the command-line builds use the same C hot
loops as the page (builder/xvb/ckernels, builder/mvcb/ckernels) instead of numba / Python.  It lives here, not in
the builders, because builder/mshb and builder/mvcb are part of the games' recorded sources (editing them makes a
game stale).  The images are the same bytes: tests/test_ckernels.py, tests/test_mvc_ckernels.py and the dual-mode
checks (builder/tests/check_*ckernels.py, XVK_DUAL=1 / MVK_DUAL=1 run C and the reference on every call).

XVK_BACKEND=numba (or python) turns it off, as for the builders themselves.
"""
import os, runpy, sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILDER = os.path.dirname(HERE)


def keep_env_modules():
    """mvcb.pipeline._purge forgets the modules under the repository; uv's .venv lies inside it, so numpy was imported a
    second time in the middle of a build (an array made before meets the new numpy: `TypeError ... '_NoValueType'` in
    adpcm.encode, MvC 8 MB with a cold work folder).  Keep the environment's modules over the purge (pepa excepted: it
    comes from the tool root's pylib).  Here, not in mvcb, for the reason in the docstring above."""
    import site
    from mvcb import pipeline as VP
    if hasattr(VP, "_purge_all"): return
    env = tuple(sorted({os.path.normcase(os.path.abspath(p)) + os.sep for p in
                        [sys.prefix, sys.base_prefix, sys.exec_prefix] + list(site.getsitepackages())}))
    VP._purge_all = VP._purge

    def _purge(root):
        keep = {n: m for n, m in list(sys.modules.items()) if n.split(".")[0] != "pepa" and getattr(m, "__file__", None)
                and os.path.normcase(os.path.abspath(m.__file__)).startswith(env)}
        VP._purge_all(root)
        for n, m in keep.items(): sys.modules.setdefault(n, m)
    VP._purge = _purge


def install(game):
    """-> what was installed (a short text for the log), or "" with C off / no compiler"""
    sys.path.insert(0, BUILDER)
    if game == "mvc": keep_env_modules()          # (with C on or off)
    if os.environ.get("XVK_BACKEND", "c") != "c" and os.environ.get("XVK_DUAL") != "1": return ""
    from xvb import ckernels as XC
    b = XC.install_cli()                       # sprites (xvb), sound cores, LZ4, arcade loops
    if not b: return ""
    out = ["xvb " + b]
    if game == "mshvsf":
        from mshb import kernels as MK, pipeline as MP
        if b == "c+reference": XC.install_msh(XC.native_raw(), dual=True)      # (dual: one process, --jobs 1)
        else: MK.set_backend("c")                    # by name: the sprite pool's workers install it too (sprites._init)
        MK._chosen = True
        T = MP.Tools                           # the pipeline forgets the tool modules before a build: put the C lzb /
        if not hasattr(T, "_purge_py"):        # aplib / nsp back in after it (as mshb.web.use_c_kernels in the page)
            T._purge_py = T.purge

            def purge(self):
                T._purge_py(self)
                XC.install_lzb(XC.native_raw()); XC.install_arcade(XC.native_raw())
            T.purge = purge
        out.append("mshb")
    if game == "mvc" and os.environ.get("MVK_BACKEND", "c") == "c":
        from mvcb import ckernels as MC
        m = MC.install_cli()
        if m: out.append("mvk " + m)
    return ", ".join(out)


if __name__ == "__main__":
    game, script = sys.argv[1], sys.argv[2]
    what = install(game)
    if what: print("C kernels: " + what, file=sys.stderr)
    sys.argv = [script] + sys.argv[3:]
    sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
    runpy.run_path(script, run_name="__main__")
