"""What differs between the games for a region build (tools/regiontree.py, regionmap.py, regioncc.py, regionport.py,
regionfinish.py).  XV_PORT_GAME picks the game: xvsf (default), mvc or mshvsf.

    exe_end   what the executable keeps in RAM ends here; above are overlays and work memory, the same in every region
    ovl_end   nothing that differs per region above
    us, jp    folder with the disc's files, the executable
    ftable    the file table (msf, size per file; the same order on every disc): US address, entries
    code      code overlays that keep US code during the build -> (load address, US address where the build's own code starts
              or None, how much further back that is in the other file[, where that ends]).  SEL01.ARC: from the pixels of
              its picture on.  SEL.ARC: the second entry, a font the select never reads
    ram       addresses inside those files that the build's sources use as free RAM or read whole sectors to: they stay
    raw       ranges of those files with pictures and sounds the build puts in: (US address, bytes), copied as they are
    same      ranges of dead text in the executable that the build fills: both files have it at the same place, a text inside is
              shorter in one of them: (US address, end), the build's pieces keep their addresses
    places    hook sites in a code overlay whose neighbours differ (the same instruction, looked up by hand; the word is checked)
    functions routines of another library version with the same arguments and result: (US entry: other), the calls must agree
    moved     places the build fills that the other game uses, or does not have: (US address, end) -> another dead one
    free      lists of free places for code in units, where the other file has routines in between: {US list: list}
    buttons   stock words that differ by the confirm button: (US, other), allowed where the build writes the routine anew
    bases     a base register of an assembler source: {(source, US address): (register, a field behind it)}; the base goes where
              the fields need it, every offset from the register in that source is checked (tools/regioncc.py)
    spare     a dead place of 8 bytes that holds the table's spare entry (US: entry 0x10f behind it) where the other file has
              data behind the table: FT_SPARE, FT_SPARE_AT in the compiled sources
    defs      macros for the compiled sources: the buttons (the Japanese game confirms with circle and goes back with cross),
              EX_AUTOLOAD: the X-Men game of that region does not load its option save at power-on, ours does (tools/ach/xvsf/port.c)"""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("XV_PORT_ROOT") or os.path.abspath(os.path.join(HERE, ".."))
GAME = os.environ.get("XV_PORT_GAME", "xvsf")
_p = lambda *a: os.path.join(ROOT, *a)
CONF = {
    "xvsf": dict(exe_end=0x80098000, ovl_end=0x800c0000, ftable=(0x8003d91c, 270), folder="",
                 us=(_p("disc", "files"), "SLUS_006.27"), jp=(_p("work", "jap", "files"), "SLPS_012.84"), code={},
                 defs={"jp": ["-DBTN_OK=0x20", "-DBTN_BACK=0x50", "-DEX_AUTOLOAD"]}),
    "mvc": dict(exe_end=0x8009dfe0, ovl_end=0x801c0000, ftable=(0x800255e4, 0x1aa), folder=os.path.join("games", "mvc"),
                us=(_p("work", "us_mvc", "files"), "SLUS_010.59"), jp=(_p("work", "jp_mvc", "files"), "SLPS_023.68"),
                code={"DAT/OPDEMO.ARC": (0x8009dfe4, None, 0), "DAT/SEL01.ARC": (0x8018dcec, 0x801bd98c, 0x1e60)},
                ram={0x80107fe4},                                         # the last sector of OPDEMO.ARC (tools/ach/core/mvcore.py RL_DEST)
                bases={("core.S", 0x80078000): ("$s7", 0x8007bdcc)},      # tools/ach/core/core.S: the game's bytes
                defs={"jp": ["-DBTN_OK=0x20", "-DBTN_BACK=0x50"]}),
    "mshvsf": dict(exe_end=0x800947bc, ovl_end=0x801f0000, ftable=(0x800247dc, 0x10c), folder=os.path.join("games", "mshvsf"),
                   us=(_p("work", "us_mshvsf", "files"), "SLUS_007.93"), jp=(_p("work", "jp_mshvsf", "files"), "SLPS_019.15"),
                   code={"DAT/OPE.ARC": (0x800947cc, None, 0), "DAT/OPDEMO.BIN": (0x80094800, None, 0),
                         "DAT/SEL.ARC": (0x800947d4, 0x800bf200, 0x1f98, 0x800e7200), "DAT/SELECT.BIN": (0x80094800, None, 0)},
                   raw={"DAT/SEL.ARC": [(0x800c0000, 53 * 2048), (0x80173db8, 0x384d4)]}, ram={0x80170000, 0x801a0000}, same=[(0x80010000, 0x80010554)],
                   places={f: {0x800994e0: 0x800995ac} for f in ("DAT/OPE.ARC", "DAT/OPDEMO.BIN")},      # the end of the menu's draw routine
                   functions={0x80017318: 0x80011ab8}, spare=0x800147e8,       # SetDrawMode
                   moved={(0x8002425c, 0x800242ac): 0x8001341c, (0x8007a8f4, 0x8007a920): 0x8001346c, (0x8005795c, 0x8005798c): 0x80013498},      # a routine of libgpu nobody calls
                   free={((0x8001190c, 0x80011bd4), (0x80013508, 0x80013574)):       # the sprite decoder (SetDrawMode is in between)
                         ((0x8001190c, 0x80011970), (0x80011970, 0x80011a30), (0x80011a30, 0x80011bd4), (0x80011008, 0x8001117c), (0x80013508, 0x8001354c))},
                   buttons={(0x30420040, 0x30420020)},                     # andi $v0, $v0, cross / circle
                   defs={"jp": ["-DBTN_OK=0x20", "-DBTN_BACK=0x50"]}),
}[GAME]
EXE_END, OVL_END, FTABLE, FTABLE_N, CODE = CONF["exe_end"], CONF["ovl_end"], *CONF["ftable"], CONF["code"]
RAW, RAM, SAME = CONF.get("raw", {}), CONF.get("ram", ()), CONF.get("same", ())
PLACES, FUNCTIONS, SPARE, MOVED = CONF.get("places", {}), CONF.get("functions", {}), CONF.get("spare"), CONF.get("moved", {})
BASES = CONF.get("bases", {})
BUTTONS, FREE = CONF.get("buttons", ()), CONF.get("free", {})
US, EXE_US = CONF["us"]
FOLDER = CONF["folder"]
POINTERS = GAME != "xvsf"
DEFS = CONF.get("defs", {}).get(os.environ.get("XV_PORT"), [])


def files(region): return CONF[region][0]


def exe(region): return CONF[region][1]
