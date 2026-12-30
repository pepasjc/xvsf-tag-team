"""--stagez (docs/LOADTIME.md section 20): the stage file is read as an LZ4 copy, and the VS screen ends when it is in.

Stock: the select reads BGnn.ARC (330-351 sectors) while the VS picture stands, for a fixed 177 + 48 frames; the first step
of the battle scene (0x8002b544) reads the file again when that read has not finished.  Here:
  * file table entries 0-9 point at the copies: one sector of code (below), then the LZ4 stream (lzb.py, 112-130 sectors);
  * both reads go to ZAT; the battle scene's step calls the code there, which copies its decoder to the tile decode arena
    (free until the loader blob is read, a little later) and decodes to 0x8009dfcc, where the stock read puts the file.  ZAT is
    high enough that the output never passes the input (lzb.py proves it for a copy that ends with the raw file, ours
    end there or later);
  * the select's state after the VS screen's setup waits for the end of the read instead of 177 frames (that count stays as the
    limit: the battle scene then reads the file itself, as in the stock game), the state after it takes HOLD frames, not 48.
"""
import os, struct, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..", "..")
DST, ZAT, ARENA = 0x8009dfcc, 0x80110000, 0x80092c40
ZLIM = 0x80154000                       # end of the largest copy: free on the select and at the start of a battle
HOLD = 6                                # 0x80030c6c runs at 4
SEL_BASE = 0x8018ffd4 - 0x22e8          # DAT/SEL01.ARC
FTAB = 0x800255e4
LOADFILE = 0x80024800

EXE_AT, EXE_STOCK = 0x~~~~~~~~, (0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,
                                 0x~~~~~~~~ | LOADFILE >> 2 & 0x3ffffff, 0xa6000030)
EXE_SRC = """
        .set noreorder
        .set noat
        lh    $v1, 0x30($s0)            /* the select's read: -1 done */
        ori   $s1, $s1, 0xdfcc
        bltz  $v1, 1f
        lui   $a1, %d
        lbu   $a0, 0x6f1($s0)           /* stage 0x8007bdd9 */
        jal   %d
        sh    $zero, 0x30($s0)
1:      lui   $v0, %d                   /* (uncached: other code may have run at these addresses) */
        jalr  $v0
        nop
""" % (ZAT >> 16, LOADFILE, ZAT >> 16 | 0x2000)

SEL_DST, SEL_DST_STOCK = 0x~~~~~~~~, (0x~~~~~~~~, 0x~~~~~~~~)
SEL_AT, SEL_STOCK = 0x8018f228, (0x9622001e, 0, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,
                                 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~)
SEL_SRC = """
        .set noreorder
        .set noat
        lh    $v0, 0x1e($s1)
        lui   $v1, 0x8008
        lh    $v1, -0x48e8($v1)         /* the read: 2 while it runs, -1 done, 0 failed */
        addiu $v0, $v0, -1
        bltz  $v0, 1f
        sh    $v0, 0x1e($s1)
        .word 0x1c60001d                /* bgtz $v1, 0x8018f2b8 */
1:      lui   $v0, 0x8008
        li    $v1, 3
        sb    $v1, -0x4219($v0)
        sb    $zero, -0x4228($v0)
"""
SEL_HOLD, SEL_HOLD_STOCK = 0x8018f258, 0x24030030

HEAD = """
        .set noreorder
        .set noat
        move  $t8, $ra
        lui   $t0, %%hi(%d)
        addiu $t0, $t0, %%lo(%d)
        lui   $t1, %%hi(%d)
        addiu $t1, $t1, %%lo(%d)
        li    $t2, %d
1:      lw    $t3, 0($t0)
        addiu $t0, $t0, 4
        sw    $t3, 0($t1)
        addiu $t2, $t2, -4
        bnez  $t2, 1b
        addiu $t1, $t1, 4
        li    $t2, 0xa0                 /* FlushCache */
        jalr  $t2
        li    $t1, 0x44
        lui   $a0, %%hi(%d)
        addiu $a0, $a0, %%lo(%d)
        lui   $a1, %%hi(%d)
        addiu $a1, $a1, %%lo(%d)
        lui   $a2, %%hi(%d)
        addiu $a2, $a2, %%lo(%d)
        lui   $t0, %%hi(%d)
        addiu $t0, $t0, %%lo(%d)
        jr    $t0
        move  $ra, $t8
"""


def _gas(src, at):
    sys.path.insert(0, os.path.join(ROOT, "tools", "speed", "frame"))
    from gas import gas
    return gas(src, at)[0]


def _decoder(prefix, cf):
    """stagez.c at the start of the arena"""
    out = os.path.join(HERE, "stagez")
    subprocess.check_call([prefix + "gcc"] + cf + ["-O2", "-ffreestanding", "-msoft-float", "-Wall", "-c", out + ".c", "-o", out + ".o"])
    subprocess.check_call([prefix + "ld", "-Ttext=0x%x" % ARENA, "-e", "stagez", out + ".o", "-o", out + ".elf"])
    subprocess.check_call([prefix + "objcopy", "-O", "binary", "-j", ".text", out + ".elf", out + ".bin"])
    code = open(out + ".bin", "rb").read()
    for ext in (".o", ".elf", ".bin"): os.remove(out + ext)
    return code + bytes(-len(code) % 4)


def copies(raws, prefix, cf):
    """raws: the ten stage files as the stock read writes them (whole sectors) -> their copies"""
    sys.path.insert(0, os.path.join(ROOT, "games", "mshvsf", "tools", "tagload"))
    import lzb
    dec, out = _decoder(prefix, cf), []
    for raw in raws:
        p = lzb.pack(raw)
        assert p and p["dlen"] == len(raw)
        pad = max(0, DST + len(raw) - ZAT - 2048 - len(p["file"]) + 2047 & ~2047)      # the stream ends no earlier than the file
        src = ZAT + 2048 + pad + p["soff"]
        hl = 4 * 29                                          # HEAD's length, checked below
        a = lambda at, vals: _gas(HEAD % vals, at)
        vals = (ZAT + hl, ZAT + hl, ARENA, ARENA, len(dec), src, src, DST, DST, DST + len(raw), DST + len(raw), ARENA, ARENA)
        head = a(ZAT, vals)
        assert len(head) <= hl
        f = head + bytes(hl - len(head)) + dec
        assert len(f) <= 2048
        f += bytes(2048 - len(f) + pad) + p["file"]
        assert ZAT + len(f) >= DST + len(raw) and ZAT + len(f) <= ZLIM, (hex(ZAT + len(f)), hex(DST + len(raw)))
        out.append(f)
    return out


def exe_patches():
    code = _gas(EXE_SRC, EXE_AT)
    assert len(code) == 4 * len(EXE_STOCK), len(code)
    return [(EXE_AT, code)]


def select_patches():
    """[(address in SEL01.ARC, stock bytes, bytes)]"""
    w = lambda t: struct.pack("<%dI" % len(t), *t)
    code = _gas(SEL_SRC, SEL_AT)
    assert len(code) == 4 * len(SEL_STOCK), len(code)
    return [(SEL_DST, w(SEL_DST_STOCK), w((0x3c050000 | ZAT >> 16, 0x34a50000 | ZAT & 0xffff))), (SEL_AT, w(SEL_STOCK), code),
            (SEL_HOLD, w((SEL_HOLD_STOCK,)), w((0x24030000 | HOLD,)))]
