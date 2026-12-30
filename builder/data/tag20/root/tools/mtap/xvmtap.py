"""Multitap 2-4 players for XvSF (SLUS-00627), mktagdisc --mtap: common/mtap/mtcore.c with tools/mtap/mtgame.h.
Notes: games/mshvsf/docs/MULTITAP.md "mtap04" (shared design), work/mtap/xvsf_padmap.md (XvSF addresses).

Home: the Psy-Q debug-message strings 0x80010000-0x80010894 (printf / puts arguments only; printf A0 0x3f stub
0x800192d0 and puts B0 0x3f stub 0x80019248 -> jr ra).  Kept: "none" 0x80010108, the 1.4 code 0x80010420-0x800104f8
with "CD001" before it, "." / ".." 0x80010508.  The libcd jump table 0x800102c0 (lw 0x8001311c) moves to 0x80010880.
"""
import hashlib, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "common", "mtap")))
import mtpatch

_ob = lambda h: bytes(b ^ 0x5a for b in bytes.fromhex(h))   # stock words, stored masked (no game words in the sources)
CFG = dict(
    dir=HERE,
    spans=[(0x80010510, 0x80010880), (0x8001010c, 0x80010418), (0x80010000, 0x80010108)],
    strings=[(0x80010000, 0x80010108), (0x8001010c, 0x80010418), (0x80010510, 0x80010894)],
    tables=[(0x800102c0, 0x80010880, 0x8001311c, 0x8c2202c0)],
    hook=(0x8002c968, 0x0C00B1CB),                                  # jal 0x8002c72c (per-frame raw-word builder)
    mask=(0x8002c70c, _ob("b2a5e77d4a5ae5f5")),           # addiu sp,sp,-0x18; sw ra,0x10(sp)
    stubs=[(0x800192d0, _ob("fa5a507e525a1a5b")),         # printf (A0 0x3f)
           (0x80019248, _ob("ea5a507e525a1a5b"))],        # puts (B0 0x3f)
)


def apply(exe_read, exe_write):
    p, c = mtpatch.patches(CFG, exe_read)
    for a, d in p:
        exe_write(a, d)
    print("mtap: %d bytes in %s (%d free), mt_tick %08x, mt_mask %08x" % (c["used"], [(hex(a), len(d)) for a, d in c["segs"]],
                                                                          c["free"], c["sym"]["mt_tick"], c["sym"]["mt_mask"]))
    return c


if __name__ == "__main__":
    E = open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..", "work", "mtap", "x14_c1.exe"), "rb").read()
    p, c = mtpatch.patches(CFG, lambda a, n: E[0x800 + a - 0x80010000:0x800 + a - 0x80010000 + n])
    print(c["used"], c["free"], [(hex(a), len(d)) for a, d in c["segs"]], {k: hex(v) for k, v in c["sym"].items() if k.startswith(("mt_", "V"))})


# ---- vs CPU (mktagdisc --vscpu, needs --mtap): common/mtap/mtcore.c + mtvsui.c with MT_VSCPU.  Resident (incl. the
# .kc fight code and .kz vars: no kernel RAM in XvSF) in the same string-block spans; the select module right after
# SELECT.BIN's 8-aligned end inside a longer SELECT.BIN copy (file table entry 1 repointed; the select init puts its
# heap after the file's end, so it moves up with the copy: work/vscpu_xvmsh.md).
SEL_BASE, SEL_SIZE = 0x80098000, 167564 if os.environ.get("XV_PORT") == "jp" else 167108       # (region tree: the other file's length)
SEL_END = (SEL_BASE + SEL_SIZE + 7) & ~7                      # 0x800c0cc8
SEL_JAL, SEL_JAL_ORIG = 0x8009c260, 0x0C000000 | (0x8009e4a8 >> 2 & 0x03FFFFFF)    # jal 0x8009e4a8 (per select frame)
FTAB_SELECT = 0x8003d91c + 8 * 1
CFG_V = dict(CFG, spans=CFG["spans"] + [(SEL_END, SEL_END + 0x1000, "vsui")])
DEF_V = dict(MT_VSCPU=1)


def apply_v(exe_read, exe_write):
    import struct
    p, c = mtpatch.patches(CFG_V, exe_read, DEF_V)
    for a, d in p:
        exe_write(a, d)
    assert "ovl" in c and c["ovl"][0] == SEL_END
    print("mtap+vscpu: %d bytes in %s (%d free), module %d B at %08x" % (c["used"], [(hex(a), len(d)) for a, d in c["segs"]],
                                                                         c["free"], len(c["ovl"][1]), SEL_END))
    return c


