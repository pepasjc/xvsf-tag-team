"""Use the G4 cache for XvSF's headerless, end-bit-terminated frame groups."""
import struct
import sys
from functools import lru_cache
from pathlib import Path

from pepa.systems.ps1.codec import runtime

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/speed/frame"), str(ROOT / "common/dsp")]
import region
from gas import gas
from sprite3 import nsp_groups, nsp_restore

PARSE = 0x80057be4
POOL = 1024


def gate(at):
    # A KSEG1 cursor is already the decoded group's cache address. The
    # per-file routine also runs uncached to avoid stale code between fights.
    src = """
.set noreorder
.set noat
.text
    lui   $v1,0x8007
    lw    $v1,-0x5cc0($v1)
    nop
    lw    $a0,0x54($v1)
    lw    $t0,0x8c($v1)
    srl   $at,$a0,29
    xori  $at,$at,4
    bnez  $at,plain
    nop
    lwl   $a1,-1($t0)
    lwr   $a1,-4($t0)
    lui   $at,0x4734
    ori   $at,$at,0x4e53
    bne   $at,$a1,plain
    lw    $a1,-8($t0)
    nop
    subu  $t0,$t0,$a1
    lui   $at,0x2000
    or    $at,$at,$t0
    jr    $at
    nop
plain:
    j     0x80057bec
    nop
"""
    return gas(src, at)[0]


@lru_cache(None)
def decoder(pool=POOL):
    # The first two words immediately before entry give the distance back to
    # section zero and the number of (NSP offset, G4 offset) pairs before them.
    front = """
.set noreorder
.set noat
.text
entry:
    addiu $sp,$sp,-24
    sw    $ra,16($sp)
    sw    $v1,12($sp)
    lw    $t1,-8($t0)
    lw    $a1,-4($t0)
    subu  $t1,$t0,$t1
    subu  $a0,$a0,$t1
    sll   $a1,$a1,2
    addiu $t0,$t0,-8
    subu  $v0,$t0,$a1
find:
    subu  $at,$t0,$v0
    srl   $at,$at,3
    sll   $at,$at,2
    addu  $at,$at,$v0
    lhu   $a1,0($at)
    nop
    beq   $a0,$a1,found
    sltu  $a1,$a0,$a1
    bnez  $a1,left
    nop
    addiu $v0,$at,4
    b     check
    nop
left:
    move  $t0,$at
check:
    bne   $v0,$t0,find
    nop
    # Animation references may begin at a later part of a group.
    # The cache emits native records, so interior offsets stay unchanged.
    addiu $at,$v0,-4
    lhu   $a1,0($at)
    nop
    subu  $a0,$a0,$a1
    b     lookup
    sw    $a0,8($sp)
found:
    sw    $zero,8($sp)
lookup:
    lhu   $v1,2($at)
    nop
    bal   g2get
    addu  $v0,$t1,$v1
    lw    $a1,8($sp)
    lw    $v1,12($sp)
    addu  $v0,$v0,$a1
    addiu $v0,$v0,6
    sw    $v0,0x54($v1)
    lw    $ra,16($sp)
    lui   $at,0x8005
    ori   $at,$at,0x7bec
    jr    $at
    addiu $sp,$sp,24
"""
    s = Path(runtime.__file__).with_name("groups.S").read_text()
    # Consume the reserved DSP byte without storing it. The resulting cache
    # records can go straight to the game's original 5/6/7-byte parser.
    s = s.replace("2048 + 1", f"{pool} + 1").replace(
        "sb    $v1, 3($t4)\n        addiu $t4, $t4, 4", "addiu $t4, $t4, 3")
    from tempfile import TemporaryDirectory
    from pepa.engines.capcom_dsp import dlib
    with TemporaryDirectory() as folder:
        path = Path(folder) / "nspg4.S"
        path.write_text(front + s)
        code, syms = dlib.assemble(str(path), 0x80010000, folder, ("G4",))
    assert not dlib.hazards(code, 0x80010000)
    return code[:syms["G2RAM"] - 0x80010000]


def section(data):
    packed, offsets = nsp_groups(data)
    if nsp_restore(packed) != data:
        raise ValueError("NSP group mismatch")
    from pepa.codec.sprite.groups import split, g4
    groups, _ = split(g4.unpack(packed))
    pool = (max(len(parts) for _, _, _, parts in groups) * 8 + 9) & ~3
    if pool > POOL:
        raise ValueError("group exceeds XvSF pool")
    directory = b"".join(struct.pack("<HH", k, v) for k, v in offsets.items())
    prefix = packed + bytes(-len(packed) % 4) + directory
    code = region.returns(decoder(pool)) + bytes(336 + pool)
    return prefix + struct.pack("<II", len(prefix) + 8, len(offsets)) + code + struct.pack("<II", 8 + len(code), 0x47344e53)


def install(sym, read, write):
    start = sym["ex_end"]
    data = gate(start)
    assert start + len(data) <= 0x800576c0, (hex(start), len(data))
    assert read(PARSE, 8) == struct.pack("<II", 0x~~~~~~~~, 0x~~~~~~~~)
    write(start, data)
    write(PARSE, struct.pack("<II", 0x08000000 | (start >> 2 & 0x3ffffff), 0))
    sym["ex_end"] += len(data)


def banks():
    """Produce compact team banks. NSP offsets stay virtual group keys."""
    root = ROOT / "build" / ("sprite5" if "--dsm5" in sys.argv else "sprite3")
    dest = root / "g4"
    dest.mkdir(parents=True, exist_ok=True)
    for c in range(19):
        name = f"SP_PL{c:02X}.NSP"
        b = (root / "nspm" / name).read_bytes()
        z, t, p, f = struct.unpack_from("<4I", b)
        groups = section(b[z:t])
        delta = len(groups) - (t - z)
        print(name, delta)
        if delta >= 0:
            (dest / name).write_bytes(b)
            continue
        if delta % 4:
            raise ValueError(name)
        (dest / name).write_bytes(struct.pack("<4I", z, t + delta, p + delta, f + delta) + groups + b[t:])


if __name__ == "__main__":
    banks()
