"""Put the training mode of the house ports into an image of the tag hack.

    python tools/training/build.py IN.bin OUT.bin

IN is an image of tools/ap8/mkap8.py or tools/tagload/mktag.py and stays as it is. OUT is a copy with
  * training.c in DAT/TRA.ARC, TRA_APOL.ARC and TRA_APOR.ARC, in the place of the game's own training menu, its key
    recorder and the zero bytes between the variables of the training stage: the disc file keeps its size and the
    game reads it as before;
  * the EXE's calls of that menu, all of them reached in TRAINING only, pointed at the new code;
  * pause_res.S and pause_menu.c in the EXE, over the game's PAUSE screen and pause menu (the row COMMAND LIST), and
    pause.c behind the last used sector of the disc: the command list in the pause of the other modes, read when it is
    opened.
No other mode reads a sector or runs an instruction more in a fight. docs/TRAINING.md describes the mode.

An image of the Japanese disc (SLPS_019.15) works the same way: the addresses here and in the sources are US ones and get
mapped by tools/regionmap.py, which reads work/us_mshvsf and work/jp_mshvsf (below XV_PORT_ROOT, if that is set).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SHARED = ROOT / "common" / "training"
sys.path[:0] = [str(ROOT / "tools"), str(SHARED), str(HERE)]
import trnlib  # noqa: E402
from iso import Disc  # noqa: E402
from mkdisc import fix_sector  # noqa: E402
from moves import MOVES  # noqa: E402
from pepa.systems.ps1 import hooks_build  # noqa: E402

OBJ = HERE.parents[1] / "work" / "trn" / "obj"
EXES = "SLUS_007.93", "SLPS_019.15"
EXE_BASE, EXE_HDR, EXE_END = 0x80010000, 0x800, 0x800947BC
STAGE_FILES = ("DAT/TRA.ARC", "DAT/TRA_APOL.ARC", "DAT/TRA_APOR.ARC")
STAGE_BASE = 0x800947BC                 # address of byte 0 of the files' first entry's archive
SLOT_BASE = 0x178
SPANS = [(0x800A0D78, 0x800A4D78),      # work area of the super moves' backgrounds; training.c work_area() gives them another
         (0x800974E8, 0x80099108),      # key recorder's buffer
         (0x800949D8, 0x80096134)]     # training menu, recorder, displays (stock code)
STOCK_CODE = SPANS[2]
CALLS = {                               # EXE: address of the call: (stock target, new one)
    0x8005183C: (0x80095750, "trn_init"), 0x8002E72C: (0x800953CC, "trn_dummy"),
    0x800458D8: (0x80094D68, "trn_damage"), 0x800463D0: (0x80094D68, "trn_damage"),
    0x8002E784: (0x80094DBC, "trn_none"), 0x8002EFD0: (0x800950D4, "trn_none"), 0x80048210: (0x80094D00, "trn_none"),
    0x80048244: (0x80094DAC, "trn_none"), 0x80051A2C: (0x8009562C, "trn_none"), 0x80051A38: (0x8009562C, "trn_none"),
    0x80051A40: (0x80094B54, "trn_none")}

REFILL = (0x8002E70C, 0x26100001)       # addiu s0,s0,1: the gauge of a training fight fills by itself. NORMAL is as in a fight
SCREEN = (0x80029900, 0x80029A00)       # the PAUSE screen, its table entry and that of the game's choices
SCREEN_SHA1 = "b5b78306e65394f314d311309ae6ccd6996b2e06"
STATES = 0x~~~~~~~~, (0x~~~~~~~~, 0x~~~~~~~~)
MENU_STATE = 0x80029A00
MENU = (0x80029404, 0x800296BC)         # the pause menu: its two pictures and its input, as the game or exopt.py has them
MENU_CALLS = {0x80029A00: "pause_menu", 0x80029830: "pause_question"}
MENU_ROWS = 0x340F0000                  # opts.S: ori t7, zero, <rows of the menu>
GAME_CALLS = {"fn_text": 0x80022E20, "fn_pressed": 0x8002370C, "fn_cd": 0x80014B34, "fn_read": 0x80024554,
              "fn_flush_arena": 0x80083A2C, "fn_sfx": 0x8007B2CC, "fn_confirm": 0x8007BDCC}
PAD_OK, PAD_BACK = 0x80029750, 0x800297CC               # andi v0, v0, <button>: confirm and cancel, in the question's input
LIST = {k: int(v, 16) for k, v in re.findall(r"#define (LIST_\w+)\s+(0x\w+)", (HERE / "pause.h").read_text())}
FREE = (0x800105AC, 0x800105F8)         # zero bytes behind the strings of RANDOM and TEAM VERSUS
SETTINGS = 0x800105D8                   # training.c's, behind the words of pause.h
FILE_TABLE = 0x800247DC                 # the game's files: place, size
HINT, NAME = b"SELECT: MENU\0", b"COMMAND LIST\0"
FLUSH_CACHE = bytes.fromhex("010004240c000000a0000a2409f8400144000924")   # of flushcache in tools/tagload/glue.S
END_GAP = 150                           # empty sectors tools/tagload/mktag.py ends the image with (read-ahead)


REGION = None                           # regionport.ExeMap for another region's image


def place(va):
    """Address in the image's executable; above it every region is the same."""
    if REGION is None or not EXE_BASE < va < EXE_END:
        return va
    if LIST["LIST_FILE"] <= va <= LIST["LIST_NAME"]:        # the file's entry is read as one of the table's: whole entries from it
        return va + (REGION.addr(FILE_TABLE, "d")[0] - va) % 8 - (FILE_TABLE - va) % 8
    from regionport import Unmapped
    try:                                                    # what the game's code refers to comes before what lies around it
        return REGION.addr(va, "d")[0]
    except Unmapped as e:
        raise SystemExit(f"{e}: no place for it on this disc") from None


