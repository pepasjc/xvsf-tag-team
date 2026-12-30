"""Put the training mode and the command list of the house ports into an image of the tag hack.

    python games/mvc/tools/training/build.py IN.bin OUT.bin

IN is a finished image (2 MB or combined, built with --typesel) and stays as it is. OUT is a copy with
  * load.c in unused code of the EXE (docs/CODESPACE.md), its call, and the row COMMAND LIST of the pause menu;
  * stage.c in the file of the training stage, which nothing but TRAINING and the fight with Onslaught loads, in the
    place of the game's own displays for TRAINING;
  * training.c, which stage.c reads while a TRAINING fight is announced, and pause.c, read when the list is asked for in
    the pause of another mode: both in DMY0.DAT, an empty file of 1 MB in front of the music (BGM.XA), where the drive
    goes next.
The addresses here and in the sources are those of the US executable. For an image of the Japanese disc they are
mapped by tools/regionmap.py, which reads work/us_mvc and work/jp_mvc (below XV_PORT_ROOT, if that is set).
No fight of another mode reads a sector or runs an instruction more. games/mvc/docs/TRAINING.md describes the mode.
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
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "common" / "training"), str(HERE)]
import trnlib  # noqa: E402
from mkdisc import fix_sector  # noqa: E402
from moves import moves  # noqa: E402
from pepa.core import config  # noqa: E402

SHARED = ROOT / "common" / "training"
OBJ = ROOT / "games" / "mvc" / "work" / "training"
EXE_BASE, EXE_HDR = 0x80010000, 0x800
EXES = "SLUS_010.59", "SLPS_023.68"
FILES = 0x800255E4                      # the game's file table: MSF, size
SLOT_BASE = 0x1A8
PARTS = {0: (0x80019160, 236), 1: (0x8002FA78, 132), 2: (0x8001409C, 136),      # load.c, in functions nobody calls
         3: (0x80029F44, 160), 4: (0x8002A134, 56)}     # and in place of parts of the pause menu: its display, the choice of a row
GAME = {"game_loadfile": 0x80024800, "game_flush": 0x8001ABA8, "game_xa": 0x80087608, "game_cd": 0x80014844, "game_text": 0x80020F10,
        "game_flip": 0x80022A0C, "game_confirm": 0x800863A4}        # functions load.c calls
STAGE, STAGE_BASE = 9, 0x8009DFCC       # number in the file table and address of the training stage's file
STAGE_GAME = {"game_flush": 0x8001ABA8, "cd_sync": 0x800147DC, "cd_flush": 0x80015D60, "cd_readycb": 0x80014830, "cd_controlf": 0x80014980,
              "cd_getsector": 0x80014C20, "cd_inttopos": 0x80014CA4, "cd_postoint": 0x80014DA8}     # functions stage.c calls
# The game's calls into that file, as it is on every disc: the setup of a training fight, an empty function every frame,
# the two displays, what follows them
STAGE_CALLS = {"init": 0x80046038, "frame": 0x80046160, "display1": 0x80050474, "display2": 0x8005047C, "end": 0x8004FA70}
PAUSE = (0x80092C40, 0x80095440)         # 5 sectors: the game reads whole ones; load.c uses the end of the 6th
SECTORS = 12                            # of a training module: the game reads whole ones
REC = 5 * 600 * 2                       # recordings: 5 slots of 600 frames
# Places of the training module and of its recordings (stage.c)
TRAINING = [((0x801EB200, 0x801F4800), 0x801F4800), ((0x8015B900, 0x80161D00), 0x801EB200), ((0x801F8600, 0x801FEA00), 0x8014E500)]
HOOKS = {"trn_pause_hook": (0x8002A408, 0x80087608)}    # the game's call in every frame of the pause
WORDS = {0x8002A1B8: (0x28420003, 0x28420004),          # the cursor of the pause menu: slti v0,v0,3 and li v0,2, for 4 rows
         0x8002A1BC: (0x~~~~~~~~, 0x~~~~~~~~)}
DISC_FILE, DISC_TAIL = "DMY0.DAT", 2    # the modules end 2 sectors before this file does
CFLAGS = ["-EL", "-mips1", "-mabi=32", "-mno-abicalls", "-fno-pic", "-G0", "-msoft-float", "-Os", "-ffreestanding", "-fno-builtin",
          "-fomit-frame-pointer", "-fno-strict-aliasing", "-ffunction-sections", "-fdata-sections",
          "-Wall", "-Wextra", "-Wno-unused-function", "-Werror", "-std=gnu11"]


REGION = None                           # regionmap.RegionMap for another region's image


def place(va):
    """Address in the image's executable; above it every region is the same."""
    if REGION is None or not 0x80010000 <= va < 0x8009DFE0:
        return va
    if va == PAUSE[1]:                  # the end of a span, and not the start of what follows it
        return place(PAUSE[0]) + PAUSE[1] - PAUSE[0]
    from regionmap import Unmapped
    for ask in (REGION.entry, REGION.data):
        try:
            return ask(va)[0]
        except Unmapped as e:
            why = e
    raise SystemExit(f"{why}: no place for it on this disc")


