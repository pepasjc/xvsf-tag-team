"""CPU-vs-CPU TEST builds (`--cvc`): TEAM VERSUS with the AI on every object of both sides (common/mtap/mtteam.c MT_CVC).

Hardware / emulator soak and feature runs only (docs/PILOT.md): the games' own AI fights real matches - specials,
supers, tags, assists - with nobody at the pads after the select.  Never part of a release:

  * the build's output name must end in SUFFIX (`x15_tv6_cvc`), and a `*_cvc` name needs `--cvc`;
  * the release recipes (tools/build.py, tools/x15build.sh, games/mshvsf/mk12.sh, games/mvc/mk11tv.sh) refuse `--cvc`
    (refuse()); tools/cvcbuild.py is the one entry point;
  * the define reaches only mtteam.c (mtpatch.TEST_DEFINES), so builds without `--cvc` are byte-identical.

    import cvc
    CVC = cvc.from_argv(argv, name)     # in mktag: checks the name, switches the define on
"""
import mtpatch

SUFFIX = "_cvc"
FLAG = "--cvc"


def check(name, on):
    """the name rule both ways: --cvc <=> name ends in SUFFIX"""
    if on and not name.endswith(SUFFIX):
        raise SystemExit("%s: a CPU-vs-CPU test build must be named *%s (got %r)" % (FLAG, SUFFIX, name))
    if not on and name.endswith(SUFFIX):
        raise SystemExit("%r: *%s names are CPU-vs-CPU test builds; build them with %s (tools/cvcbuild.py)" % (name, SUFFIX, FLAG))


def enable():
    """switch MT_CVC on for every following mtpatch.code() build of mtteam.c"""
    mtpatch.TEST_DEFINES["MT_CVC"] = 1


def from_argv(argv, name):
    on = FLAG in argv
    check(name, on)
    if on:
        enable()
    return on


def refuse(flags, name=""):
    """release recipes: never a CPU-vs-CPU build"""
    if FLAG in flags or str(name).endswith(SUFFIX):
        raise SystemExit("release recipe: %s / *%s is a TEST-only CPU-vs-CPU build (tools/cvcbuild.py)" % (FLAG, SUFFIX))