def span(at, end):
    """A range the build writes: it must be as long on this disc."""
    assert place(end) - place(at) == end - at, f"0x{at:08x}-0x{end:08x} has another length on this disc"
    return place(at), place(end)


def region(serial):
    """The stock executable of the image's region; from here on place() and sources() answer for it."""
    global REGION
    REGION = None
    if serial == EXES[0]:
        return None
    os.environ["XV_PORT_GAME"] = "mshvsf"
    os.environ.setdefault("XV_PORT_ROOT", str(ROOT))
    import regiongame
    import regionport
    REGION = regionport.ExeMap("jp")
    return (Path(regiongame.files("jp")) / serial).read_bytes()


def sources():
    """The folder to compile: this one, or a copy with the other region's addresses."""
    if REGION is None:
        return HERE
    to = OBJ / "region"
    to.mkdir(parents=True, exist_ok=True)
    for f in [*HERE.glob("*.c"), *HERE.glob("*.h"), *HERE.glob("*.S")]:
        text = re.sub(r"0x(80[01][0-9A-Fa-f]{5})", lambda m: f"0x{place(int(m[1], 16)):08X}", f.read_text(encoding="utf-8"))
        (to / f.name).write_text(text.replace("../../../../common/training", SHARED.as_posix()), encoding="utf-8")
    return to


def jal(to):
    return struct.pack("<I", 0x0C000000 | to >> 2 & 0x3FFFFFF)


