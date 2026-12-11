"""Multitap 2-4 players for MvC (SLUS-01059), mktag.py --mtap: common/mtap/mtcore.c with tools/mtap/mtgame.h.
Notes: games/mshvsf/docs/MULTITAP.md "mtap04" (shared design), games/mvc/work/mtap/mvc_padmap.md (MvC addresses).

Home: the Psy-Q debug-message strings 0x80010000-0x80010620 (printf / puts arguments only; printf A0 0x3f stub
0x800145c8 and puts B0 0x3f stub 0x80014560 -> jr ra).  The two libcd jump tables in the block (0x80010490, lw
0x80015074; 0x800105b0, lw 0x800177a8) move to 0x800105f8 / 0x8001060c.  Second span: the SDK copyright string
0x8001d0f4-0x8001d14c (no reference).  0x80010620.. is live (jump tables, start code).
Hook 0x80024d44 (the builder's own `jal 0x8002489c` key-mapper call) -> mt_tick, which writes our raw words and then
runs the mapper (mtgame.h MT_AFTER).
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "common", "mtap")))
import mtpatch

CFG = dict(
    dir=HERE,
    spans=[(0x80010000, 0x800105f8), (0x8001d0f4, 0x8001d14c)],
    strings=[(0x80010000, 0x80010620)],
    tables=[(0x80010490, 0x800105f8, 0x80015074, 0x8c220490), (0x800105b0, 0x8001060c, 0x800177a8, 0x8c2205b0)],
    hook=(0x80024d44, 0x0C009227),                                  # jal 0x8002489c (key mapper, end of the builder)
    mask=(0x80024c08, bytes.fromhex("~~~~~~~~~~~~~~~~")),           # addiu sp,sp,-0x18; sw ra,0x14(sp)
    stubs=[(0x800145c8, bytes.fromhex("~~~~~~~~~~~~~~~~")),         # printf (A0 0x3f)
           (0x80014560, bytes.fromhex("~~~~~~~~~~~~~~~~"))],        # puts (B0 0x3f)
    spare=[(0x8001d0f4, 0x8001d14c, b"Library Programs")],
)


def code(defines=None): return mtpatch.code(CFG, defines)
def patches(read, defines=None): return mtpatch.patches(CFG, read, defines)


if __name__ == "__main__":
    E = open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..", "disc", "SLUS_010.59"), "rb").read()
    p, c = patches(lambda a, n: E[0x800 + a - 0x80010000:0x800 + a - 0x80010000 + n])
    print(c["used"], c["free"], [(hex(a), len(d)) for a, d in c["segs"]], {k: hex(v) for k, v in c["sym"].items() if k.startswith(("mt_", "V"))})


# ---- vs CPU (mktag --vscpu, needs --mtap): common/mtap/mtcore.c + mtvsui.c with MT_VSCPU.
# Spans: the same EXE block (resident); the select module after SEL01's sector-rounded end (0x801edcec, a SEL01 copy at
# the disc end carries it: games/mvc/work/vscpu/select_re.md); kernel 0x8000A040-0x8000A100 (.kc: fight code copied by
# the select module) and 0x8000C790-0x8000C7F0 (.kz: vars, zero at boot): the top of achbuild span C110-C7F0 (real-PS1
# proven), cut from dxahead's side-1 stash pool C100-C800 when --vscpu (tools/speed4/dxahead.py); rc4.12's achievements
# core took the A040 / FEE0 spans planned first.
SEL_BASE, SEL_SIZE, SEL_LIMIT = 0x8018dcec, 392352, 0x801fa000
SEL_END = SEL_BASE + ((SEL_SIZE + 2047) & ~2047)              # 0x801edcec
FTAB_SEL01 = 0x8002617c                                       # file table entry 371 (MSF + size)
# The module lives INSIDE SEL01 (written in place, same size / file table entry): the tail of entry 1's DSP buffer.  This
# hack always loads SP_SEL4 (selscreen.py) to 0x801c3da0-0x801e35a0; stock VERSUS loaded SP_SEL3 over the whole range up to
# 0x801ee5a0, so those file bytes are dead.  (A grown SEL01 broke ARCADE: every SEL01 read between matches wrote past its
# end into RAM the ARCADE fights keep.)
MOD_AT = 0x801ed180
CFG_V = dict(CFG, spans=[CFG["spans"][0], (MOD_AT, SEL_BASE + SEL_SIZE, "vsui"), (0x8000C6D0, 0x8000C790, ".kc"),
                         (0x8000C790, 0x8000C7F0, ".kz")])
DEF_V = dict(MT_VSCPU=1)


def code_v(): return mtpatch.code(CFG_V, DEF_V)
def patches_v(read): return mtpatch.patches(CFG_V, read, DEF_V)
SELMAIN, SELMAIN_PTR = 0x8018e948, 0x801b017c                 # select main, reached through this SEL01 table word


def _unused_vsel_len():
    """bytes after SEL01's sector-rounded end: the select module + the kernel-code copy source"""
    c = code_v()
    sp = lambda a: next(s for s in CFG_V["spans"] if s[0] <= a < s[1])
    return sum(len(d) for a, d in c["segs"] if len(sp(a)) > 2 and sp(a)[2] in ("vsui", ".kc"))


