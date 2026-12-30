"""XvSF VS jingle from SPU RAM - mktagdisc.py / mkap8disc.py `--vscut`, and `--vsbg` (the 8 MB recipe, extend_select(bg=
tl_dbg): the stock VS sequence, the 8 MB module reads the battle's files during it; tools/ap8/vsbg.h) (docs/JINGLE.md).

Build side of tools/jingle/xvjg.c: the jingle's SPU copy (from the user's disc, common/jingle/xa2spu.py: XS05.XAP
channel 0 = track 0x28, as the XA driver plays it from LBA +75), the code in the SELECT.BIN copy's tail, its 5 patches in
the copy.  Measured on x15_tv8 (SwanStation, real 2x CD; docs/JINGLE.md): the driver call comes 5 frames after the
confirm press, the first XA sample is heard 548 ms after the press, the loader's first CD command cuts it after 120,204
samples (37.8 kHz); the music starts at sample 17,816 (before: +-5).  Kept: samples 17,640 .. 132,327 (block 630 on),
keyed on 56 vblanks after the call.

SPU: 0x46800..0x68000 is not used from the select on until the battle's bank upload (SELECT.VB 0x1010..0x46430,
the select stash 0x68000..; tools/jingle probes, docs/JINGLE.md).  RAM: JG_BUF 0x801c0000..0x801e0000, written by the
battle loader before it is read; nothing reads it during the VS screen.
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "common", "jingle")); sys.path.insert(0, os.path.join(HERE, "..", "speed", "upload"))
sys.path.insert(0, os.path.join(HERE, ".."))
import xa2spu

XAP, XAOFF, XFILE, XCHAN = "XS05.XAP", 75, 1, 0
FIRST, LAST = 630 * 28, 120204 // 28 * 28 + 28                # kept XA samples (per channel): to the loader's first CD command
NBL = (LAST - FIRST + 27) // 28
STRIDE = (NBL * 16 + 2047) // 2048 * 2048           # a channel in whole sectors (right channel at SPU + STRIDE)
HOLD = 22                                           # --nohold: the picture starts 23 vblanks earlier than behind the stock XA
                                                    # start, the jingle as much (measured: +-0.1 frames)
KON = 56                                            # vblanks from the driver call to the key-on
SPU, SPU_END, SELVB = 0x46800, 0x68000, "SE/VB2/SELECT.VB"
# The NOW LOADING doors' bang (sound effect 0x87, 8002bbd0): a sample of the select's bank that rings for 87 frames into the
# battle load, whose first uploads (--vsbank) go over it.  Its copy comes with the jingle, to the top of the free range,
# and the bank's header (VH at 0x80050968) gets the copy's address (docs/JINGLE.md "The doors").
SELVH, THUD_TONE, THUD_VH = "SE/VH2/SELECT.VH", (8, 7), 0x800509a6     # its program and tone, the sample's place in the header (SPU address >> 3)
THUD_NS = 5                                         # sectors; the Japanese disc's sample is shorter (thud_place)
THUD = SPU_END - THUD_NS * 2048
THUD_VB = None                                      # its place in SELECT.VB: data() finds it, before extend_select()
BUF, BUF_END = 0x801c0000, 0x801e0000
V0, NV, PITCH, MIX = 22, 1, 0x0db7, 0x78            # voices 22 / 23; 37.8 kHz; XA mix 0x78 (CdMix of the game)
SITES = {0x8009cde4: ("jal", 0x8004d720, "jg_cmd"),             # the jingle call (a0 = 0x28)
         0x8009cdf4: ("lhu", 0x96420010, "jg_tick"),            # state A timer read  lhu v0,0x10(s2)
         0x8009ce88: ("lhu", 0x96420010, "jg_tick")}            # state B timer read
MOVE_A0_S2, NOP = 0x02402021, 0
BASE_LEN = None
BG_MODSECT = 12                                     # = tools/mkap8disc.py MODSECT (8 MB module sectors; its state follows)


def patched_words(sel_base=0x80098000):
    """offsets in SELECT.BIN of the words extend_select changes"""
    return sorted(a - sel_base + d for a, (k, _, _) in SITES.items() for d in ((0, 4) if k == "lhu" else (0,)))


def data(img_f, lmap):
    """-> SPU block streams (left + right) of the kept span, then the doors' bang, read from the image being built (XS05.XAP
    and SELECT.VB are stock there)"""
    lba, size = lmap[XAP]
    raw = bytearray()
    for i in range((size + 2047) // 2048):
        img_f.seek((lba + i) * 2352); raw += img_f.read(2352)
    tmp = []
    for s in range(XAOFF * 2352, len(raw) - 2351, 2352):
        sub = raw[s + 16:s + 24]
        if sub[0] == XFILE and sub[1] == XCHAN and sub[2] & 4:
            assert sub[3] == 1, "jingle: XS05.XAP channel 0 is not 37.8 kHz 4-bit stereo"
            tmp += [bytes(raw[s + 24 + 128 * g:s + 24 + 128 * (g + 1)]) for g in range(18)]
    assert FIRST % 28 == 0
    l, r = xa2spu.repack(tmp, LAST)                 # whole blocks from the stream start; the kept span starts at a block
    l, r = l[FIRST // 28 * 16:], r[FIRST // 28 * 16:]   # (the voice starts with a zero filter history: the samples
    assert len(l) == NBL * 16                       # before it are +-5, the difference dies out within the block)
    return xa2spu.interleave(l, r)[0] + thud(img_f, lmap)


def disc_bytes(img_f, lba, at, n):
    d = b""
    for i in range(at // 2048, (at + n + 2047) // 2048):
        img_f.seek((lba + i) * 2352 + 24); d += img_f.read(2048)
    return d[at % 2048:][:n]


def thud_place(vh):
    """the header SE/VH2/SELECT.VH -> (offset in SELECT.VB, bytes) of the doors' sample: the one of the tone that sound effect
    0x87 plays (the game: number >> 4 = program 8, number & 15 = tone 7).  US 0x4c80, 0x23c0; Japan 0x4030, 0x2100, the same tone (11,025 Hz, envelope) but for its volume"""
    npr, = struct.unpack_from("<H", vh, 18); slot = sum(1 for p in range(THUD_TONE[0]) if vh[32 + 16 * p])      # (programs with tones)
    prog, vag = struct.unpack_from("<2h", vh, 32 + 2048 + 512 * slot + 32 * THUD_TONE[1] + 20)
    assert vh[:4] == b"pBAV" and prog == THUD_TONE[0] and vag == 4, "jingle: another tone for the doors in SELECT.VH"   # (THUD_VH is sample 4's)
    sizes = [8 * x for x in struct.unpack_from("<%dH" % (vag + 1), vh, 32 + 2048 + 512 * npr)]
    n = sizes[vag] - 16                             # (every sample ends with a silent looping block)
    assert (THUD_NS - 1) * 2048 < n <= THUD_NS * 2048, "jingle: the doors' sample has another size"
    return sum(sizes[:vag]), n


def thud_at(img_f, lmap): return thud_place(disc_bytes(img_f, lmap[SELVH][0], 0, lmap[SELVH][1]))


def thud(img_f, lmap):
    """-> the doors' bang, whole sectors"""
    global THUD_VB
    THUD_VB, n = at, _ = thud_at(img_f, lmap)
    d = disc_bytes(img_f, lmap[SELVB][0], at, n)
    ends = [i for i in range(0, n, 16) if d[i + 1] & 1]         # one sample: silent first block, end flag in the last one
    assert not any(d[:16]) and ends == [n - 16], "jingle: the doors' sample is not in SELECT.VB"
    return d + bytes(THUD_NS * 2048 - n)