def select_copy(sel, c):
    """SELECT.BIN as built -> + padding to its 8-aligned end + the module; the per-frame jal -> vs_selmain"""
    import struct
    assert len(sel) == SEL_SIZE
    b = bytearray(sel + bytes(SEL_END - SEL_BASE - len(sel)))
    o = SEL_JAL - SEL_BASE
    assert struct.unpack_from("<I", b, o)[0] == SEL_JAL_ORIG, "SELECT.BIN per-frame jal not stock"
    struct.pack_into("<I", b, o, 0x0C000000 | (c["sym"]["vs_selmain"] >> 2 & 0x03FFFFFF))
    return bytes(b) + c["ovl"][1]


# ---- VERSUS CPU main-menu row (mktagdisc --vsmenu, 2026-11-23: replaces --mtap / --vscpu; no multitap, no SIO, no seat
# panel): the vs CPU core with MT_VSMENU in the string block, mt_select in the SELECT.BIN copy (as --vscpu, but the
# per-frame jal stays stock: no panel); the menu wrapper
# (tools/mtap/mtmenu.h) is reached by EX OPTIONS' ex_menuin through a fixed trampoline at MENU_J (first string-block word).
MENU_J, VSMODE = 0x80010000, 0x80010008            # trampoline (EX calls it), mt_vsmode (the achievements runtime reads it)
CFG_M = dict(CFG, spans=[(MENU_J, MENU_J + 8, "mt_menu_j"), (VSMODE, VSMODE + 4, "vsmbyte"), (VSMODE + 4, 0x80010108)] + CFG["spans"][:2]
             + [(SEL_END, SEL_END + 0x1000, "vsui")],                 # mt_select: in the SELECT.BIN copy, as --vscpu
             keep=("mt_tick", "mt_mask_v", "mt_menu_j"))


def apply_m(exe_read, exe_write, ex_sym, flush):
    defs = dict(MT_VSCPU=1, MT_VSMENU=1, MT_EXACH="0x%08xu" % ex_sym["ex_achmenu"], MT_EXMENUIN="0x%08xu" % ex_sym["ex_menuin"],
                MT_FLUSH="0x%08xu" % flush, MT_MENU_Y7="0x%x" % EX_LAYOUT["EX_MENU_Y"], MT_MENU_STEP7="0x%x" % EX_LAYOUT["EX_MENU_STEP"])
    p, c = mtpatch.patches(CFG_M, exe_read, defs)
    assert "ovl" in c and c["ovl"][0] == SEL_END and c["sym"]["mt_menu_j"] == MENU_J and c["sym"]["mt_vsmode"] == VSMODE and "vs_selmain" not in c["sym"]
    for a, d in p:
        exe_write(a, d)
    print("vsmenu: %d bytes in %s (%d free), mt_tick %08x, mt_vsmenu %08x, V %08x" % (c["used"], [(hex(a), len(d)) for a, d in c["segs"]],
          c["free"], c["sym"]["mt_tick"], c["sym"]["mt_vsmenu"], c["sym"]["V"]))
    return c


DEF_M = None   # (tests: mtpatch.code(CFG_M, DEF_M) needs the EX symbols; use the build log / sym dump instead)
import expatch as _ex   # (layout of the 7-line menu)
EX_LAYOUT = _ex.LAYOUT


def select_copy_m(sel, c):
    """--vsmenu: SELECT.BIN as built -> + padding to its 8-aligned end + the module (no per-frame hook: no panel)"""
    assert len(sel) == SEL_SIZE
    return sel + bytes(SEL_END - SEL_BASE - len(sel)) + c["ovl"][1]


