"""MvC tag hack DIAG discs (TEST ONLY, never in a release): freeze / crash diagnostics patched into a built disc's EXE.

    python diag.py build [BUILD]                          assemble, print the layout (no disc)
    python diag.py disc SRC.bin|.chd OUT_NAME BUILD [--nomtap] [--fake=KIND] [--nochd]
        SRC = a built tag disc (bin, or chd extracted to a temp bin); writes games/mvc/build/OUT_NAME.bin/.cue
        (+ .chd unless --nochd) and OUT_NAME.diag.json (layout, symbols, item MSF map for the legend).
        BUILD = 4 hex digits shown on the panel (0410 = rc4.10, 0300 = rc3).
        --nomtap: the disc has --mtap (rc4.5+): its EXE words are put back to stock first (the multitap code lives
                  in the same debug-string block); every word checked against mvcmtap's own output.
        --fake=KIND (Beetle verification discs only): hang | fault | dma, see FAKES.

Runtime: diag.S (header comment).  Space: the Psy-Q debug-message block 0x80010000-0x80010620 (printf / puts
arguments only; the two libcd jump tables inside stay) + the SDK copyright string 0x8001d0f4-0x8001d14c -- the same
home as --mtap (games/mvc/tools/mtap/mvcmtap.py), so a DIAG disc has no multitap.  Hooks (stock words asserted):
0x80024684 (read routine entry, 2 words), 0x800246cc (attempt loop `jal 0x80024644`), printf / puts stubs
0x800145c8 / 0x80014560 (2 words each).  Nothing else of the disc changes.
"""
import os, sys, re, struct, json, subprocess, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT = os.path.abspath(os.path.join(GAME, "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "games", "mshvsf", "tools", "speed"), os.path.join(ROOT, "tools"),
                os.path.join(ROOT, "tools", "speed", "frame")]
from gas import gas
import hazard, slib, toolenv

EXE_BASE, EXE_HDR = 0x80010000, 0x800
# Space.  BLOCK = the Psy-Q debug-message block (printf / puts arguments only; the libcd jump tables 0x80010490 /
# 0x800105b0 stay) + the SDK copyright string: always (asserted stock, after --nomtap).  EXTRA = fnscan dead spans,
# used when the disc has them stock (patch_disc checks the bytes): the 8 MB build's spans (CODESPACE.md "8 MB build";
# M1-M4 hold the --fs05 PAUSE row, so only the other four are stock on rc builds) and the stageanim chunks (A = PAUSE
# row; B = --fpsmeter pause strings, C / D = --asarc / --ashud on rc4.8+).  The 8 MB spans T3 / T6-T8 are the
# --frameskip planner on every rc line, so in practice EXTRA gives rc3 SB-SD only.
# KERNEL = parts of achbuild.SPANS (real-PS1 proven free) that the line leaves unused, filled by the boot stub (BOOT_AT,
# pc0 chain): rc4 = the four kernel spans / tails the achievements core does not fill (corebuild images: A900 1792,
# 7600 1020, B100 932, 9BC0 120 B); rc3 = A040-A100, FEE0-FF40, F010-F040 (its dx stash pools cover 9A00-9D00 /
# B100-B800; F010-F040 = the rc4 --fpsmeter byte's span, not in rc3).
# work/diag/kprobe.py: all of them zero through attract 9000 vbl + a tag battle with a KO on rc4.10 / rc3.
BLOCK = {"A": (0x80010000, 0x80010490), "B": (0x800104a4, 0x800105b0), "C": (0x800105c4, 0x80010620),
         "D": (0x8001d0f4, 0x8001d14c)}
if os.environ.get("DIAG_DLIM"):          # rc4.8 tester: --titlefix discs keep their version-line stub at 0x8001d108..
    BLOCK["D"] = (0x8001d0f4, int(os.environ["DIAG_DLIM"], 16))
EXTRA = {"T1": (0x8003cf60, 0x8003cfa4), "T2": (0x80030d14, 0x80030d54), "T3": (0x8005f87c, 0x8005f8bc),
         "T4": (0x8003ca3c, 0x8003ca78), "T5": (0x8001a9e4, 0x8001aa1c), "T6": (0x80049c70, 0x80049ca8),
         "T7": (0x80049d84, 0x80049dbc), "T8": (0x8005f808, 0x8005f83c),
         "SA": (0x80032964, 0x80032998), "SB": (0x80032830, 0x80032864), "SC": (0x8003c310, 0x8003c340),
         "SD": (0x8002f780, 0x8002f7b0)}
KPROF = {"rc4": {"K1": (0x8000A040, 0x8000A100), "K2": (0x8000FEE0, 0x8000FF40), "K3": (0x80009C38, 0x80009CF0),
                 "K4": (0x8000B4A4, 0x8000B500)},
         "rc3": {"K1": (0x8000A040, 0x8000A100), "K2": (0x8000FEE0, 0x8000FF40), "K3": (0x8000F010, 0x8000F040)},
         # rc4 line built WITHOUT --ach (2026-11-25 MiSTer 2 MB DIAG test discs): the dx stash pools then keep B100-B800
         "rc4na": {"K1": (0x8000A040, 0x8000A100), "K2": (0x8000FEE0, 0x8000FF40), "K3": (0x80009C38, 0x80009CF0)}}
KERNEL = KPROF["rc3"]
BOOT_AT = 0x8014e000                 # zero in the stock EXE image (0x800f229e-0x8014e500) and in every rc image
BOOT_MAX = 0x500
# DIAG_U8=1 (mvc 8mb frames, 2026-11-24, 8 MB TEST discs only): the whole runtime in upper RAM U8 (the free tail of the
# --frames8 R8 header page, below the 8 MB menu routine at 0x807dfe00), copied there by the boot stub; the EXE keeps only
# the hook words.  printf / puts hooks skipped when --vscpu already stubs them (its code owns the debug-string block).
U8 = os.environ.get("DIAG_U8") == "1"
U8SPAN = {"U": (0x807df200, 0x807dfe00)}
if U8: BOOT_AT, BOOT_MAX = 0x8014a000, 0x1800
SPANS = dict(BLOCK, **KERNEL)        # (pack() argument default)
# scratchpad 0x1f800180-0x1f8002c0: never written by the game (work/diag/sprobe.py: attract 9000 vbl + a tag battle;
# the game uses 0x000-0x099 and 0x300-0x3fd).  Not initialised: every value is either reset before use or harmless.
SCR = 0x1f800180
SCRV = ["v_frame", "v_stall", "v_lst", "v_hb", "v_lp", "v_seq", "v_try", "v_head", "v_kind", "v_pra", "v_old",
        "v_vs", "v_hbs", "v_slow",
        ("v_ins", 4), ("sv", 18), "sv_ca", "sv_pc", "sv_bv", "sv_sr", "sv_sp", ("sv_k", 4), ("ring", 4 * 8)]


def scr_syms():
    out, a = {}, SCR
    for v in SCRV:
        n, k = (v, 1) if isinstance(v, str) else v
        out[n] = a; a += 4 * k
    assert a <= 0x1f8002c0, hex(a)
    return out


RDF, RDB, RDTRY_SITE, RDTRY = 0x80024684, 0x8002468c, 0x800246cc, 0x80024644
VSF, VSB = 0x80010858, 0x80010860                 # libetc VSync entry (lui v0,0x8002; lw v0,-0x2f24(v0)) / after it
PRINTF, PUTS = 0x800145c8, 0x80014560
STOCK = {RDF: 0x27bdffb8, RDF + 4: 0xafb3003c, RDTRY_SITE: 0x0c009191,
         VSF: 0x3c028002, VSF + 4: 0x8c42d0dc, PRINTF: 0x240a00a0, PRINTF + 4: 0x01400008, PUTS: 0x240a00b0, PUTS + 4: 0x01400008}
SCENE, PHASE = 0x8007bdcc, 0x8007b828
DEFS = dict(IO=0x1f80, NR=8, WD=90, WDS=1800, HARD=300, LIVEMIN=3, LIVEY=212, VSB=VSB, LOOPS=0x8007b74c, FTAB=0x800255e4, DISP=0x8001e310,
            RDB=RDB, RDTRY=RDTRY, SCENE=SCENE, PHASE=PHASE)
GPW = """.macro GPW r
1:      lw    $at, 0x1814($t1)
        nop
        and   $at, $at, $t8
        beqz  $at, 1b
        nop
        sw    \\r, 0x1810($t1)
.endm
"""
FONT = ["111 101 101 101 111", "010 110 010 010 111", "111 001 111 100 111", "111 001 111 001 111",   # 0-3
        "101 101 111 001 001", "111 100 111 001 111", "111 100 111 101 111", "111 001 001 001 001",   # 4-7
        "111 101 111 101 111", "111 101 111 001 111", "010 101 111 101 101", "110 101 110 101 110",   # 8-B
        "011 100 100 100 011", "110 101 101 101 110", "111 100 110 100 111", "111 100 110 100 100",   # C-F
        "000 000 000 000 000"]                                                                         # blank
# Panel rows (docs/DIAG.md): one value per entry, n hex digits.  Table entries are halfwords (draw / ldv): IO and
# scratchpad 0x1f80xxxx, or kernel 0x8000xxxx (bit 15 set); low 2 bits = size (0 word, 1 halfword, 2 byte).
IOR = lambda a, sz=0: (a & 0xffff) | sz
PANEL = [[("v_kind", 6), ("v_frame", 6), ("v_stall", 4), ("v_slow", 4), ("v_head", 2), ("v_try", 2), ("v_old", 6)],
         [("sv_pc", 8), ("sv+68", 8), ("sv_sp", 8), ("sv_ca", 8)],
         [("sv_bv", 8), ("sv_sr", 8), ("sv+12", 8), ("sv+4", 8)],
         [("sv_k", 8), ("sv_k+4", 8), ("sv_k+8", 8), ("sv_k+12", 8)],
         [(IOR(0x1f801070, 1), 4), (IOR(0x1f801074, 1), 4), (IOR(0x1f8010f4), 8), (IOR(0x1f801814), 8)],
         [(IOR(0x1f8010a8), 8), (IOR(0x1f8010b8), 8), (IOR(0x1f8010c8), 8), (IOR(0x1f8010b0), 8)],
         [(IOR(0x1f801daa, 1), 4), (IOR(0x1f801dae, 1), 4), (IOR(0x1f801800, 2), 2), (0xff50, 4), (0xff58, 4),
          ("v_lp", 8)]]
PANEL_RING = "\x18\x18\x18\x18\n"
LIVE = [[("v_frame", 4), ("v_old", 6), ("sv_pc", 8)]]
LIVE_RING = "\x18\x18\x18"
# DIAG_STORE=1 (asdip lead, hwfix 2026-11-22): SPU-store / decoder-routing panel instead of the ring (class A freezes).
# Piece scopy (called by panel) copies the 16 decoder slots 0x80092b30, dshptr 0x8001b4f0 and the fake section's
# magic as dec_entry reads it (0x8020ff40, the 2 MB mirror) to scratchpad 0x1f800100 (never used by the game).
STORE = os.environ.get("DIAG_STORE") == "1"
if STORE:
    SP = lambda a: 0x100 + a                     # scratchpad 0x1f800100 + a (IO form)
    PANEL = [[("v_kind", 6), ("v_frame", 6), ("v_stall", 4), ("v_head", 2), ("v_old", 6)], PANEL[1],
             [("sv+12", 8), ("sv+16", 8), ("sv+20", 8), ("sv+24", 8)],          # a0 a1 a2 a3
             [("sv+64", 8), (0xff40, 8), (0xff50, 4), (0xff58, 4)],             # t9 DATA magic fetches errors
             [(SP(0x40), 8), (0xff48, 8), (0xffa8, 8), (SP(0x44), 8)],          # dshptr saved-decoder front-end FAKE magic
             [(SP(0), 8), (SP(4), 8), (SP(8), 8), (SP(12), 8)],
             [(SP(16), 8), (SP(20), 8), (SP(24), 8), (SP(28), 8)],
             [(SP(32), 8), (SP(36), 8), (SP(40), 8), (SP(44), 8)],
             [(SP(48), 8), (SP(52), 8), (SP(56), 8), (SP(60), 8)],             # decoder slots 0..15
             [(0xff60, 8), (0xff68, 8), (0xff70, 8), (0xff78, 8)],
             [(0xff80, 8), (0xff88, 8), (0xff90, 8), (0xff98, 8)]]   # owners {spu lo, section} x 4
    PANEL_RING = ""
SCOPY = """
# ------------------------------------------------------------------ scopy
scopy:  lui   $t0, 0x8009
        addiu $t0, $t0, 0x2b30
        lui   $t1, IO
        addiu $t1, $t1, 0x100
        addiu $t2, $zero, 16
1:      lw    $t3, 0($t0)
        addiu $t2, $t2, -1
        sw    $t3, 0($t1)
        addiu $t0, $t0, 4
        bnez  $t2, 1b
        addiu $t1, $t1, 4
        lui   $t0, 0x8002
        lw    $t3, -0x4b10($t0)                  /* dshptr */
        lui   $t0, 0x8021
        lw    $t4, -0xc0($t0)                    /* fake section magic through the mirror */
        sw    $t3, 0($t1)
        jr    $ra
        sw    $t4, 4($t1)
"""


def fmt(rows, ring):
    s, tab = "", []
    for r in rows:
        for v, n in r: s += chr(n); tab.append(v)
        s += "\n"
    return s.rstrip("\n") + ring, tab


def data_src():
    fp, tp = fmt(PANEL, "\n\x1d" + PANEL_RING * 8)
    fl, tl = fmt(LIVE, LIVE_RING)
    hw = lambda v: ("0x%04x" % v) if isinstance(v, int) else "(%s) & 0xffff" % v
    def tbl(name, t):
        return "# " + "-" * 66 + " %s\n%s:\n        .hword %s\n        .align 2\n" % (name, name, ", ".join(hw(v) for v in t))
    def by(name, s):
        return "# " + "-" * 66 + " %s\n%s:\n        .byte %s\n        .align 2\n" % (
            name, name, ",".join(str(ord(c)) for c in s + "\0"))
    out = tbl("d_tpan", tp) + tbl("d_tlive", tl) + by("d_fpan", fp) + by("d_flive", fl)
    out += "# " + "-" * 66 + " d_font\nd_font:\n        .hword %s\n        .align 2\n" % ",".join(
        str(int(g.replace(" ", ""), 2)) for g in FONT)
    pat = [(6 if b & 4 else 0) | (0x18 if b & 2 else 0) | (0x60 if b & 1 else 0) for b in range(8)]
    out += "# " + "-" * 66 + " d_pat\nd_pat:\n        .byte %s\n" % ",".join(str(x) for x in pat)
    return out


def source(fake=None):
    src = open(os.path.join(HERE, "diag.S")).read()
    NL = chr(10)
    if fake == "busy":         # TEST: the GPU looks busy until the hard limit (forced panel path)
        a = "idle:   /* v0 = 1 when the GPU takes CPU words now"
        src = src.replace(a, NL.join(["idle:   lui   $t0, IO", "        lw    $t1, %lo(v_stall)($t0)", "        nop",
                                      "        slti  $t1, $t1, HARD", "        beqz  $t1, idl2", "        nop",
                                      "        jr    $ra", "        move  $v0, $zero", "idl2:   "]) + " /* (fake busy)")
    if fake in ("hang", "busy"):   # the read after FAKEN ring pushes never ends (attempt loop spins): watchdog panel
        a = "rd_try: /* every read attempt (the retry loop head's jal 0x80024644) */" + NL
        assert a in src
        src = src.replace(a, a + NL.join(["        lui   $t0, IO", "        lw    $t1, %lo(v_seq)($t0)", "        nop",
                                          "        sltiu $t1, $t1, FAKEN", "fk:     beqz  $t1, fk", "        nop", ""]))
    if STORE:
        a = "        sw    $ra, %lo(v_pra)($k1)" + NL
        assert src.count(a) == 1
        src = src.replace(a, a + "        jal   scopy" + NL + "        nop" + NL) + SCOPY
    return src + "\n" + data_src()


def pack(src, defs, SPANS):
    """slib.pack with data pieces (d_*) excluded from the hazard check and macros prepended to every piece"""
    P = slib.pieces(src)
    allab = set().union(*(slib.labels(v) for v in P.values()))
    size = {}
    for k, v in P.items():
        d = dict(defs); d.update({l: 0x80021234 for l in allab - slib.labels(v)})
        size[k] = len(gas(GPW + v, 0x80020000, d)[0])
    free = {k: hi - lo for k, (lo, hi) in SPANS.items()}
    plan = {k: [] for k in SPANS}
    for f in sorted(P, key=lambda f: -size[f]):
        k = next((k for k in sorted(free, key=lambda k: free[k]) if free[k] >= size[f]), None)
        assert k, "no room for %s (%d bytes): %s" % (f, size[f], free)
        plan[k].append(f); free[k] -= size[f]
    text = {k: "".join(P[f] for f in fs) for k, fs in plan.items() if fs}
    own = {k: slib.labels(v) for k, v in text.items()}
    syms = {}
    for it in range(3):
        out = {}
        for k, t in text.items():
            d = dict(defs)
            for k2, ls in own.items():
                if k2 != k:
                    for l in ls: d[l] = syms.get(l, SPANS[k2][0])
            out[k], sy = gas(GPW + t, SPANS[k][0], d)
            for l in own[k]: syms[l] = sy[l]
    data = [(syms[f], syms[f] + size[f]) for f in P if f.startswith("d_")]
    for k, b in out.items():
        lo, hi = SPANS[k]
        assert lo + len(b) <= hi, (k, len(b), hi - lo)
        bad = [h for h in hazard.hazards(b, lo) if not any(a <= h[0] < e for a, e in data)]
        assert not bad, "load-delay hazards in %s: %s" % (k, bad)
    return out, syms, plan, size, free


def j(op, t): return (op << 26) | (t >> 2 & 0x3ffffff)


def build(build_id=0x0410, fake=None, fakeval=40, spans=None):
    spans = spans or SPANS
    defs = dict(DEFS, BUILD=build_id, FAKEN=fakeval, **scr_syms())
    src = source(fake)
    defs.update(VEC=0x08000000)                       # `j exc` depends on exc: two passes
    out, syms, plan, size, free = pack(src, defs, spans)
    e = syms["exc"]
    defs.update(VEC=j(2, e))
    out, syms, plan, size, free = pack(src, defs, spans)
    assert syms["exc"] == e
    patches = [(spans[k][0], b) for k, b in out.items()]
    w = lambda x: struct.pack("<I", x)
    patches += [(RDF, w(j(2, syms["rd_in"])) + w(0)), (VSF, w(j(2, syms["vs_in"])) + w(0)), (RDTRY_SITE, w(j(3, syms["rd_try"])))]
    if not (U8 and os.environ.get("DIAG_NOPF") == "1"):
        patches += [(PRINTF, w(j(2, syms["pf_cap"])) + w(0x240d0003)), (PUTS, w(j(2, syms["pf_cap"])) + w(0x240d0004))]
    info = dict(plan=plan, size=size, free=free, syms={k: v for k, v in syms.items()}, defs=defs)
    return patches, info


# ------------------------------------------------------------------------------------------------ disc patching
def mtap_patches(read):
    sys.path.insert(0, os.path.join(GAME, "tools", "mtap"))
    import mvcmtap
    p, c = mvcmtap.patches(read)
    return p


def find_exe(path):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import iso
    d = iso.Disc(path)
    for nm, lba, sz, fl in d.walk():
        if nm.upper().startswith(("SLUS_010.59", "SLPS_023.68")): return lba, sz
    raise SystemExit("SLUS_010.59 not found")


WIPE_AT = 0x801ff800                 # stack area (as the logo cards' 0x801ff000 wipe routine; a different I-cache line)


def boot_stub(segs, prev_pc0):
    """pc0 chain: copy each kernel segment (images right behind the stub) to its address, then a 6-word wipe routine
    to WIPE_AT, which clears the whole stub area (the game expects the EXE image's zero area zero: a stub left there
    broke every tag battle load in Beetle, obj+0x60 NULL) and jumps to the previous pc0"""
    NL = chr(10)
    wipe, _ = gas(NL.join(["1:      sw    $zero, 0($t0)", "        addiu $t0, $t0, 4", "        bne   $t0, $t1, 1b",
                           "        nop", "        j     0x%x" % prev_pc0, "        nop", ""]), WIPE_AT)
    segs = list(segs) + [(WIPE_AT, wipe)]
    def asm(srcs, end):
        code = []
        for i, (dst, d) in enumerate(segs):
            code += ["        lui   $t0, 0x%x" % (srcs[i] >> 16), "        ori   $t0, $t0, 0x%x" % (srcs[i] & 0xffff),
                     "        lui   $t1, 0x%x" % (dst >> 16), "        ori   $t1, $t1, 0x%x" % (dst & 0xffff),
                     "        addiu $t2, $zero, %d" % ((len(d) + 3) // 4),
                     "1:      lw    $t3, 0($t0)", "        addiu $t0, $t0, 4", "        addiu $t2, $t2, -1",
                     "        sw    $t3, 0($t1)", "        bnez  $t2, 1b", "        addiu $t1, $t1, 4"]
        code += ["        lui   $t0, 0x%x" % (BOOT_AT >> 16), "        ori   $t0, $t0, 0x%x" % (BOOT_AT & 0xffff),
                 "        lui   $t1, 0x%x" % (end >> 16), "        ori   $t1, $t1, 0x%x" % (end & 0xffff),
                 "        j     0x%x" % WIPE_AT, "        nop", ""]
        return gas(NL.join(code), BOOT_AT)[0]
    n = len(asm([0] * len(segs), BOOT_AT))
    srcs, pos, data = [], BOOT_AT + n, b""
    for dst, d in segs:
        d = d + bytes(-len(d) % 4); srcs.append(pos); pos += len(d); data += d
    b = asm(srcs, pos)
    assert len(b) == n
    return b + data


def patch_disc(src, name, build_id, nomtap=False, fake=None, chd=True, fakeval=40, kprof="rc4"):
    from mkdisc import fix_sector
    tmp = None
    if src.lower().endswith(".chd"):
        tmp = tempfile.mkdtemp(dir=os.path.join(GAME, "build"))
        subprocess.check_call([toolenv.chdman(), "extractcd", "-i", src, "-o", os.path.join(tmp, "x.cue"),
                               "-ob", os.path.join(tmp, "x.bin"), "-f"], stdout=subprocess.DEVNULL)
        src = os.path.join(tmp, "x.bin")
    out_bin = os.path.join(GAME, "build", name + ".bin")
    shutil.copyfile(src, out_bin)
    if tmp: shutil.rmtree(tmp, ignore_errors=True)
    lba, sz = find_exe(out_bin)
    f = open(out_bin, "r+b")
    def rd(lba_):
        f.seek(lba_ * 2352); return bytearray(f.read(2352))
    exe = bytearray()
    for s in range((sz + 2047) // 2048): exe += rd(lba + s)[24:24 + 2048]
    stock = open(os.path.join(GAME, "disc", "SLUS_010.59"), "rb").read()
    off = lambda a: a - EXE_BASE + EXE_HDR
    orig = bytes(exe)
    assert struct.unpack_from("<I", exe, 0x18)[0] == EXE_BASE and EXE_BASE + struct.unpack_from("<I", exe, 0x1c)[0] > BOOT_AT + BOOT_MAX
    if nomtap:
        for a, d in mtap_patches(lambda a, n: stock[off(a):off(a) + n]):
            assert exe[off(a):off(a) + len(d)] == d, "--nomtap: disc word at %08x is not mvcmtap's" % a
            exe[off(a):off(a) + len(d)] = stock[off(a):off(a) + len(d)]
    if U8 and struct.unpack_from("<I", exe, off(PRINTF))[0] != STOCK[PRINTF]:
        os.environ["DIAG_NOPF"] = "1"                 # (--vscpu: printf / puts already `jr ra` stubs)
    for a, wv in STOCK.items():
        if U8 and a in (PRINTF, PRINTF + 4, PUTS, PUTS + 4) and os.environ.get("DIAG_NOPF") == "1": continue
        assert struct.unpack_from("<I", exe, off(a))[0] == wv, "hook site %08x not stock" % a
    if U8:
        KERNEL = dict(U8SPAN); spans = dict(U8SPAN)
    else:
        for k, (lo, hi) in BLOCK.items():
            assert exe[off(lo):off(hi)] == stock[off(lo):off(hi)], "span %s not stock" % k
        KERNEL = KPROF[kprof]
        spans = dict(BLOCK, **KERNEL)
        for k, (lo, hi) in EXTRA.items():
            if exe[off(lo):off(hi)] == stock[off(lo):off(hi)]: spans[k] = (lo, hi)
    assert exe[off(BOOT_AT):off(BOOT_AT) + BOOT_MAX] == bytes(BOOT_MAX), "boot stub area not zero"
    patches, info = build(build_id, fake, fakeval, spans)
    kb = []
    for a, d in patches:
        if a < EXE_BASE or a >= 0x80200000:
            assert any(lo == a for lo, hi in KERNEL.values()); kb.append((a, d)); continue
        exe[off(a):off(a) + len(d)] = d
    pc0 = struct.unpack_from("<I", exe, 0x10)[0]
    chain = None
    if kb:
        ENTRY = 0x800106e0          # the game's entry: the last pc0 link (logo card 2 / ach stub) jumps there; keep
        jw = [a_ for a_ in range(0x80100000, 0x8014e000 if U8 else 0x80148000, 4)   # the header pc0 (tltest.TL.logo keys on it)
              if struct.unpack_from("<I", exe, off(a_))[0] == j(2, ENTRY)]
        if pc0 != ENTRY and not ((U8 or os.environ.get("DIAG_PC0") == "1") and not jw):
            assert len(jw) == 1, "the boot chain's exit `j 0x800106e0`: %s" % jw
            bs = boot_stub(kb, ENTRY)
            struct.pack_into("<I", exe, off(jw[0]), j(2, BOOT_AT)); chain = (hex(jw[0]), hex(ENTRY))
        else:
            bs = boot_stub(kb, pc0)
            struct.pack_into("<I", exe, 0x10, BOOT_AT); chain = ("pc0", hex(pc0))
        assert len(bs) <= BOOT_MAX, len(bs)
        exe[off(BOOT_AT):off(BOOT_AT) + len(bs)] = bs
    nsec = 0
    for s in range((sz + 2047) // 2048):
        if exe[s * 2048:(s + 1) * 2048] == orig[s * 2048:(s + 1) * 2048]: continue
        sec = rd(lba + s); sec[24:24 + 2048] = exe[s * 2048:(s + 1) * 2048]; fix_sector(sec)
        f.seek((lba + s) * 2352); f.write(sec); nsec += 1
    f.close()
    open(os.path.join(GAME, "build", name + ".cue"), "w").write(
        'FILE "%s.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n' % name)
    info.update(exe_lba=lba, sectors=nsec, build=build_id, nomtap=nomtap, fake=fake, spans=spans, prev_pc0=pc0,
                kernel=[(hex(a), len(d)) for a, d in kb], kprof=kprof, chain=chain)
    json.dump(info, open(os.path.join(GAME, "build", name + ".diag.json"), "w"), indent=1)
    if chd:
        subprocess.check_call([toolenv.chdman(), "createcd", "-i", os.path.join(GAME, "build", name + ".cue"),
                               "-o", os.path.join(GAME, "build", name + ".chd"), "-f"], stdout=subprocess.DEVNULL)
    return info


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    fake = next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--fake=")), None)
    fv = int(next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--fakeval=")), "40"))
    if a[0] == "build":
        p, info = build(int(a[1], 16) if len(a) > 1 else 0x0410, fake, fv, dict(BLOCK, **EXTRA, **KPROF["rc4"]))
        print("plan", info["plan"]); print("free", info["free"])
        print({k: hex(v) for k, v in sorted(info["syms"].items(), key=lambda x: x[1]) if not k.startswith(".")})
    elif a[0] == "disc":
        kp = next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--kernel=")), "rc4" if a[3] >= "0400" else "rc3")
        info = patch_disc(a[1], a[2], int(a[3], 16), "--nomtap" in sys.argv, fake, "--nochd" not in sys.argv, fv, kp)
        print("DIAG disc %s: %d EXE sectors, plan %s, free %s" % (a[2], info["sectors"], info["plan"], info["free"]))