TRAMP = 0x8019bcd4                                            # SEL01 function never referenced (124 B; static scan in SEL01 + EXE)


def trampoline(sym):
    """select main's table word -> here: module magic intact ? j vs_selmain : j select main (the module area is
    overwritten on the ARCADE stage screen: a bigger DSP load)"""
    import struct
    m = sym["vs_magic"]; hi = (m + 0x8000) >> 16; lo = m & 0xffff
    j = lambda t: 0x08000000 | (t >> 2 & 0x03FFFFFF)
    w = [0x3C080000 | hi, 0x8D080000 | lo,                        # lui t0, hi; lw t0, lo(t0)
         0x3C095550, 0x35295356,                                   # t1 = 'VSPU'
         0x15090003, 0,                                            # bne t0, t1, +3; nop
         j(sym["vs_selmain"]), 0, j(SELMAIN), 0]
    return struct.pack("<%dI" % len(w), *w)


def sel01_patches(mtc):
    """[(file offset, bytes)] for SEL01 (in place): the module, the trampoline, select main's table word -> trampoline"""
    import struct
    oa, od = mtc["ovl"]
    assert oa == MOD_AT and oa + len(od) <= SEL_BASE + SEL_SIZE
    return [(oa - SEL_BASE, od), (SELMAIN_PTR - SEL_BASE, struct.pack("<I", TRAMP)), (TRAMP - SEL_BASE, trampoline(mtc["sym"]))]


# ---- (rc4.15) VERSUS CPU main-menu row without multitap (mktag --vscpu without --mtap; common/mtap MT_VSMENU): no SIO
# driver, no setup panel, no SEL01 module (its bytes were the VS screen's bottom-left texture), no kernel RAM: everything
# resident in the EXE debug-string block (the copyright spare span is --titlefix's: not used).  mt_select = mtmenu.h's lean one.
CFG_M = dict(CFG, spans=[CFG["spans"][0]], keep=("mt_tick", "mt_mask_v", "mt_vsconf"))
DEF_M = dict(MT_VSCPU=1, MT_VSMENU=1, MT_OWN_SELECT=1)
if "--ps23" in sys.argv:                 # (MvC 1.1 #17) mt_tick calls the PS2 / PS3 tick (gameplay/ps23.py TICK) first
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gameplay")); import ps23
    DEF_M["MT_PS23"] = "0x%08xu" % ps23.TICK


def code_m(): return mtpatch.code(CFG_M, DEF_M)
def patches_m(read): return mtpatch.patches(CFG_M, read, DEF_M)


def sel01_patches_m(mtc):
    """[(file offset, bytes)] for SEL01 (in place): only the module (mt_tick calls it while its magic is there)"""
    oa, od = mtc["ovl"]
    assert oa == MOD_AT and oa + len(od) <= SEL_BASE + SEL_SIZE
    return [(oa - SEL_BASE, od)]