# ---- (XvSF 1.5) TEAM VERSUS (mktagdisc --teamvs, replaces --vsmenu's core; docs/TEAM_VERSUS.md): common/mtap/mtteam.c with
# mtgame.h + mtteam.h (+ mtmenu.h: the same fixed slots MENU_J / VSMODE, row 3 = TEAM VERSUS).  mt_draw runs at the end of
# mt_tick (after the frame's logic, before its DrawOTag): no draw hook.  Three places (mtteam.h MT_TIERS):
#   EXE: the string-block spans of --vsmenu (resident: mt_tick, mt_gate, mt_mask_v, mt_read, the menu row, vars)
#   module: right after SELECT.BIN's 8-aligned end in the longer SELECT.BIN copy (as --vsmenu's): the select-only code +
#        data + the panel's glyph slots, then the source of the copy:
#   INTR (.kc): the select + fight per-frame code, copied by mt_gate on every TEAM VERSUS select frame into the unused bottom
#        of libetc's 4 KB interrupt-callback stack (intrEnv 0x80021044: jmp_buf, then the stack, SP 0x80022024; cleared by
#        startIntr at boot; callbacks never below 0x80021e00 afterwards: work/x15/tv/intrw.py, 2 MB + 8 MB runs)
INTR = (0x80021074, 0x80021c00)                     # 2,956 B; 1,060 B left above it for the callbacks (deepest seen 0x80021eec)
SELDATA = ("tvlabs", "tvhelp", "tvtpl", "tvprim", "tvpfr", "tvdg", "tvglyph")   # mtteam.c's / mtteam.h's select-only data -> module
DEF_T0 = dict(MT_TIERS=1)


def _cfg_t(sizes=None):
    """spans: fixed slots, module ("vsui" + one span per SELDATA section, back to back from SEL_END), INTR, EXE string block"""
    sz = sizes or {}
    mo = SEL_END if sizes else 0x80300000              # (first pass: roomy dummy module, sizes only)
    m = [(mo, mo + (sz["vsui"] if sizes else 0x8000), "vsui")]
    a = m[0][1]
    for t in SELDATA:
        n = (sz.get(t, 0x2000) + 3) & ~3
        m.append((a, a + n, t)); a += n
    return dict(CFG, spans=[(MENU_J, MENU_J + 8, "mt_menu_j"), (VSMODE, VSMODE + 4, "vsmbyte")] + m + [(INTR[0], INTR[1], ".kc")]
                + sorted([(VSMODE + 4, 0x80010108)] + CFG["spans"][:2], key=lambda sp: sp[1] - sp[0]),
                keep=("mt_tick", "mt_mask_v", "mt_menu_j"), src="mtteam.c", obj="objtv", tries=3000)


CFG_T = _cfg_t()