def region(serial):
    global REGION
    if serial == "SLUS_010.59":
        return ROOT / "games/mvc/disc" / serial
    os.environ["XV_PORT_GAME"] = "mvc"
    os.environ.setdefault("XV_PORT_ROOT", str(ROOT))
    import regiongame
    import regionmap
    REGION = regionmap.get("jp")
    exe = Path(regiongame.files("jp")) / serial
    return exe


def sources():
    """The folder to compile: this one, or a copy with the other region's addresses."""
    if REGION is None:
        return HERE
    to = OBJ / "region"
    to.mkdir(parents=True, exist_ok=True)
    for f in [*HERE.glob("*.c"), *HERE.glob("*.h")]:
        text = re.sub(r"0x(80[01][0-9A-Fa-f]{5})", lambda m: f"0x{place(int(m[1], 16)):08X}", f.read_text(encoding="utf-8"))
        (to / f.name).write_text(text.replace("../../../../common/training", SHARED.as_posix()), encoding="utf-8")
    return to


def bcd(n):
    return n // 10 << 4 | n % 10


def lba_of(word):
    n = [(b >> 4) * 10 + (b & 15) for b in struct.pack("<I", word)[:3]]
    return (n[0] * 60 + n[1]) * 75 + n[2] - 150


def msf(lba):
    f = lba + 150
    return bcd(f // 4500) | bcd(f // 75 % 60) << 8 | bcd(f % 75) << 16


class Image:
    """Sectors of a MODE2/2352 image, user data only."""

    def __init__(self, path, mode="r+b"):
        self.f = open(path, mode)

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

    def find(self, data):
        """Sectors with this data."""
        out, n = [], 0
        self.f.seek(0)
        while block := self.f.read(2352 * 4096):
            for i in range(0, len(block), 2352):
                if block[i + 24:i + 2072] == data:
                    out.append(n + i // 2352)
            n += len(block) // 2352
        return out

    def file(self, *names):
        """Sector, size and name of the first of the files the volume's root directory has."""
        root = self.read(16, 2048)[156:190]
        lba, size = struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0]
        d, o = self.read(lba, size), 0
        while o < size:
            n = d[o]
            if not n:
                o = (o // 2048 + 1) * 2048
                continue
            name = d[o + 33:o + 33 + d[o + 32]][:11].decode("latin1").partition(";")[0]
            if name in names:
                return struct.unpack_from("<I", d, o + 2)[0], struct.unpack_from("<I", d, o + 10)[0], name
            o += n
        raise SystemExit(f"not in the root directory: {names}")


def run(*a):
    subprocess.run([str(x) for x in a], check=True)


def symbols(elf, gcc):
    out = subprocess.run([gcc + "nm", str(elf)], check=True, capture_output=True, text=True).stdout
    return {n: int(a, 16) & 0xFFFFFFFF for a, _, n in (x.split() for x in out.splitlines() if len(x.split()) == 3)}


def compile_(src, defines=()):
    gcc, o = config.mips_prefix(), OBJ / (Path(src).stem + ".o")
    run(gcc + "gcc", *CFLAGS, *defines, "-I", OBJ, "-I", sources(), "-I", SHARED, *(["-DJAPANESE_DISC"] if REGION else []), "-c", src, "-o", o)
    return o


def link(name, objs, body, entries, extra=""):
    """[(symbol values)], objcopy per section. body: linker script text of the sections."""
    gcc, ld, elf = config.mips_prefix(), OBJ / f"{name}.ld", OBJ / f"{name}.elf"
    ld.write_text(f"""{extra}
SECTIONS {{
{body}
  /DISCARD/ : {{ *(.comment) *(.MIPS.*) *(.reginfo) *(.pdr) *(.gnu.*) *(.note*) }}
}}
""", encoding="utf-8")
    run(gcc + "ld", "-EL", "--gc-sections", "-T", ld, "-e", entries[0], *[x for e in entries for x in ("-u", e)], *objs, "-o", elf)
    return elf, symbols(elf, gcc)


def section(elf, name):
    out = OBJ / (elf.stem + name + ".img")
    run(config.mips_prefix() + "objcopy", "-O", "binary", "-j", name, elf, out)
    return out.read_bytes()


def resident():
    body = "\n".join(f"  . = 0x{place(at):08X};\n  .p{n} : {{ *(.part{n}) *(.data{n}) }}" for n, (at, _) in sorted(PARTS.items(), key=lambda p: p[1]))
    elf, sym = link("load", [compile_(sources() / "load.c", ["-fno-toplevel-reorder"])], body, ["trn_pause_hook", "trn_menu", "trn_row", "trn_files", "trn_saved"],
                    "\n".join(f"{n} = 0x{place(a):08X};" for n, a in GAME.items()))
    parts = {n: section(elf, f".p{n}") for n in PARTS}
    for n, (_, size) in PARTS.items():
        assert len(parts[n]) <= size, f"load.c part {n}: {len(parts[n])} of {size} B"
    assert (sym["trn_files"] - place(FILES)) % 8 == 0
    assert f"0x{sym['trn_files']:08X}" in (sources() / "load.c").read_text(encoding="utf-8"), f"OWN_FILE: the table is at 0x{sym['trn_files']:08X}"
    return parts, sym


def module(name, obj, span, entry, defs, head=""):
    at, end = span
    body = f"""  . = 0x{at:08X};
  .img : {{ LONG(0x{trnlib.MAGIC:X}) LONG({entry}) {head} *(.text .text.*) *(.rodata .rodata.*) trn_vars = .; *(.data .data.* .sdata .sdata.*)
    *(.bss .bss.* .sbss .sbss.* COMMON) . = ALIGN(4); }}"""
    elf, syms = link(name, [obj], body, [entry], "\n".join(f"{n} = 0x{v:08X};" for n, v in defs.items()))
    blob = section(elf, ".img")
    assert at + len(blob) <= end, f"{name}: {len(blob)} of {end - at} B"
    return blob, syms


def stage(stock):
    """stage.c for the places in the stage's file: [(address, bytes)], symbols."""
    at = {}
    for n, va in STAGE_CALLS.items():
        word = struct.unpack_from("<I", stock, place(va) - EXE_BASE + EXE_HDR)[0]
        assert word >> 26 == 3, f"0x{place(va):08x} is not a call"
        at[n] = 0x80000000 | (word & 0x3FFFFFF) << 2
    assert at["display1"] < at["display2"] < at["end"] and at["end"] - at["display1"] < 2048
    first, second = at["display1"] + 8, at["display2"] + 8      # behind "jr ra, nop"
    obj = compile_(sources() / "stage.c", ["-I", HERE, f"-DTRN_SECTORS={SECTORS}u"] + [f"-DTRN_AT_{i}=0x{span[0]:X}u" for i, (span, _) in enumerate(TRAINING)])
    elf, sym = link("stage", [obj], f"  . = 0x{first:08X};\n  .first : {{ *(.first) }}\n"
                    f"  . = 0x{second:08X};\n  .img : {{ *(.text .text.*) *(.rodata .rodata.* .data .data.*) . = ALIGN(4); }}",
                    ["stage_enter", "stage_frame", "stage_files"], "\n".join(f"{n} = 0x{a:08X};" for n, a in
                    [*((n, place(a)) for n, a in STAGE_GAME.items()), ("game_training_init", at["init"])]))
    code, code2 = section(elf, ".first"), section(elf, ".img")
    room, room2 = at["display2"] - first, at["end"] - second
    assert len(code) <= room and len(code2) <= room2, f"stage.c: {len(code)} of {room} B, {len(code2)} of {room2} B"
    back = struct.pack("<II", 0x03E00008, 0)
    print(f"[training] in the stage's file {len(code)} of {room} and {len(code2)} of {room2} B")
    return [(at["display1"], back), (first, code), (at["display2"], back), (second, code2),
            (at["frame"], struct.pack("<II", 0x08000000 | sym["stage_frame"] >> 2 & 0x3FFFFFF, 0))], sym


def patch_stage(im, table, stock_table, parts):
    """The stage's file with parts in it, where the image has it: the game's file or the packed copy of it
    (games/mvc/tools/tagload/stagez.py), and the same file again next to the data for 8 MB."""
    (now, size), (was, raw_size) = (struct.unpack_from("<II", t, STAGE * 8) for t in (table, stock_table))
    raw = bytearray(im.read(lba_of(was), raw_size + 2047 & ~2047))
    old = bytes(raw)
    for va, data in parts:
        raw[va - STAGE_BASE:va - STAGE_BASE + len(data)] = data
    if now == was:
        was, new = old, bytes(raw)
    else:
        sys.path.insert(0, str(ROOT / "games/mvc/tools/tagload"))
        import stagez
        cf = ["-mips1", "-G0", "-mno-abicalls", "-fno-pic"]             # mktag.py's
        packed, new = (stagez.copies([r], config.mips_prefix(), cf)[0] for r in (old, bytes(raw)))
        was = im.read(lba_of(now), size)
        assert was[2048:] == packed[2048:], "the stage's file is not the packed copy of the game's"
        assert len(new) == len(was), f"the packed stage has {len(new)} B, {len(was)} before"
        # The first sector is code. In the words that hold an address, the image has the ones of its region
        own = [i for i in range(0, 2048, 4) if was[i:i + 4] != packed[i:i + 4]]
        assert len(own) <= 2 and all(new[i:i + 4] == packed[i:i + 4] for i in own), "other code in the packed stage"
        for i in own:
            new = new[:i] + was[i:i + 4] + new[i + 4:]
    places = [n for n in im.find(was[:2048]) if im.read(n, len(was)) == was]
    assert lba_of(now) in places
    for n in places:
        im.patch(n, 0, new)
    print(f"[training] the stage's file at {places}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", nargs="?")
    ap.add_argument("out", nargs="?")
    a = ap.parse_args()
    OBJ.mkdir(parents=True, exist_ok=True)
    stock = ROOT / "games/mvc/disc/SLUS_010.59"
    if a.src:
        f = Image(a.src, "rb")
        stock = region(f.file(*EXES)[2])
        f.f.close()
    stock = stock.read_bytes()
    fighters, _ = trnlib.read_commands(HERE / "trn_commands.h")
    (OBJ / "trn_commands_packed.h").write_text(trnlib.packed_commands(HERE / "trn_commands.h"), encoding="utf-8")
    (OBJ / "trn_moves.h").write_text(trnlib.moves_header(fighters, moves(fighters), SLOT_BASE), encoding="utf-8")
    parts, res = resident()
    saved = {"trn_saved": res["trn_saved"]}
    obj = compile_(sources() / "training.c")
    blobs = {f"training{i}": module(f"training{i}", obj, span, "trn_init", saved | {"trn_rec": rec})
             for i, (span, rec) in enumerate(TRAINING)}
    for n, (blob, _) in blobs.items():
        assert len(blob) <= SECTORS * 2048, f"{n}: {len(blob)} B, more than {SECTORS} sectors"
    obj = compile_(sources() / "pause.c")
    blobs["pause"] = module("pause", obj, tuple(map(place, PAUSE)), "list_open", saved)
    in_stage, stage_sym = stage(stock)
    room = [end - at for (at, end), _ in TRAINING] + [PAUSE[1] - PAUSE[0]]
    print("[training] " + ", ".join(f"{n} {len(b)} of {r} B" for (n, (b, _)), r in zip(blobs.items(), room)) + ", resident " + " + ".join(f"{len(p)}/{PARTS[n][1]}" for n, p in parts.items()))
    if not a.out:
        return

    assert Path(a.src).resolve() != Path(a.out).resolve()
    assert not Path(a.out).exists(), f"{a.out} exists: images are never overwritten"
    part = Path(a.out).with_suffix(".part")     # gets its name when it is complete
    shutil.copyfile(a.src, part)
    im = Image(part)
    exe = im.file(*EXES)[0]

    def peek(va, size):
        at = va - EXE_BASE + EXE_HDR
        return im.read(exe + at // 2048, at % 2048 + size)[at % 2048:]

    def poke(va, data):
        im.patch(exe, va - EXE_BASE + EXE_HDR, data)

    places = {n: (place(at), size) for n, (at, size) in PARTS.items()}
    for at, size in places.values():
        assert peek(at, size) == stock[at - EXE_BASE + EXE_HDR:][:size], f"0x{at:08x} is in use in this image"
    words = {place(va): (0x0C000000 | place(old) >> 2 & 0x3FFFFFF, 0x0C000000 | res[n] >> 2 & 0x3FFFFFF)
             for n, (va, old) in HOOKS.items()}
    words |= {place(va): w for va, w in WORDS.items()}
    assert [place(va) - places[4][0] for va in (0x8002A16C, 0x8002A1B8, 0x8002A1DC)] == [0x38, 0x84, 0xA8], "another pause menu"
    for va, (old, _) in words.items():
        assert struct.unpack("<I", peek(va, 4))[0] == old, f"0x{va:08x} is not the code this was written for"

    at, size, _ = im.file(DISC_FILE)
    sectors = {n: len(b) + 2047 >> 11 for n, (b, _) in blobs.items()}
    first = lba = at + size // 2048 - DISC_TAIL - sum(sectors.values())
    assert first >= at and not any(im.read(first, sum(sectors.values()) * 2048)), f"{DISC_FILE} is in use in this image"
    where = {}
    for n, (blob, _) in blobs.items():
        im.patch(lba, 0, blob)
        where[n] = msf(lba)
        lba += sectors[n]
    table = struct.pack("<II", where["pause"], len(blobs["pause"][0]))
    files = struct.pack("<3I", *(where[f"training{i}"] for i in range(3)))
    va, code = in_stage[3]
    at = stage_sym["stage_files"] - va
    in_stage[3] = va, code[:at] + files + code[at + len(files):]
    patch_stage(im, peek(place(FILES), 8 * STAGE + 8), stock[place(FILES) - EXE_BASE + EXE_HDR:], in_stage)
    poke(place(STAGE_CALLS["init"]), struct.pack("<I", 0x0C000000 | stage_sym["stage_enter"] >> 2 & 0x3FFFFFF))
    at = res["trn_files"] - places[1][0]
    parts[1] = parts[1][:at] + table + parts[1][at + len(table):]
    for n, (at, size) in places.items():
        poke(at, parts[n].ljust(size, b"\0"))
    for va, (_, new) in words.items():
        poke(va, struct.pack("<I", new))
    im.f.close()
    os.replace(part, a.out)
    cue = Path(a.out).with_suffix(".cue")
    cue.write_text(f'FILE "{Path(a.out).name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n', encoding="ascii")
    # the drivers use US addresses, tools/region.py turns them into those of the image
    moved = [(at, size, place(at)) for at, size in (*PARTS.values(), (PAUSE[0], PAUSE[1] - PAUSE[0]))]

    def us(va):
        return next((at + va - to for at, size, to in moved if to <= va < to + size), va)
    if REGION is not None:
        own = json.loads(Path(a.src).with_suffix(".region.json").read_text(encoding="utf-8"))
        own["pieces"] += moved
        Path(a.out).with_suffix(".region.json").write_text(json.dumps(own), encoding="utf-8")
    info = {"bytes": {n: len(b) for n, (b, _) in blobs.items()}, "first_sector": first, "sectors": lba - first,
            "resident": {k: us(v) for k, v in res.items() if k.startswith("trn_")}, "stage": {k: v for k, v in stage_sym.items() if "stage_" in k or k == "s_cd"},
            "symbols": {n: {k: us(v) for k, v in s.items()} for n, (_, s) in blobs.items()}}
    Path(a.out).with_name(Path(a.out).stem + "_trn.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    print(f"[training] {lba - first} sectors from {first}: {a.out}")


if __name__ == "__main__":
    main()