# ---- (MvC 1.1) TEAM VERSUS (mktag --vscpu --teamvs, no --mtap): common/mtap/mtteam.c with mtgame.h + mtteam.h replaces the
# menu-mode build of the VERSUS CPU row (games/mvc/docs/TEAM_VERSUS.md).  code_m / patches_m (mktag's --vscpu block,
# mvcach.vsconf_words, ps23) take it when --teamvs is on the command line.  Spans: the debug-string block (as menu mode)
# + class-N EXE spans (work/exedead/survey.json "never reached", stock in mvc_11_a3; TRAP TEST mvc_11_trtv, CODESPACE.md)
# + the draw hook 0x80022ffc (`jal 0x800252a0` -> `jal mt_draw`, the first call after the frame begin).
TEAMVS = "--teamvs" in sys.argv
NSPANS = [(0x800126b0, 0x800128a8), (0x8001aa1c, 0x8001ab80), (0x8001cf58, 0x8001d0a8), (0x80023438, 0x80023558),
          (0x800142cc, 0x800143c8), (0x80014188, 0x80014260), (0x8001c5b4, 0x8001c68c), (0x80044c2c, 0x80044cd8),
          (0x8001a7e4, 0x8001a874), (0x8002bd20, 0x8002bdc8),
          (0x8001eab0, 0x8001eb30), (0x8001ae2c, 0x8001aea8), (0x80011f88, 0x80012000),
          (0x8001a96c, 0x8001a9e4), (0x8001abb4, 0x8001ac24), (0x80017738, 0x800177a8), (0x80017508, 0x80017574),
          (0x800146d4, 0x80014740), (0x8001924c, 0x800192ac), (0x8002bfe4, 0x8002c040), (0x80011a78, 0x80011ac8),
          (0x8008657c, 0x800865cc), (0x80015f24, 0x80015f70), (0x80022394, 0x800223d8), (0x80013fb0, 0x80013ff0),
          (0x80086628, 0x80086668)]
# (2026-11-30 poke trap test, work/teamvs/trapbis2.py: break-filled after the EXE load, boot -> menu -> ARCADE fight;
#  these class-N runs FAILED (boot / menu code the survey missed): 8001af4c 800114e4 8001ba8c 8001443c 80017114
#  8001bf14 8001b398 80010b2c 800117cc 80086a2c 80025214 80020e98 800873ac 80024840 8001c238 800247b0 8001b864;
#  0x80045e88-0x80045f04 passed that but froze the ARCADE START shortcut (regress startcut1/2 on the trap disc mvc_11_trtv3))
# (MvC 1.1 r6) 0x8001797c-0x80017a04 and 0x80011d50-0x80011dd4 left the list: the TEAM VERSUS code never used them
# (stock in mvc_11_r5) and gameplay/fix11.py (--winmusic, --vcmusic) owns them now (the packer's result is unchanged).
FIX11_SPANS = ((0x8001797c, 0x80017a04), (0x80011d50, 0x80011dd4))
DRAW = (0x80022ffc, 0x0c0094a8)
CFG_T = dict(CFG, spans=sorted([CFG["spans"][0]] + NSPANS, key=lambda sp: sp[1] - sp[0]),   # (ascending: first fit = best fit)
             keep=("mt_tick", "mt_mask_v", "mt_vsconf", "mt_draw"), src="mtteam.c", obj="objtv", tries=3000)
DEF_T = {k: v for k, v in DEF_M.items() if k == "MT_PS23"}


def _stock_exe(a, n):
    E = open(os.path.join(HERE, "..", "..", "disc", "SLUS_010.59"), "rb").read()
    return E[0x800 + a - 0x80010000:0x800 + a - 0x80010000 + n]


def code_t():
    import struct
    c = mtpatch.code(CFG_T, DEF_T)
    c["hooks"].append((DRAW[0], struct.pack("<I", mtbuild_jal(c["sym"]["mt_draw"])), struct.pack("<I", DRAW[1])))
    return c


def mtbuild_jal(t): return 0x0C000000 | ((t >> 2) & 0x03FFFFFF)


def patches_t(read):
    import struct
    out, c = mtpatch.patches(CFG_T, read, DEF_T)
    for lo, hi in NSPANS:
        assert read(lo, hi - lo) == _stock_exe(lo, hi - lo), "teamvs: EXE span %08x-%08x not stock" % (lo, hi)
    assert read(DRAW[0], 4) == struct.pack("<I", DRAW[1]), "teamvs: draw hook %08x not stock" % DRAW[0]
    jw = struct.pack("<I", mtbuild_jal(c["sym"]["mt_draw"]))
    c["hooks"].append((DRAW[0], jw, struct.pack("<I", DRAW[1])))
    return out + [(DRAW[0], jw)], c


if TEAMVS:
    code_m, patches_m = code_t, patches_t
elif os.environ.get("TEAMVS_TRAPFILL") == "1":   # TEST discs (trap test of NSPANS): the menu-mode build + `break` in every NSPANS word
    _patches_m0 = patches_m

    def patches_m(read):
        out, c = _patches_m0(read)
        for lo, hi in NSPANS:
            assert read(lo, hi - lo) == _stock_exe(lo, hi - lo), "teamvs trap: %08x not stock" % lo
        return out + [(lo, bytes.fromhex("0d000000") * ((hi - lo) // 4)) for lo, hi in NSPANS], c