def code_t(ex_sym, flush):
    """two passes (the module packed back to back from SEL_END); c["exe"] [(addr, bytes)], c["ovl"] (module address, bytes)"""
    import struct
    defs = dict(DEF_T0, MT_EXACH="0x%08xu" % ex_sym["ex_achmenu"], MT_EXMENUIN="0x%08xu" % ex_sym["ex_menuin"],
                MT_FLUSH="0x%08xu" % flush, MT_MENU_Y7="0x%x" % EX_LAYOUT["EX_MENU_Y"], MT_MENU_STEP7="0x%x" % EX_LAYOUT["EX_MENU_STEP"])
    if "--tagopt" in sys.argv: defs["MT_TAG_OFF"] = "0x%08xu" % ex_sym["ex_opt"]
    c = mtpatch.code(CFG_T, defs)
    sp = lambda cfg, a: next(x for x in cfg["spans"] if x[0] <= a < x[1])
    sizes = {sp(CFG_T, a)[2]: len(d) for a, d in c["segs"] if len(sp(CFG_T, a)) > 2}
    cfg = _cfg_t(sizes); cfg["obj"] = CFG_T["obj"]
    c = mtpatch.code(cfg, defs)
    s = c["sym"]
    mo = SEL_END
    kc = [(a, d) for a, d in c["segs"] if INTR[0] <= a < INTR[1]]
    exe = [(a, d) for a, d in c["segs"] if 0x80010000 <= a < 0x80010880]
    mod = [(a, d) for a, d in c["segs"] if mo <= a < 0x80100000]
    assert len(exe) + len(mod) + len(kc) == len(c["segs"]) and len(kc) == 1, "teamvs: a segment outside its place"
    mb = bytearray(max(a + len(d) for a, d in mod) - mo)
    for a, d in mod: mb[a - mo:a - mo + len(d)] = d
    mb += bytes(-len(mb) % 4)
    ka, kd = kc[0]; kd = kd + bytes(-len(kd) % 4)
    assert ka == INTR[0] and s["vs_magic"] == mo and INTR[0] <= s["kc_magic"] < INTR[1]
    assert (s["mt_menu_j"], s["mt_vsmode"]) == (MENU_J, VSMODE), "teamvs fixed slots"
    vk = s["vs_kc"] - mo
    assert mb[vk:vk + 12] == bytes(12)
    mb[vk:vk + 12] = struct.pack("<3I", mo + len(mb), ka, len(kd) // 4)
    mb += kd
    c.update(cfg=cfg, exe=exe, ovl=(mo, bytes(mb)), kernel=[], kcram=[(ka, len(kd))],
             sizes=dict(exe=sum(len(d) for a, d in exe), module=len(mb) - len(kd), intr=len(kd)))
    return c


# The wins of the VERSUS select (sides at 0x800423a4 / 0x800423a6, up to 999) are counted by 0x8008367c, only when the
# loser's side is a human's: in TEAM VERSUS against the CPU they stayed 0 (GitHub #34).  The same function, in its own place:
# in TEAM VERSUS every match counts.
WINS_AT, WINS_SIZE, WINS_SHA1 = 0x8008367c, 0x80, "185d99d72292f1c6ec36cb9eb38894add25e79a9"


def wins_code():
    """a0 = the match structure (+5 the result: < 0 a draw, odd = the left side won)"""
    from mipsasm import Asm
    a = Asm(WINS_AT)
    a.lb("$v0", 5, "$a0")
    a.lui("$v1", VSMODE >> 16)
    a.bltz("$v0", "out")
    a.lbu("$v1", VSMODE & 0xffff, "$v1")
    a.lui("$at", 0x8004)
    a.andi("$v0", "$v0", 1)
    a.beq("$v0", "$zero", "right")
    a.addiu("$a0", "$a0", 0x5e)
    a.lb("$v0", 0x2d5b, "$at")                    # the right side is a human's
    a.b("both")
    a.addiu("$a0", "$a0", -2)
    a.label("right")
    a.lb("$v0", 0x2a13, "$at")                    # the left side is a human's
    a.nop()
    a.label("both")
    a.or_("$v0", "$v0", "$v1")
    a.beq("$v0", "$zero", "out")
    a.nop()
    a.lhu("$v0", 0, "$a0")
    a.nop()
    a.addiu("$v0", "$v0", 1)
    a.sltiu("$v1", "$v0", 1000)
    a.beq("$v1", "$zero", "out")
    a.nop()
    a.sh("$v0", 0, "$a0")
    a.label("out")
    a.jr("$ra")
    a.nop()
    d = a.assemble()
    assert len(d) <= WINS_SIZE
    return bytes(d) + bytes(WINS_SIZE - len(d))


def apply_t(exe_read, exe_write, ex_sym, flush):
    """--teamvs: EXE patches (string block, hooks, stubs, moved libcd table); the module goes into the SELECT.BIN copy
    (select_copy_m(sel, c) as --vsmenu: no per-frame hook in SELECT.BIN)"""
    c = code_t(ex_sym, flush); cfg = c["cfg"]
    for a, new, orig in c["hooks"]:
        assert exe_read(a, len(orig)) == orig, "teamvs: %08x not stock" % a
    for lo, hi in cfg["strings"]:
        d = bytearray(exe_read(lo, hi - lo))
        for old, new_, _, _ in cfg["tables"]:
            if lo <= old < hi: d[old - lo:old - lo + 20] = bytes(20)
        assert all(b == 0 or 0x09 <= b < 0x7f for b in d), "teamvs: %08x-%08x is not the stock string block" % (lo, hi)
    moved = [(new_, exe_read(old, 20)) for old, new_, _, _ in cfg["tables"]]
    for a, d in c["exe"]:
        for new_, t in moved:
            assert a + len(d) <= new_ or a >= new_ + 20, "teamvs: code over a moved table"
    assert exe_read(INTR[0], INTR[1] - INTR[0]) == bytes(INTR[1] - INTR[0]), "teamvs: interrupt stack bytes not zero in the EXE"
    assert hashlib.sha1(exe_read(WINS_AT, WINS_SIZE)).hexdigest() == WINS_SHA1, "teamvs: %08x not stock" % WINS_AT
    out = c["exe"] + moved + [(a, new) for a, new, _ in c["hooks"]] + [(WINS_AT, wins_code())]
    for a, d in out:
        exe_write(a, d)
    print("teamvs: EXE %d B %s, module %d B at %08x (+ copy source %d B), per-frame copy %s (interrupt stack bottom), mt_tick %08x, V %08x"
          % (c["sizes"]["exe"], [(hex(a), len(d)) for a, d in c["exe"]], c["sizes"]["module"], c["ovl"][0], c["sizes"]["intr"],
             [(hex(a), n) for a, n in c["kcram"]], c["sym"]["mt_tick"], c["sym"]["V"]))
    c["patches"] = out
    return c
