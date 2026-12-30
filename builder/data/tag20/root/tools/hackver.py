"""The version line in the main menu, for every game, console and region: one place.

A build with TAG OPTIONS (--tagopt) is a 2.0 image.  It gets TITLE without being asked, and a recipe that still asks for an
older "TAG HACK x.y" stops here instead of shipping it.  XV_OLDTITLE=1 lets an old line pass: to rebuild an earlier
candidate byte for byte.  Recipes of released versions (tools/build.py X15_TITLE, M12_TITLE, MVC_TITLE) have no --tagopt."""
import os
import sys

TITLE = "TAG HACK 2.0"
FLAGS = ("--title=", "--version=")


def check(argv, flag="--title="):
    """argv with the version line in it (changed in place, returned)"""
    if "--tagopt" not in argv: return argv
    asked = [a.split("=", 1)[1] for a in argv if a.startswith(FLAGS)]
    old = [t for t in asked if t.startswith("TAG HACK ") and t != TITLE]
    if old and not os.environ.get("XV_OLDTITLE"):
        sys.exit('the recipe asks for "%s": a build with --tagopt carries "%s" (tools/hackver.py; XV_OLDTITLE=1 rebuilds an old candidate)'
                 % (old[0], TITLE))
    if not asked:
        if "--title" in argv: argv.remove("--title")
        argv.append(flag + TITLE)
    return argv
