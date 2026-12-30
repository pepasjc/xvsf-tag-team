"""MSHvSF VS jingle from SPU RAM - mktag.py / mkap8.py `--vscut` (docs/JINGLE.md).  `--vsbg` (8 MB, stock VS sequences,
the loader blob read during them; overlay_patches(bg=True)): NOT READY, not in any recipe (docs/JINGLE.md "Default path").

Build side of tools/jingle/mshjg.c: the jingle's SPU copy (from the user's disc, common/jingle/xa2spu.py: XA/MS05.XAP
file 1 channel 5 = track 0x2d, played from sector +150), the code in SEL.ARC, the jingle / timer sites in both VS
sequences.  Measured on m12_r5 (SwanStation, real 2x CD; docs/JINGLE.md): the XA is heard 330 ms after the confirm
press and cut by the battle loader's first CD command after ~3.25 s = 122,780 samples (37.8 kHz); it starts loud (no
lead to trim).  The XA path's gain is the CD-ROM mix 0xb4 / 0x80 x the CD volume: above one voice's range, so two voices
per channel (20, 21 left; 22, 23 right).

SPU: 0x31600.. (SELECT.SE's range, 0x315d0..0x7fd90: no select sound plays from it after the confirm; the battle's own
banks reach it late in the load, and every upload into it waits for the jingle: common/jingle/jgwait.h in snd.c /
snd8.c / s8.c).  RAM: JG_BUF 0x801c0000, not written from the select to the loader, which overwrites it.
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
CJ = os.path.join(ROOT, "common", "jingle")
sys.path.insert(0, CJ); sys.path.insert(0, os.path.join(ROOT, "tools", "speed", "upload")); sys.path.insert(0, os.path.join(ROOT, "tools"))
import xa2spu

XAP, XAOFF, XFILE, XCHAN = "MS05.XAP", 150, 1, 5
FIRST, LAST = 0, 122780
NBL = (LAST - FIRST + 27) // 28
STRIDE = (NBL * 16 + 2047) // 2048 * 2048
KON = int(os.environ.get("JG_KON", "19"))          # vblanks from the call to the key-on
SPU, SPU_END = 0x31600, 0x7fd80
BUF, BUF_END = 0x801c0000, 0x801e8000
V0, NV, PITCH, MIX = 20, 2, 0x0db7, 0xb4
ARC, ARC_BASE = "SEL.ARC", 0x800947d4
CODE, CODE_END = 0x800dc800, 0x800dd000
SITES = {0x80096560: ("jal", 0x8007c084, "jg_cmd"), 0x80099bf8: ("jal", 0x8007c084, "jg_cmd"),
         0x80096604: ("lhu", 0x9662000e, "jg_tick"), 0x800966b8: ("lhu", 0x9662000e, "jg_tick"),   # (s3)
         0x80099c30: ("lhu", 0x9602000e, "jg_tick"), 0x80099ca4: ("lhu", 0x9602000e, "jg_tick")}   # (s0)
PRE_SITES = {0x800966fc: ("lb", 0x82620029, "jg_fade"), 0x80099cdc: ("lb", 0x82020029, "jg_fade"),          # --vspre: lb v0,0x29(s3 / s0)
             0x80096b14: ("jal", 0x8007c0e0, "jg_xastop"),                                                   # the scene's end
             0x8009bbc4: ("jal", 0x8007b2cc, "jg_bell"), 0x800a1840: ("jal", 0x8007b2cc, "jg_bell")}         # the closing screen's sound
MOVE_A0 = {0x9662000e: 0x02602021, 0x9602000e: 0x02002021, 0x82620029: 0x02602021, 0x82020029: 0x02002021}                                      # move a0,s3 / a0,s0
# EXE: 0x8007adc0, the silence wait of the bank upload 0x8007ae24 (and 0x80084fe4), waits while any of voices 0..22 is on
# or still sounding.  The game's sound entries address voices 0..15 only (every .SE file's voice masks: u16 pairs), so
# with the bound 16 it waits for exactly the same voices, and no longer for the jingle's 20..23.
EXE_WORDS = [(0x8007ae08, 0x28420017, 0x28420010)]                                                # slti v0,v0,0x17 -> 0x10


# The win quotes after an ARCADE fight run from the same file (scene 0x800581a0 -> 0x8002b338) and draw their text with
# its entry 1, KANJI.TEX (0x800bf200..0x800e7200), where the jingle's first sectors and the select's code are.  The next
# opponent's VS screen runs from that load too, so both must be in it.  A glyph code is row << 4 | column, a row is
# 0x800 bytes; the quotes and the fighters' names use rows 0x10..0x1f only (quote_rows checks it), nothing uses the last
# 16 rows (0x800df200..0x800e7200).  So rows 0x10..0x1f go there and the header's offset of entry 1 grows by the same
# distance; 0x80094cc4 makes the font pointer 0x80070530 from it, its only use (0x8009d340).
FONT, FONT_END = 0x800bf200, 0x800e7200
FROW, FROWS, FROW_TO = 0x10, 0x10, 0x40
QUOTE_TEXT = [(0x800a40ec, 0x800a8f0c), (0x800a96f0, 0x800aaa78), (0x800bd1c4, 0x800bd504)]        # u16 codes: quotes, names


def quote_rows(arc):
    """the font rows that the quotes and names of SEL.ARC use (0 = the name's place, 0x20 = blank)"""
    rows = set()
    for a, b in QUOTE_TEXT:
        rows |= {c >> 4 for c in struct.unpack_from("<%dH" % ((b - a) // 2), arc, a - ARC_BASE) if c not in (0, 0x20)}
    return rows


def quote_font(arc, stock):
    """[(offset, bytes)] in SEL.ARC: the quotes' font rows moved behind the select's code; arc = as patched, stock = the disc's"""
    o, size = struct.unpack_from("<2I", stock, 12)
    assert struct.unpack_from("<I", stock)[0] == 5 and ARC_BASE + o == FONT and size == FONT_END - FONT, "SEL.ARC entry 1"
    assert arc[12:20] == stock[12:20], "SEL.ARC header already changed"
    r = quote_rows(arc)
    assert r and min(r) >= FROW and max(r) < FROW + FROWS, "quotes use the font rows %s" % sorted(hex(x) for x in r)
    src, dst, n = o + FROW * 0x800, o + FROW_TO * 0x800, FROWS * 0x800
    assert dst + n == o + size and arc[dst:dst + n] == stock[dst:dst + n], "SEL.ARC: the font's last rows are in use"
    return [(12, struct.pack("<I", o + (FROW_TO - FROW) * 0x800)), (dst, stock[src:src + n])]


def defines():
    """-D flags for the loader's upload guard (common/jingle/jgwait.h)"""
    return ["-I" + CJ, "-DJGLO=0x%xu" % SPU, "-DJGHI=0x%xu" % (SPU + 2 * STRIDE), "-DJGV0=%d" % V0, "-DJGVN=%d" % (2 * NV)]


def data(read_file):
    """-> the sector-interleaved SPU copy; read_file(name) = the stock disc file's raw 2352-byte sectors"""
    raw = read_file(XAP)
    g = []
    for s in range(XAOFF * 2352, len(raw) - 2351, 2352):
        sub = raw[s + 16:s + 24]
        if sub[0] == XFILE and sub[1] == XCHAN and sub[2] & 4:
            assert sub[3] == 1, "jingle: MS05.XAP channel 5 is not 37.8 kHz 4-bit stereo"
            g += [bytes(raw[s + 24 + 128 * k:s + 24 + 128 * (k + 1)]) for k in range(18)]
    l, r = xa2spu.repack(g, LAST)
    l, r = l[FIRST // 28 * 16:], r[FIRST // 28 * 16:]
    return xa2spu.interleave(l, r)[0]


BG_CODE, BG_VSP, BG_JBUF = 0x800db000, 0x800dac00, 0x80239000   # --vsbg: code + reader table in SEL.ARC's unread span;
                                                                   # the jingle's sectors in 8 MB WORK slots 2 / 3 (tools/ap8/ap8.c)


BGDST = 0x800947bc                                                 # the battle reads the stage file there (docs/ENGINE_NOTES.md)
# --vspre (2 MB, mshjg.c JG_PRE).  Sound RAM: no select sound plays from 0x50000.. after the confirm, and the load's first
# upload into it comes after the jingle's end: no guard.  The jingle's first sectors are part of SEL.ARC (PRE_HEAD..CODE).
PRE_SPU = 0x5cd80
PRE_BELL = PRE_SPU - 0xfc0                                         # copy of the closing screen's sound (mshjg.c bell_copy)
PRE_VSP, PRE_JBUF = 0x801fd800, 0x801b0000                         # reader table; the jingle's other sectors
PRE_HEAD, PRE_CODE, PRE_HEADN = 0x800c0000, 0x800da800, 53          # (tools/regiongame.py `raw`: the same sectors)
PRE_FACE = 0x801f9800                                              # the copy of FACE.TEX (up to PRE_VSP); right below it is where
                                                                   # the file of the slot loaded last goes at the end (pre_blob)
PRE_A1, PRE_B0, PRE_B1 = 0x801a0000, 0x801b0000, 0x801e2000        # the characters' files: the stage's raw end .. PRE_A1, PRE_B0 .. PRE_B1
PRE_BUSY, PRE_LEFT = 0x80170000, 125                               # the select uses PRE_BUSY .. PRE_A1 for ~70 frames after the
                                                                   # confirm: nothing there before 125 frames are left (~+85)
PRE_TAIL = 2 * STRIDE // 2048 - PRE_HEADN


def pre_ent(e):
    """(msf position, abs lba to read at, bytes, address) -> struct pre"""
    if not e: return bytes(16)
    p, l, n, a = e
    b = lambda v: (v // 10) << 4 | v % 10
    return bytes([b(p // 4500), b(p // 75 % 60), b(p % 75), 0]) + struct.pack("<3I", l, n, a)


def pre_table(face, bgs, a0):
    """face = (abs lba, bytes); bgs[s] = (abs lba, bytes, in-place address, abs lba of the stage's run) for stages 1..11,
    a0 = [(abs lba, bytes, abs lba of the copy to read)] by character -> struct pre [12] and struct prc [characters] (no address), the first free
    address for the A0 files"""
    out = pre_ent((face[0], 0, face[1], PRE_FACE))
    assert PRE_FACE + (face[1] + 2047 & ~2047) <= PRE_VSP
    for s in range(1, 12):
        l, n, a, r = bgs[s]
        assert n % 2048 == 0 and a % 4 == 0
        out += pre_ent((l, r, n, a))
    return out + b"".join(pre_ent((l, r, n, 0))[:12] for l, n, r in a0), max(a + n for l, n, a, r in bgs.values())


def overlay_patches(arc, lba, bg=False, pre=None, jingle=None, up8=None, keys=()):
    """[(offset, bytes)] in SEL.ARC: the code at CODE and the site words; arc = its current bytes.  bg: --vsbg (the 8 MB
    recipe: stock VS sequences, the jingle from SPU RAM, the loader blob read during the VS animation); pre: --vspre,
    pre_table(), jingle = data(); up8 (--vspre on 8 MB): the loader's two files behind each stage's run, dict(JG_UP8, JG_UP8N,
    JG_S8, JG_S8N: places and bytes; JG_OFF8: the 8MB MODE OFF byte; FLUSHCACHE: glue.S's); keys (--vspre): the words that say
    "ready" for battle code in PRE_FACE..PRE_VSP"""
    import ulib, region
    assert SPU + 2 * STRIDE <= SPU_END
    nsec = 2 * STRIDE // 2048
    assert nsec * 2048 <= BUF_END - BUF
    m = lba + 150
    bcd = lambda v: (v // 10) << 4 | v % 10
    loc = (bcd(m // 4500), bcd(m // 75 % 60), bcd(m % 75))
    defs = dict(JG_SPU=SPU, JG_NBL=NBL, JG_STRIDE=STRIDE, JG_NV=NV, JG_V0=V0, JG_PITCH=PITCH, JG_MIX=MIX, JG_KON=KON,
                JG_KMIN=2, JG_NSEC=nsec, JG_BUF=BUF, JG_LOC0=loc[0], JG_LOC1=loc[1], JG_LOC2=loc[2])
    if bg: defs.update(JG_BG=1, JG_VSP=BG_VSP, JG_JBUF=BG_JBUF, JG_LBA=m)
    if pre is not None:
        tab, a0at = pre
        a0at = (a0at + 2047) & ~2047
        assert not bg and len(tab) % 12 == 0 and PRE_FACE > PRE_B1 and len(jingle) == nsec * 2048 and PRE_SPU + 2 * STRIDE <= SPU_END and a0at < PRE_BUSY
        defs.update(JG_PRE=1, JG_SPU=PRE_SPU, JG_BELL=PRE_BELL, JG_VSP=PRE_VSP, JG_JBUF=PRE_JBUF, JG_LBA=0, JG_HEAD=PRE_HEAD, JG_HEADN=PRE_HEADN, JG_PERTICK=3,
                    PRE_N=12, PRE_C=(len(tab) - 12 * 16) // 12, PRE_FACE=PRE_FACE, PRE_A1=PRE_A1, PRE_B0=PRE_B0, PRE_B1=PRE_B1,
                    PRE_BUSY=PRE_BUSY, PRE_LEFT=PRE_LEFT)
        assert len(keys) <= 2 and all(PRE_FACE <= k < PRE_VSP for k in keys)
        defs.update({"PRE_KEY%d" % i: k for i, k in enumerate(keys)})
        if up8:
            defs.update(up8)
            defs["FLUSHCACHE()"] = "((void(*)(void))0x%xu)()" % defs.pop("FLUSHCACHE")
    org = BG_CODE if bg else PRE_CODE if pre is not None else CODE
    extra = ["-I" + CJ] + ["-D%s=%s" % (k, v if isinstance(v, str) else "0x%x" % v) for k, v in defs.items()] + (["-DPOPS_FORCE"] if os.environ.get("POPS_FORCE") else [])
    if bg or pre is not None: extra.append("-I" + os.path.join(ROOT, "tools", "ap8"))
    if bg and os.environ.get("JGDBG"): extra.append("-DJGDBG=0x%su" % os.environ["JGDBG"])    # (debug: tick trace there)
    code, sym = ulib.cc(os.path.join(HERE, "mshjg.c"), org, {}, extra=extra)
    if pre is not None:
        o = sym["pre_tab"] - org
        assert code[o:o + 4] == struct.pack("<I", 1)
        code = code[:o] + tab + code[o + len(tab):]
        region.raw("DAT/SEL.ARC", sym["pre_tab"], len(tab))
    assert org + len(code) <= CODE_END, "jingle: code %d B" % len(code)
    out = [(org - ARC_BASE, code)]
    if pre is not None:
        assert PRE_HEAD + PRE_HEADN * 2048 <= org
        out.append((PRE_HEAD - ARC_BASE, jingle[:PRE_HEADN * 2048]))
    for a, (kind, stock, fn) in (SITES | (PRE_SITES if pre is not None else {})).items():
        o = a - ARC_BASE
        w = struct.unpack_from("<I", arc, o)[0]
        if kind == "jal":
            assert w == 0x0C000000 | (stock >> 2 & 0x3ffffff), "jingle: %08x is not jal %08x" % (a, stock)
        else:
            assert w == stock and struct.unpack_from("<I", arc, o + 4)[0] == 0, "jingle: %08x is not the timer read" % a
            out.append((o + 4, struct.pack("<I", MOVE_A0[stock])))
        out.append((o, struct.pack("<I", 0x0C000000 | (sym[fn] >> 2 & 0x3ffffff))))
    print(f"{'vsbg' if bg else 'vspre' if pre is not None else 'vscut'}: jingle {NBL} blocks x 2 at SPU {defs['JG_SPU']:05x}-{defs['JG_SPU'] + 2 * STRIDE:05x}, {nsec} sectors at lba {lba}, "
          f"code {len(code)} B at {org:08x}, key-on +{KON} vblanks")
    return out
