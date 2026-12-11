"""Where the Capcom DSP tools read and write game files (replaces the old monorepo ROOT/games/<GAME>/... paths).

    python -m pepa.engines.capcom_dsp.paths GAME        print the resolved directories for GAME

Layout, resolved per call (so `--work` / environment changes made before a call are honoured):
  root()            DSP_ROOT, else the project root (pepa.core.config.project_root()), else the cwd
  game_work(game)   DSP_WORK, else <root>/games/<game>/work when <root>/games/<game> exists (xvsf-next monorepo),
                    else <root>/work (one-game repos: msh-ps1, sfa-ps1, sfa2-ps1, xmencota)
  work(game, ...)   <game_work>/dsp/...   (files/, dsm/, dsh/, dsa/, dsx/, hot/, ingame/, cut tiers, ...)
  disc_dir(game)    DSP_DISC_DIR, else <root>/games/<game>/disc (monorepo) or <root>/disc
  disc_image(game)  DSP_DISC, else <disc_dir>/<game>.bin
  obj_dir()         DSP_OBJ, else <root>/work/dsp_obj    (assembler objects)
  nsp_dir()         NSP_DIR, else <root>/disc/files/A/A0  (XvSF SP_PLxx.NSP files)
  build_dir(...)    <root>/build/...

Every key is read through pepa.core.config (environment, project local_paths.json, ~/.pepa/config.json).
take_flags(argv) strips `--work DIR` / `--root DIR` from a command line and exports them as DSP_WORK / DSP_ROOT
(environment, so multiprocessing workers see them too).
make_emu(game): the emulator for the in-game tools (hot / ingame / tilecheck): DSP_EMU = "module:attr" (default
"emu:E", the game project's common/emu.py on sys.path), called as attr(game).  Duck type: loadst(name), step(n, p1, p2),
ram(a, n), allram(), poke(a, b), state(), restore(b), image(), shot(name), work.
"""
import importlib
import os
import sys

from pepa.core import config


def root():
    return config.get("DSP_ROOT") or str(config.project_root() or os.getcwd())


def _mono(game):
    return game and os.path.isdir(os.path.join(root(), "games", game))


def game_work(game=None):
    w = config.get("DSP_WORK")
    if w:
        return w
    return os.path.join(root(), "games", game, "work") if _mono(game) else os.path.join(root(), "work")


def work(game, *parts):
    return os.path.join(game_work(game), "dsp", *parts)


def disc_dir(game):
    d = config.get("DSP_DISC_DIR")
    if d:
        return d
    return os.path.join(root(), "games", game, "disc") if _mono(game) else os.path.join(root(), "disc")


def disc_image(game):
    return config.get("DSP_DISC") or os.path.join(disc_dir(game), game + ".bin")


def obj_dir():
    return config.get("DSP_OBJ") or os.path.join(root(), "work", "dsp_obj")


def nbcache():
    return os.path.join(root(), "work", "nbcache")


def nsp_dir():
    return config.get("NSP_DIR") or os.path.join(root(), "disc", "files", "A", "A0")


def build_dir(*parts):
    return os.path.join(root(), "build", *parts)


def take_flags(argv):
    """remove --work DIR / --root DIR from argv (in place) and export them; -> argv"""
    for flag, key in (("--work", "DSP_WORK"), ("--root", "DSP_ROOT")):
        while flag in argv:
            i = argv.index(flag)
            os.environ[key] = os.path.abspath(argv[i + 1])
            del argv[i:i + 2]
    return argv


def make_emu(game):
    spec = config.get("DSP_EMU", "emu:E")
    mod, _, attr = spec.partition(":")
    return getattr(importlib.import_module(mod), attr or "E")(game)


def open_disc(path):
    """ISO9660 reader of a raw .bin image with walk() -> (path, lba, size, flags) and read(lba, size)."""
    try:
        from pepa.disc.iso import Disc          # provided by pepa.disc (generic disc code lives there)
    except ImportError as e:
        raise SystemExit("extracting from the disc needs pepa.disc.iso.Disc (%s); extract the files by hand into %s"
                         % (e, "work/dsp/files")) from e
    return Disc(path)


if __name__ == "__main__":
    g = take_flags(sys.argv[1:])
    if not g:
        sys.exit("usage: python -m pepa.engines.capcom_dsp.paths GAME [--work DIR] [--root DIR]")
    g = g[0]
    for k in ("root", "game_work", "disc_image", "obj_dir", "nsp_dir"):
        f = globals()[k]
        print("%-10s %s" % (k, f() if k in ("root", "obj_dir", "nsp_dir") else f(g)))
    print("%-10s %s" % ("work", work(g)))
