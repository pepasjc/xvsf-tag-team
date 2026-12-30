"""Put the training mode of the house ports into an image of the tag hack.

    python tools/training/build.py IN.bin OUT.bin [--map FILE]

IN is an image of tools/mktagdisc.py / mkap8disc.py and stays as it is. OUT is a copy with
  * load.c in the EXE, over the code of the game's own training menu, and the battle loader's call of it;
  * training.c, linked once for each stage, behind the last sector of the disc: read by load.c in TRAINING only;
  * pause_res.c in the EXE, over the refill of the game's training mode, and pause.c behind the training modules:
    the command list in the pause of the other modes, read when it is opened;
  * pause_menu.c in the EXE, over the input and the picture of the game's pause menu: the row that opens it.
The addresses here and in the sources are those of the US executable. For an image of the Japanese disc they are
mapped by tools/regionmap.py, which reads disc/files and work/jap/files (below XV_PORT_ROOT, if that is set).
No other mode reads a sector or runs an instruction more. docs/TRAINING.md describes the mode.
"""
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "common" / "training"), str(HERE)]
import trnlib  # noqa: E402
from mkdisc import fix_sector  # noqa: E402
from moves import MOVES  # noqa: E402
from pepa.core import config  # noqa: E402

SHARED = ROOT / "common" / "training"
OBJ = ROOT / "build" / "training"
EXE_BASE, EXE_HDR, EXE_END = 0x80010000, 0x800, 0x80098000
EXES = "SLUS_006.27", "SLPS_012.84"
FILES = 0x8003D91C                      # the game's file table: MSF, size
STAGE_FILE = 0x4F                       # its number of the first stage
OVERLAY = 0x80098000
RESIDENT = (0x80029620, 0x80029860)     # the game's training menu
CALLS = {"trn_battle": (0x8002B334, 0x0C00AB0E),    # jal 0x8002ac38, the battle loader
         "trn_load": (0x8002B120, 0x0C01510A)}      # jal 0x80054428, in it: the first file behind the stage's
REFILL = (0x8008C760, 0x8008CA18)       # pad, life and gauge of the dummy in the game's training mode
REFILL_CALL = (0x8008CA70, 0x0C0231D8)
PAUSES = (0x80028F08, 0x8002901C, 0x8002925C)       # jal 0x80029a00, the pause of the modes but TRAINING
PAUSE_CALL = 0x0C00A680
MENU_IN, MENU_IN_CALL = (0x800294A4, 0x80029620), (0x80029B5C, 0x0C00A529)      # the pause menu: its input and its picture
MENU_DRAW, MENU_DRAW_ENTRY = (0x80029278, 0x80029320), (0x800280F0, 0x80029278 | 1)
MENU_TEXT = 0x8002D850                  # the game's large letters
MENU_NAMES = 0x8003D184                 # CONTINUE, KEY CONFIG., QUIT with the spaces that centre them
MENU_OK = 0xC4                          # in the input: andi v0, v0, <the button that confirms>, another one on the Japanese disc
SLOT_BASE = 0x178
END_GAP = 150                           # empty sectors a disc ends with
PAUSE_AT, PAUSE_ROOM = 0x800D1000, 0x2000              # pause.h
CFLAGS = ["-EL", "-mips1", "-mabi=32", "-mno-abicalls", "-fno-pic", "-G0", "-msoft-float", "-Os", "-ffreestanding", "-fno-builtin",
          "-fomit-frame-pointer", "-fno-strict-aliasing", "-fno-toplevel-reorder", "-ffunction-sections", "-fdata-sections",
          "-Wall", "-Wextra", "-Wno-unused-function", "-Werror", "-std=gnu11"]


REGION = None                           # regionmap.RegionMap for another region's image


def place(va):
    """Address in the image's executable; above it every region is the same."""
    if REGION is None or not EXE_BASE < va < EXE_END:
        return va
    from regionmap import Unmapped
    for ask in (REGION.entry, REGION.data):
        try:
            return ask(va)[0]
        except Unmapped as e:
            why = e
    raise SystemExit(f"{why}: no place for it on this disc")


def span(at, end):
    """A range of dead code: it must be as long on this disc."""
    assert place(end) - place(at) == end - at, f"0x{at:08x}-0x{end:08x} has another length on this disc"
    return place(at), place(end)