def msf(lba):
    f = lba + 150
    return bytes(n // 10 << 4 | n % 10 for n in (f // 4500, f // 75 % 60, f % 75))


class Image:
    """User data of the files of a MODE2/2352 image."""

    def __init__(self, path):
        self.files = {f.upper(): lba for f, lba, _, _ in Disc(str(path)).walk()}
        self.f = open(path, "r+b")
        self.n = Path(path).stat().st_size // 2352

    def sector(self, lba):
        self.f.seek(lba * 2352)
        return bytearray(self.f.read(2352))

    def append(self, data):
        """Put data behind the last used sector and keep the empty ones at the end. Returns its sector."""
        count, first = -(-len(data) // 2048), self.n - END_GAP
        assert not any(any(self.sector(first + i)[24:2072]) for i in range(END_GAP)), "the end of the image is not empty"
        blank = self.sector(self.n - 1)
        for i in range(END_GAP + count):
            raw, lba = blank[:], first + i
            raw[12:15] = msf(lba)
            raw[24:2072] = data[i * 2048:(i + 1) * 2048].ljust(2048, b"\0")
            fix_sector(raw)
            self.f.seek(lba * 2352)
            self.f.write(raw)
        self.n += count
        return first

    def read(self, name, off, size):
        out, lba, off = b"", self.files[name] + off // 2048, off % 2048
        while len(out) < size:
            self.f.seek(lba * 2352 + 24 + off)
            out += self.f.read(min(2048 - off, size - len(out)))
            lba, off = lba + 1, 0
        return out

    def write(self, name, off, data):
        lba, off = self.files[name] + off // 2048, off % 2048
        while data:
            part = data[:2048 - off]
            self.f.seek(lba * 2352)
            raw = bytearray(self.f.read(2352))
            raw[24 + off:24 + off + len(part)] = part
            fix_sector(raw)
            self.f.seek(lba * 2352)
            self.f.write(raw)
            lba, off, data = lba + 1, 0, data[len(part):]


def compile_training():
    """[(address, bytes)] of the module and its symbols."""
    OBJ.mkdir(parents=True, exist_ok=True)
    fighters, _ = trnlib.read_commands(HERE / "trn_commands.h")
    (OBJ / "trn_commands_packed.h").write_text(trnlib.packed_commands(HERE / "trn_commands.h"), encoding="utf-8")
    (OBJ / "trn_moves.h").write_text(trnlib.moves_header(fighters, MOVES, SLOT_BASE), encoding="utf-8")
    names, src = sorted({n for _, n in CALLS.values()}), sources()
    chunks, syms = hooks_build.compile_spanned_blob(
        [(str(src / "training.c"), "-Os")], spans=SPANS, out_dir=str(OBJ), includes=[str(OBJ), str(src), str(SHARED)],
        keep_syms=[*names, "trn_out"], entry="trn_init", name="training", allow_psio_unsafe=True)
    print(f"[training] {sum(len(b) for _, b in chunks)} of {sum(b - a for a, b in SPANS)} B, "
          + ", ".join(f"0x{va:08x}+{len(b)}" for va, b in chunks))
    return chunks, syms


def compile_pause(flush_cache, ok, back):
    """The PAUSE screen and the pause menu for the EXE, the menu's symbols, and the list program."""
    src = sources()
    made, out = {}, {}
    for name, files, room, keep in (("screen", ["pause_res.S"], SCREEN, ["pause_screen"]), ("menu", ["pause_menu.c"], MENU, ["pause_menu", "pause_question"]),
                                    ("list", ["pause.c"], (LIST["LIST_AT"], LIST["LIST_END"]), ["pause_open"])):
        at = span(*room)
        chunks, syms = hooks_build.compile_spanned_blob(
            [(str(src / f), "-Os") for f in files], spans=[at], out_dir=str(OBJ / name), name=name, keep_syms=keep, entry=keep[0],
            includes=[str(OBJ), str(src), str(SHARED)], defines=[f"PAD_OK=0x{ok:X}u", f"PAD_BACK=0x{back:X}u"],
            symbols={"fn_flush_cache": flush_cache, **{k: place(v) for k, v in GAME_CALLS.items()}} if name == "menu" else {},
            allow_psio_unsafe=True)
        out[name], made[name] = chunks[0][1], syms
    assert made["screen"]["pause_screen"] == span(*SCREEN)[0] and made["list"]["pause_open"] == span(LIST["LIST_AT"], LIST["LIST_END"])[0], "not first in its place"
    print(f"[pause] screen {len(out['screen'])} of {SCREEN[1] - SCREEN[0]} B, menu {len(out['menu'])} of {MENU[1] - MENU[0]} B, "
          f"list {len(out['list'])} of {LIST['LIST_END'] - LIST['LIST_AT']} B")
    return out["screen"], out["menu"], made["menu"], out["list"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    a = ap.parse_args()
    disc = {f.upper() for f, _, _, _ in Disc(a.src).walk()}
    exe_name = next(n for n in EXES if n in disc)
    stock = region(exe_name)
    chunks, syms = compile_training()
    assert Path(a.src).resolve() != Path(a.out).resolve()
    assert not Path(a.out).exists(), f"{a.out} exists: images are never overwritten"
    shutil.copyfile(a.src, a.out)
    im = Image(a.out)
    for name in STAGE_FILES:
        for lo, hi in SPANS:
            old = im.read(name, lo - STAGE_BASE, hi - lo)
            assert (lo, hi) == STOCK_CODE or not any(old), f"{name} 0x{lo:08x}: not empty"
        assert im.read(name, STOCK_CODE[0] - STAGE_BASE, 4) == im.read(STAGE_FILES[0], STOCK_CODE[0] - STAGE_BASE, 4)
    for name in STAGE_FILES:
        im.write(name, STOCK_CODE[0] - STAGE_BASE, bytes(STOCK_CODE[1] - STOCK_CODE[0]))
        for va, data in chunks:
            im.write(name, va - STAGE_BASE, data)
    for va, (old, new) in CALLS.items():
        off = place(va) - EXE_BASE + EXE_HDR
        assert im.read(exe_name, off, 4) == jal(old), f"0x{va:08x} is not the call this was written for"
        im.write(exe_name, off, jal(syms[new]))
    exe = lambda va, size: im.read(exe_name, place(va) - EXE_BASE + EXE_HDR, size)
    put = lambda va, data: im.write(exe_name, place(va) - EXE_BASE + EXE_HDR, data)
    word = lambda va: struct.unpack("<I", exe(va, 4))[0]
    assert word(REFILL[0]) == REFILL[1]
    put(REFILL[0], bytes(4))
    whole = exe(EXE_BASE, 0x68000)
    at = whole.find(FLUSH_CACHE)
    assert at > 0 and whole.find(FLUSH_CACHE, at + 4) < 0
    ok, back = word(PAD_OK), word(PAD_BACK)
    assert ok >> 16 == back >> 16 == 0x3042, "the question's input is not the one this was written for"
    screen, menu, names, code = compile_pause(EXE_BASE + at - 8, ok & 0xFFFF, back & 0xFFFF)
    old = exe(MENU[0], MENU[1] - MENU[0])
    for va in MENU_CALLS:
        to = word(va)
        assert to >> 26 == 3 and place(MENU[0]) <= (0x80000000 | (to & 0x3FFFFFF) << 2) < place(MENU[1]), f"0x{va:08x} does not call the pause menu"
    more = [w - MENU_ROWS for w in struct.unpack(f"<{len(old) // 4}I", old) if w >> 16 == MENU_ROWS >> 16]
    assert all(n == 3 for n in more), f"the pause menu has {max(more)} rows: --nosmrow and no --frameskip"
    put(MENU[0], menu.ljust(len(old), b"\0"))
    for va, name in MENU_CALLS.items():
        put(va, jal(names[name]))
    old = exe(SCREEN[0], SCREEN[1] - SCREEN[0])
    was = stock and stock[place(SCREEN[0]) - EXE_BASE + EXE_HDR:][:len(old)]
    assert old == was if stock else hashlib.sha1(old).hexdigest() == SCREEN_SHA1, "the PAUSE screen is not the one this was written for: " + hashlib.sha1(old).hexdigest()
    assert (word(STATES[0]), word(STATES[0] + 4)) == tuple(place(v) for v in STATES[1])
    put(SCREEN[0], screen.ljust(len(old), b"\0"))
    put(STATES[0] + 4, struct.pack("<I", place(MENU_STATE)))
    whole = code.rstrip(b"\0")
    assert len(whole) <= 0x4000, "the sectors would reach behind the arena"
    lba = im.append(whole)
    free = place(FREE[1] - 1) + 1 - EXE_BASE + EXE_HDR
    im.write(exe_name, free - (FREE[1] - FREE[0]), bytes(FREE[1] - FREE[0]))
    put(LIST["LIST_FILE"], msf(lba) + b"\0" + struct.pack("<I", len(whole)))
    assert LIST["LIST_HINT"] + len(HINT) <= LIST["LIST_NAME"] and LIST["LIST_NAME"] + len(NAME) <= SETTINGS
    put(LIST["LIST_HINT"], HINT)
    put(LIST["LIST_NAME"], NAME)
    im.f.close()
    out = Path(a.out)
    out.with_suffix(".cue").write_text(f'FILE "{out.name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n', encoding="ascii")
    info = {"chunks": [[va, len(b)] for va, b in chunks], "symbols": {k: v for k, v in syms.items() if v >= 0x80094000}}
    for x in (".patches.json", ".tldir.json", ".sync.json"):        # what the tests know about the image
        if (notes := Path(a.src).with_suffix(x)).is_file():
            shutil.copyfile(notes, out.with_suffix(x))
    notes = Path(a.src).with_suffix(".region.json")
    if REGION is not None and notes.is_file():      # the tests use US addresses, tools/region.py turns them into those of the image
        own = json.loads(notes.read_text(encoding="utf-8"))
        own["pieces"] += [[LIST["LIST_FILE"], SETTINGS - LIST["LIST_FILE"], place(LIST["LIST_FILE"])],
                          *([a, b - a, place(a)] for a, b in (SCREEN, MENU))]
        out.with_suffix(".region.json").write_text(json.dumps(own), encoding="utf-8")
    out.with_name(out.stem + "_trn.json").write_text(json.dumps(info, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