PRE_LO2, PRE_HI2 = 0x80184000, 0x801a0000             # --vspre: also free during the VS screen (0x801a0000.. is not; the
                                                    #  select heap ends ~0x8017d900 with the --vspre SELECT.BIN copy)
# --vsbank: the select's heap 0x800d0000..0x80130000, dead by now (poke tests).  LO3: the samples on their way to sound RAM;
# above it every VSn.SCR copy where the load itself would read it (SCR = the file's address in the load)
PRE_LO3, PRE_HI3, PRE_SCR = 0x800d1000, 0x800f1000, 0x800d1000
PRE_VSP, PRE_LO, PRE_NST, PRE_PER = 0x801fd800, BUF, 11, 8     # --vspre (2 MB): reader table, staging start, stages, files / stage


def pre_table(plf, sdir, stages, codes):
    """--vspre table (xvjg.c struct pre): plf / sdir = (k, lba, bytes) of the PLFACE copy and the sound directory,
    stages[st] = 5 x (k, lba, bytes) or None -> bytes"""
    def ent(e):                                     # (k, lba, bytes[, msf of the entry the battle reads: raw files])
        if not e: return bytes(12)
        k, l, n = e[:3]
        if len(e) > 3: return e[3][:3] + bytes([k]) + struct.pack("<2I", l, n)
        m = l; bcd = lambda v: (v // 10) << 4 | v % 10      # l: absolute sector (ISO lba + 150)
        return bytes([bcd(m // 4500), bcd(m // 75 % 60), bcd(m % 75), k]) + struct.pack("<2I", l, n)
    b = ent(plf) + ent(sdir)
    for st in range(PRE_NST):
        es = stages[st] if st < len(stages) and stages[st] else [None] * PRE_PER
        assert len(es) == PRE_PER
        b += b"".join(ent(e) for e in es)
    assert len(codes) == 19
    return b + b"".join(ent(e) for e in codes)


def extend_select(cp, lba, lmap, sel_base, bg=None, pre=None):
    """-> cp + the code, with the call / timer sites patched.  bg = tl_dbg's address: --vsbg (the 8 MB recipe: stock VS
    sequence and timers, the 8 MB module reads the jingle and the battle's files during the VS animation)"""
    import ulib
    selvb = lmap[SELVB][1]
    assert 0x1010 + selvb <= SPU and SPU + 2 * STRIDE <= THUD, "jingle: SPU room"
    assert THUD_VB is not None, "jingle: data() comes first"
    nsec = 2 * STRIDE // 2048 + THUD_NS
    assert nsec * 2048 <= BUF_END - BUF
    m = lba + 150
    bcd = lambda v: (v // 10) << 4 | v % 10
    loc = (bcd(m // 4500), bcd(m // 75 % 60), bcd(m % 75))
    global BASE_LEN
    BASE_LEN = len(cp)                              # (tools/mkap8disc.py: AUX.PAK of the copy without this code)
    org = sel_base + ((len(cp) + 7) & ~7)
    nohold = "--nohold" in sys.argv and (bg or pre)     # no stock XA start: its seek held the first VS frame for HOLD vblanks
    kon = KON - HOLD if nohold else KON             # (picture and jingle as far apart as before)
    defs = dict(JG_SPU=SPU, JG_NBL=NBL, JG_NV=NV, JG_V0=V0, JG_PITCH=PITCH, JG_MIX=MIX, JG_KON=kon, JG_NSEC=nsec,
                JG_BUF=BUF, JG_STRIDE=STRIDE, JG_KMIN=4, JG_LOC0=loc[0], JG_LOC1=loc[1], JG_LOC2=loc[2], JG_LBA=m,
                JG_XSPU=THUD, JG_XSEC=THUD_NS, JG_XVH=THUD_VH, JG_XOLD=(0x1010 + THUD_VB) >> 3)
    extra = ["-I" + os.path.join(ROOT, "common", "jingle")] + ["-D%s=0x%x" % kv for kv in defs.items()]
    if nohold: extra.append("-DJG_NOHOLD")
    if os.environ.get("POPS_FORCE"): extra.append("-DPOPS_FORCE")
    if os.environ.get("XV_JGDBG2"): extra += ["-DJGDBG2", "-DJGDBG=0x801fdc00u"]       # (debug builds) CD volume / voice at the key-on in the VSP table
    if bg: extra += ["-I" + os.path.join(ROOT, "tools", "ap8"), "-DJG_BG=0x%xu" % bg, "-DMODWORDS=%d" % (BG_MODSECT * 512), "-DSTATEA=0x%xu" % (0x80200000 + 2048 * BG_MODSECT)] + (["-DJG_STREAM"] if "--stream" in sys.argv else [])
    if pre:                                         # --vspre: pre = dict(table=pre_table(...), dir=, dirhi=)
        assert not bg
        n = 2 + PRE_NST * PRE_PER + 19
        assert len(pre["table"]) == 12 * n
        extra += ["-I" + os.path.join(ROOT, "tools", "ap8"), "-DJG_PRE=0x%xu" % PRE_VSP, "-DPRE_N=%d" % n,
                  "-DPRE_LO=0x%xu" % PRE_LO, "-DPRE_DIR=0x%xu" % pre["dir"], "-DPRE_DIRHI=0x%xu" % pre["dirhi"],
                  "-DFLUSHCACHE=((void (*)(void))0x%08xu)" % pre["flushcache"],
                  *(["-DPRE_LO3=0x%xu" % PRE_LO3, "-DPRE_HI3=0x%xu" % PRE_HI3, "-DPRE_SCR=0x%xu" % PRE_SCR, "-I" + os.path.join(ROOT, "tools", "snd")] if "--vsbank" in sys.argv else []),
                  "-DPRE_NST=%d" % PRE_NST, "-DPRE_PER=%d" % PRE_PER, "-DPRE_LO2=0x%xu" % PRE_LO2, "-DPRE_HI2=0x%xu" % PRE_HI2]
    code, sym = ulib.cc(os.path.join(HERE, "xvjg.c"), org, {}, extra=extra)
    if pre:
        o = sym["pre_tab"] - org
        assert code[o:o + 4] == struct.pack("<I", 1)
        code = code[:o] + pre["table"] + code[o + len(pre["table"]):]
        if "--vsbank" in sys.argv:
            o = sym["pre_raw"] - org
            assert code[o:o + 12] == bytes([1] + [0] * 11) and len(pre["scr"]) == PRE_NST
            assert all(PRE_HI3 <= PRE_SCR + 2048 * (r - n) for r, n in pre["scr"]), "a VSn.SCR copy reaches the samples' buffer"
            assert all(PRE_SCR + 2048 * r <= (0x8013E000 if st == 8 else 0x80136000) for st, (r, n) in enumerate(pre["scr"])), "snddir.c BLOCKAT"
            code = code[:o] + bytes(r for r, n in pre["scr"]) + code[o + PRE_NST:]
            o = sym["pre_near"] - org
            assert code[o:o + 32] == bytes([1] + [0] * 31)
            code = code[:o] + struct.pack("<4H11hh", *pre["xs"], *pre["cshift"], 0) + code[o + 32:]
    b = bytearray(cp + bytes(org - sel_base - len(cp)) + code)
    for a, (kind, stock, fn) in SITES.items():
        o = a - sel_base
        w = struct.unpack_from("<I", b, o)[0]
        if kind == "jal":
            assert w == 0x0C000000 | (stock >> 2 & 0x3ffffff), "jingle: %08x is not jal %08x" % (a, stock)
        else:
            assert w == stock and struct.unpack_from("<I", b, o + 4)[0] == NOP, "jingle: %08x is not the timer read" % a
            struct.pack_into("<I", b, o + 4, MOVE_A0_S2)
        struct.pack_into("<I", b, o, 0x0C000000 | (sym[fn] >> 2 & 0x3ffffff))
    print(f"{'vsbg' if bg else 'vspre' if pre else 'vscut'}: jingle {NBL} blocks x 2 at SPU {SPU:05x}-{SPU + 2 * STRIDE:05x}, the doors' bang at {THUD:05x}, {nsec} sectors at lba {lba}, "
          f"code {len(code)} B at {org:08x}, key-on +{kon} vblanks")
    return bytes(b), dict(sym, nsec=nsec, lo=SPU, hi=SPU_END)