def region(serial):
    global REGION
    REGION = None
    if serial == EXES[0]:
        return
    os.environ["XV_PORT_GAME"] = "xvsf"
    os.environ.setdefault("XV_PORT_ROOT", str(ROOT))
    import regionmap
    REGION = regionmap.get("jp")


def sources():
    """The folder to compile: this one, or a copy with the other region's addresses."""
    if REGION is None:
        return HERE
    to = OBJ / "region"
    to.mkdir(parents=True, exist_ok=True)
    for f in [*HERE.glob("*.c"), *HERE.glob("*.h")]:
        text = re.sub(r"0x(80[01][0-9A-Fa-f]{5})", lambda m: f"0x{place(int(m[1], 16)):08X}", f.read_text(encoding="utf-8"))
        (to / f.name).write_text(text.replace("../../common/training", SHARED.as_posix()), encoding="utf-8")
    return to


def jal(target):
    return 0x0C000000 | place(target) >> 2 & 0x3FFFFFF


def bcd(n):
    return n // 10 << 4 | n % 10


def msf(lba):
    f = lba + 150
    return bcd(f // 4500) | bcd(f // 75 % 60) << 8 | bcd(f % 75) << 16


def lba_of(word):
    n = [(b >> 4) * 10 + (b & 15) for b in struct.pack("<I", word)[:3]]
    return (n[0] * 60 + n[1]) * 75 + n[2] - 150


class Image:
    """Sectors of a MODE2/2352 image, user data only."""

    def __init__(self, path, mode="r+b"):
        self.f = open(path, mode)
        self.n = Path(path).stat().st_size // 2352

    def read(self, lba, size):
        out = b""
        while len(out) < size:
            self.f.seek(lba * 2352 + 24)
            out += self.f.read(2048)
            lba += 1
        return out[:size]

    def patch(self, lba, off, data):
        while data:
            sec, at = lba + off // 2048, off % 2048
            part = data[:2048 - at]
            self.f.seek(sec * 2352)
            raw = bytearray(self.f.read(2352))
            raw[24 + at:24 + at + len(part)] = part
            fix_sector(raw)
            self.f.seek(sec * 2352)
            self.f.write(raw)
            off, data = off + len(part), data[len(part):]

    def write(self, lba, data):
        """Whole new sectors: header, form 1 data."""
        for i in range(0, len(data), 2048):
            m = msf(lba)
            raw = bytearray(2352)
            raw[0:12] = b"\0" + b"\xff" * 10 + b"\0"
            raw[12:16] = bytes((m & 255, m >> 8 & 255, m >> 16 & 255, 2))
            raw[16:24] = bytes((0, 0, 8, 0)) * 2
            raw[24:24 + 2048] = data[i:i + 2048].ljust(2048, b"\0")
            fix_sector(raw)
            self.f.seek(lba * 2352)
            self.f.write(raw)
            lba += 1
        self.n = max(self.n, lba)
        return lba

    def exe(self):
        """Sector and name of the EXE: first file the volume's root directory has for the boot name."""
        root = self.read(16, 2048)[156:190]
        lba, size = struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0]
        d, o = self.read(lba, size), 0
        while o < size:
            n = d[o]
            if not n:
                o = (o // 2048 + 1) * 2048
                continue
            name = d[o + 33:o + 33 + d[o + 32]][:11].decode("latin1")
            if name in EXES:
                return struct.unpack_from("<I", d, o + 2)[0], name
            o += n
        raise SystemExit("no EXE in the root directory")


def run(*a):
    subprocess.run([str(x) for x in a], check=True)


def symbols(elf, gcc):
    out = subprocess.run([gcc + "nm", str(elf)], check=True, capture_output=True, text=True).stdout
    return {n: int(a, 16) & 0xFFFFFFFF for a, _, n in (x.split() for x in out.splitlines() if len(x.split()) == 3)}


def compile_(src, *defines):
    gcc, o = config.mips_prefix(), OBJ / (Path(src).stem + ".o")
    run(gcc + "gcc", *CFLAGS, *defines, "-I", OBJ, "-I", Path(src).parent, "-I", SHARED, "-c", src, "-o", o)
    return o


def link(name, objs, va, entry, extra="", keep=(), words=""):
    """Everything in one block at va, entry's address (or nothing) as its first word, words behind it."""
    gcc, ld, elf, out = config.mips_prefix(), OBJ / f"{name}.ld", OBJ / f"{name}.elf", OBJ / f"{name}.img"
    head = f"LONG({entry}) {words}" if entry else ""
    ld.write_text(f"""{extra}
SECTIONS {{
  . = 0x{va:08X};
  .img : {{ {head} *(.text .text.*) *(.rodata .rodata.* .data .data.* .sdata .sdata.*) *(.bss .bss.* .sbss .sbss.* COMMON)
    . = ((. + 3) & ~7) + 4; *(.table) . = ALIGN(8); }}
  /DISCARD/ : {{ *(.comment) *(.MIPS.*) *(.reginfo) *(.pdr) *(.gnu.*) *(.note*) }}
}}
""", encoding="utf-8")
    run(gcc + "ld", "-EL", "--gc-sections", "-T", ld, "-e", entry or keep[0], *(x for k in keep for x in ("-u", k)), *objs, "-o", elf)
    run(gcc + "objcopy", "-O", "binary", "-j", ".img", elf, out)
    return out.read_bytes(), symbols(elf, gcc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    a = ap.parse_args()
    OBJ.mkdir(parents=True, exist_ok=True)
    region(Image(a.src, "rb").exe()[1])
    src, resident, refill = sources(), span(*RESIDENT), span(*REFILL)
    fighters, _ = trnlib.read_commands(HERE / "trn_commands.h")
    (OBJ / "trn_commands_packed.h").write_text(trnlib.packed_commands(HERE / "trn_commands.h"), encoding="utf-8")
    (OBJ / "trn_moves.h").write_text(trnlib.moves_header(fighters, MOVES, SLOT_BASE), encoding="utf-8")

    _, res = link("load", [compile_(src / "load.c")], resident[0], "", keep=("trn_load", "trn_battle"))
    res_obj = compile_(src / "pause_res.c")
    pause, _ = link("pause", [compile_(src / "pause.c")], PAUSE_AT, "pause_init", words="list_state = .; LONG(0) list_start = .; LONG(0)")
    assert len(pause) <= PAUSE_ROOM, len(pause)
    obj = compile_(src / "training.c")

    assert Path(a.src).resolve() != Path(a.out).resolve()
    assert not Path(a.out).exists(), f"{a.out} exists: images are never overwritten"
    shutil.copyfile(a.src, a.out)
    im = Image(a.out)
    exe, _ = im.exe()

    def word(va):
        return struct.unpack("<I", im.read(exe + (va - EXE_BASE + EXE_HDR) // 2048, 2048 * 2)[(va - EXE_BASE + EXE_HDR) % 2048:][:4])[0]

    def text(va):
        o = va - EXE_BASE + EXE_HDR
        return im.read(exe + o // 2048, 4096)[o % 2048:].split(b"\0")[0].decode("ascii")

    def poke(va, data):
        im.patch(exe, va - EXE_BASE + EXE_HDR, data)

    for va, old in (*CALLS.values(), REFILL_CALL, MENU_IN_CALL, *((va, PAUSE_CALL) for va in PAUSES)):
        assert word(place(va)) == jal(0x80000000 | (old & 0x3FFFFFF) << 2), f"0x{place(va):08x} is not the code this was written for"

    menu_in, menu_draw = span(*MENU_IN), span(*MENU_DRAW)
    ok = word(menu_in[0] + MENU_OK)
    assert ok in (0x30420040, 0x30420020) and word(place(MENU_DRAW_ENTRY[0])) == place(MENU_DRAW[0]) | 1, "another pause menu"
    names = [text(word(place(MENU_NAMES) + 4 * i)) for i in range(3)]
    names = [f" {n}".ljust(12) for n in names]
    names.insert(1, "COMMAND LIST")
    assert all(len(n) == 12 and n.isascii() for n in names), names

    # behind the last sector with data; the disc ends with END_GAP empty ones again
    lba = im.n
    while not any(im.read(lba - 1, 2048)):
        lba -= 1
    first, table, sizes, sym = lba, b"", set(), {}
    for stage in range(11):
        at = (word(place(FILES) + 8 * (STAGE_FILE + stage) + 4) // 8 + 1) * 8 + 0x1000
        blob, sym = link(f"training{stage:02d}", [obj], OVERLAY + at, "trn_init", f"trn_saved = 0x{res['trn_saved']:08X};")
        sizes.add(len(blob))
        table += struct.pack("<I", msf(lba))
        lba = im.write(lba, blob)
    assert len(sizes) == 1 and max(sizes) <= 14 * 2048, (sizes, "a 15th sector makes the load 50 frames longer (measured)")
    pause_lba = lba
    lba = im.write(lba, pause)
    im.write(lba, bytes(2048 * END_GAP))

    load, res = link("load", [OBJ / "load.o"], resident[0], "", keep=("trn_load", "trn_battle"))
    load = bytearray(load)
    t = res["trn_files"] - resident[0]
    load[t:t + 48] = struct.pack("<I", max(sizes)) + table
    assert len(load) <= resident[1] - resident[0], len(load)
    poke(resident[0], bytes(load).ljust(resident[1] - resident[0], b"\0"))
    for name, (va, _) in CALLS.items():
        poke(place(va), struct.pack("<I", 0x0C000000 | res[name] >> 2 & 0x3FFFFFF))
    hook, hs = link("pause_res", [res_obj], refill[0], "", f"psx_flush_cache = 0x{res['psx_flush_cache']:08X};", keep=("pl_step", "pl_open"))
    t = hs["pl_file"] - refill[0]
    assert (hs["pl_file"] - place(FILES)) % 8 == 0 and len(hook) <= refill[1] - refill[0], len(hook)
    hook = bytearray(hook)
    hook[t:t + 8] = struct.pack("<II", msf(pause_lba), len(pause))
    poke(refill[0], bytes(hook).ljust(refill[1] - refill[0], b"\0"))
    poke(place(REFILL_CALL[0]), bytes(4))
    menu = compile_(src / "pause_menu.c", f"-DPAD_OK=0x{ok & 0xFFFF:X}u", '-DPL_NAMES="' + "\\0".join(names) + '"')
    menu_bytes, extra = [], f"pl_open = 0x{hs['pl_open']:08X}; pl_text = 0x{place(MENU_TEXT):08X};"
    for (spot, end), keep in ((menu_in, ("pl_input", "pl_names")), (menu_draw, ("pl_draw",))):
        name = keep[0]
        code, sym_ = link(name, [menu], spot, "", extra, keep=keep)
        code = code.rstrip(b"\0")
        extra += "".join(f" {k} = 0x{sym_[k]:08X};" for k in keep)
        assert len(code) <= end - spot, (name, len(code), end - spot)
        poke(spot, code.ljust(end - spot, b"\0"))
        menu_bytes.append(f"{len(code)} of {end - spot}")
    for va in PAUSES:
        poke(place(va), struct.pack("<I", 0x0C000000 | hs["pl_step"] >> 2 & 0x3FFFFFF))
    im.f.close()
    cue = Path(a.out).with_suffix(".cue")
    cue.write_text(f'FILE "{Path(a.out).name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n', encoding="ascii")
    # the drivers use US addresses, tools/region.py turns them into those of the image
    moved = [(at, end - at, to) for (at, end), (to, _) in ((RESIDENT, resident), (REFILL, refill), (MENU_IN, menu_in), (MENU_DRAW, menu_draw))]

    def us(va):
        return next((at + va - to for at, size, to in moved if to <= va < to + size), va)
    if REGION is not None:
        own = json.loads(Path(a.src).with_suffix(".region.json").read_text(encoding="utf-8"))
        own["pieces"] = moved + own["pieces"]
        Path(a.out).with_suffix(".region.json").write_text(json.dumps(own), encoding="utf-8")
    notes = Path(a.src).with_suffix(".sync.json")            # the achievement page's symbols, for tests/achsync_scen.py
    if notes.is_file():
        shutil.copyfile(notes, Path(a.out).with_suffix(".sync.json"))
    info = {"module_bytes": sizes.pop(), "resident_bytes": len(load), "first_sector": first, "sectors": lba - first,
            "pause_bytes": len(pause), "pause_resident_bytes": len(hook), "pause_sector": pause_lba,
            "resident": {k: us(res[k]) for k in ("trn_battle", "trn_load", "trn_files", "trn_saved")},
            "offsets": {k: v - (OVERLAY + at) for k, v in sym.items() if v >= OVERLAY}}
    Path(a.out).with_name(Path(a.out).stem + "_trn.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    print(f"[training] module {info['module_bytes']} B x 11 stages in {info['sectors']} sectors from {first}, "
          f"{info['resident_bytes']} of {resident[1] - resident[0]} B resident; "
          f"pause list {len(pause)} of {PAUSE_ROOM} B, {len(hook)} of {refill[1] - refill[0]} B resident, "
          f"pause menu {' and '.join(menu_bytes)} B")


if __name__ == "__main__":
    main()
