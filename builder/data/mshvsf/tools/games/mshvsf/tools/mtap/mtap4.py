"""Multitap 2-4 players, mtap04 (mktag.py --mtap): common/mtap/mtcore.c built for MSHvSF (SLUS-00793).
Notes: games/mshvsf/docs/MULTITAP.md "mtap04".  Coexists with --ach / --exopt / --l2g: no kernel RAM, no boot stub.

Home: the Psy-Q library debug-message strings (rodata 0x80010000-0x80010620, used only as printf / puts arguments);
printf (A0 0x3f stub 0x800144b8) and puts (B0 0x3f stub 0x80014460) return at once, so nothing reads them.  The two
libcd jump tables in the block move to its end (lw offsets re-pointed).  Spare: SDK copyright string 0x8001d244.
The disconnected-pad mask 0x80023b54 jumps to mt_mask, which replays its two first words.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "common", "mtap")))
import mtpatch

_ob = lambda h: bytes(b ^ 0x5a for b in bytes.fromhex(h))   # stock words, stored masked (no game words in the sources)
CFG = dict(
    dir=HERE,
    spans=[(0x80010000, 0x800105f8), (0x8001d244, 0x8001d298)],
    strings=[(0x80010000, 0x80010620)],
    tables=[(0x800104b0, 0x800105f8, 0x80015364, 0x8c2204b0), (0x800105b0, 0x8001060c, 0x80017728, 0x8c2205b0)],
    hook=(0x80020c8c, 0x0C008EE2),                                  # jal 0x80023b88 (per-frame pad-word update)
    mask=(0x80023b54, _ob("b2a5e77d4e5ae5f5")),           # addiu sp,sp,-0x18; sw ra,0x14(sp)
    stubs=[(0x800144b8, _ob("fa5a507e525a1a5b")),         # printf (A0 0x3f)
           (0x80014460, _ob("ea5a507e525a1a5b"))],        # puts (B0 0x3f)
    spare=[(0x8001d244, 0x8001d298, b"Library Programs")],
)


def code(defines=None): return mtpatch.code(CFG, defines)
def patches(read, defines=None): return mtpatch.patches(CFG, read, defines)


if __name__ == "__main__":
    c = code()
    print("mtap04: %d bytes used, %d free; segs %s" % (c["used"], c["free"], [(hex(a), len(d)) for a, d in c["segs"]]))
    print({k: hex(v) for k, v in c["sym"].items() if k in ("mt_tick", "mt_mask", "V")})


# ---- vs CPU (mktag --vscpu, needs --mtap): common/mtap/mtcore.c + mtvsui.c with MT_VSCPU (research work/vscpu_xvmsh.md).
# Resident: the same EXE block; vars (.kz) in the SDK copyright span (EXE, zeros written) + kernel 0x8000F010-F040 (left
# unused by m11_c4's achievements); select module 8 B after SEL.ARC's end inside a longer SEL.ARC copy (file table entry
# 0x80024ed4 repointed; the select init reads its next file after the copy's end); fight code (.kc, 236 B) copied by the
# module on every select frame to 0x801fea00 (RAM no load writes between a select and the next one: vscpu kcwatch test).
SEL_BASE, SEL_SIZE = 0x800947d4, 1145528
SEL_END = SEL_BASE + SEL_SIZE + 8                             # 0x801ac294
SEL_JAL, SEL_JAL_ORIG = 0x80095168, 0x0C000000 | (0x800a3050 >> 2 & 0x03FFFFFF)    # jal 0x800a3050 (per select frame)
FTAB_SEL = 0x80024ed4
KC_AT, KC_END = 0x801fea00, 0x801ff000
# The module lives INSIDE SEL.ARC (in place, same size / table entry): the select init reads its next file to the fixed
# 0x801ac294, so nothing after the file survives; 0x800bf200-0x800df200 is never read in the VERSUS select (poison test,
# work/vscpu_xvmsh.md) -> the module at its end.
MOD_AT, MOD_END = 0x800de600, 0x800df200
CFG_V = dict(CFG, spans=[CFG["spans"][0], (MOD_AT, MOD_END, "vsui"), (KC_AT, KC_END, ".kc"),
                         (0x8001d244, 0x8001d298, ".kz"), (0x8000F010, 0x8000F040, ".kz"), (0x800094D0, 0x800094F0, ".kz")])
DEF_V = dict(MT_VSCPU=1)


def code_v(): return mtpatch.code(CFG_V, DEF_V)
def patches_v(read): return mtpatch.patches(CFG_V, read, DEF_V)


def _unused_vsel_len():
    c = code_v()
    sp = lambda a: next(s for s in CFG_V["spans"] if s[0] <= a < s[1])
    return SEL_END - SEL_BASE + sum(len(d) for a, d in c["segs"] if len(sp(a)) > 2 and sp(a)[2] in ("vsui", ".kc"))


def sel_patches(c):
    """[(SEL.ARC file offset, bytes)] in place: the module (+ the fight-code copy source) and the per-frame jal"""
    import struct
    oa, od = c["ovl"]
    assert oa == MOD_AT and oa + len(od) <= MOD_END
    return [(oa - SEL_BASE, od), (SEL_JAL - SEL_BASE, struct.pack("<I", 0x0C000000 | (c["sym"]["vs_selmain"] >> 2 & 0x03FFFFFF)))]


def _unused_sel_copy(sel, c):
    import struct
    assert len(sel) == SEL_SIZE
    b = bytearray(sel + bytes(SEL_END - SEL_BASE - len(sel)))
    o = SEL_JAL - SEL_BASE
    assert struct.unpack_from("<I", b, o)[0] == SEL_JAL_ORIG, "SEL.ARC per-frame jal not stock"
    struct.pack_into("<I", b, o, 0x0C000000 | (c["sym"]["vs_selmain"] >> 2 & 0x03FFFFFF))
    assert c["ovl"][0] == SEL_END
    return bytes(b) + c["ovl"][1]


# ---- VERSUS CPU main-menu row (mktag --vsmenu, 2026-11-23: replaces --mtap / --vscpu; no multitap, no SIO, no seat panel):
# the vs CPU core with MT_VSMENU.  Fixed EXE-block slots first (named by the menu overlay patches and the achievements
# runtime before this links: tools/mtap/mtmenu.h), then the rest of the block for the resident code (+ the fight code:
# no RAM copy now), vars in the .kz spans as --vscpu, the select module in SEL.ARC in place (no per-frame jal: no panel).
VT9, VT8, SELJ, VSMODE = 0x80010000, 0x80010078, 0x800100e0, 0x800100f0
CFG_M = dict(CFG, spans=[(VT9, VT8, "vmtab9"), (VT8, SELJ, "vmtab8"), (SELJ, VSMODE, "mt_sel_j"), (VSMODE, VSMODE + 4, "vsmbyte"),
                         (VSMODE + 4, CFG["spans"][0][1]), (MOD_AT, MOD_END, "vsui"),
                         (0x8001d244, 0x8001d298, ".kz"), (0x8000F010, 0x8000F040, ".kz"), (0x800094D0, 0x800094F0, ".kz")],
             keep=("mt_tick", "mt_mask_v", "mt_sel_j", ".rodata.vmtab9", ".rodata.vmtab8"))
DEF_M = dict(MT_VSCPU=1, MT_VSMENU=1)


def patches_m(read):
    p, c = mtpatch.patches(CFG_M, read, DEF_M)
    s = c["sym"]
    assert (s["vm_tab9"], s["vm_tab8"], s["mt_sel_j"], s["mt_vsmode"]) == (VT9, VT8, SELJ, VSMODE), "vsmenu fixed slots"
    assert "vs_selmain" not in s and not c.get("kcram")
    return p, c


def sel_patches_m(c):
    """[(SEL.ARC file offset, bytes)] in place: the module only"""
    oa, od = c["ovl"]
    assert oa == MOD_AT and oa + len(od) <= MOD_END
    return [(oa - SEL_BASE, od)]


# ---- (MSHvSF 1.2) TEAM VERSUS (mktag --teamvs, replaces --vsmenu's core; games/mshvsf/docs/TEAM_VERSUS.md): common/mtap/mtteam.c
# with mtgame.h + mtteam.h (+ mtmenu.h: the same fixed slots, row 3 = TEAM VERSUS).  mt_draw runs at the end of mt_tick (after the
# frame begin): no draw hook.  Two places (mtteam.h MT_TIERS):
#   EXE: the block after the fixed slots + the SDK copyright string (resident: mt_tick, mt_gate, mt_mask_v, mt_read, vars)
#   module: the select-only code + data, in SEL.ARC in place below MOD_T_END (RAM never read by the VERSUS select, as --vsmenu's),
#        + the source of the copy:
#   INTR (.kc): the select + fight per-frame code, copied by mt_gate on every select frame into the unused bottom of libetc's
#        4 KB interrupt-callback stack 0x8001d2d4-0x8001e2b4 (HookEntryInt jmp_buf at 0x8001d2d4, SP 0x8001e2b4; zeroed once at
#        boot, deepest use seen 0x8001e164: work/teamvs intrw*.py, wwatch)
MOD_T_END = 0x800df200                              # the module ends where --vsmenu's did (its claim 0x800de600-0x800df200)
INTR = (0x8001d304, 0x8001de00)                     # 2,812 B (after the HookEntryInt jmp_buf); 1,204 B left above it for the
                                                    # callbacks (3.5x the deepest use seen)
# second link of the per-frame code at KC2_AT (m12_a4's PS2 POPS home; same span size so the packing is the same).  Since
# m12_a6 nothing copies it; the module kept its source (EXE / SEL.ARC bytes = m12_a4d2's, PS2-proven) until the watch mode
# (2026-12-05) needed the room: still linked (the PS1 / POPS byte-equality assert), no longer carried
KC2_AT = (0x801fd700, 0x801fd700 + INTR[1] - INTR[0])
SELDATA = ("tvlabs", "tvhelp", "tvtpl", "tvprim", "tvpfr", "tvdg")   # mtteam.c's select-only data -> module
DEF_T = dict(MT_TIERS=1)


def def_t():
    """DEF_T + POPS_FORCE=1 from the environment (as the loader's): TEST builds whose gate acts as on PS2 POPS"""
    d = dict(DEF_T)
    if os.environ.get("POPS_FORCE"): d["MT_POPS_FORCE"] = 1
    return d


def _cfg(sizes=None):
    """spans: fixed slots, module ("vsui" + one span per SELDATA section, back to back; sizes from a first pass), EXE"""
    sz = sizes or {}
    if sizes:
        n = sz["vsui"] + sum((sz.get(t, 0) + 3) & ~3 for t in SELDATA) + ((sz[".kc"] + 3) & ~3)   # (+ the copy source)
        mo = (MOD_T_END - n) & ~0xff
    else:
        mo = 0x80300000                                  # (first pass: roomy dummy module, sizes only)
    m = [(mo, mo + (sz["vsui"] if sizes else 0x8000), "vsui")]
    a = m[0][1]
    for t in SELDATA:
        n = (sz.get(t, 0x80) + 3) & ~3
        m.append((a, a + n, t)); a += n
    return dict(CFG, spans=[(VT9, VT8, "vmtab9"), (VT8, SELJ, "vmtab8"), (SELJ, VSMODE, "mt_sel_j"), (VSMODE, VSMODE + 4, "vsmbyte")]
                + m + [(INTR[0], INTR[1], ".kc")]
                + sorted([(VSMODE + 4, CFG["spans"][0][1]), (0x8001d244, 0x8001d298)], key=lambda sp: sp[1] - sp[0]),
                keep=("mt_tick", "mt_mask_v", "mt_sel_j", ".rodata.vmtab9", ".rodata.vmtab8", ".text.kc.hdr", ".rodata.vsui.kc"), src="mtteam.c", obj="objtv", tries=3000)


CFG_T = _cfg()


def code_t():
    """two passes (the module packed back to back below MOD_T_END), then the same link with the copy at KC2_AT;
    c["exe"] [(addr, bytes)], c["ovl"] (module address, bytes: module, PS1 copy source, POPS copy source)"""
    D = def_t()
    c = mtpatch.code(CFG_T, D)
    sp = lambda cfg, a: next(x for x in cfg["spans"] if x[0] <= a < x[1])
    sizes = {sp(CFG_T, a)[2]: len(d) for a, d in c["segs"] if len(sp(CFG_T, a)) > 2}
    cfg = _cfg(sizes); cfg["obj"] = CFG_T["obj"]
    c = mtpatch.code(cfg, D)
    cfp = dict(cfg, obj="objtvp", spans=[(KC2_AT[0], KC2_AT[1], ".kc") if len(x) > 2 and x[2] == ".kc" else x for x in cfg["spans"]])
    cp = mtpatch.code(cfp, D)
    s = c["sym"]
    mo = cfg["spans"][4][0]
    import struct
    kc = [(a, d) for a, d in c["segs"] if INTR[0] <= a < INTR[1]]
    kcp = [(a, d) for a, d in cp["segs"] if KC2_AT[0] <= a < KC2_AT[1]]
    assert [x for x in c["segs"] if x not in kc] == [x for x in cp["segs"] if x not in kcp],         "teamvs: EXE / module bytes differ between the PS1 and the POPS link (a reference into the copy)"
    exe = [(a, d) for a, d in c["segs"] if 0x80010000 <= a < 0x80094000 and not INTR[0] <= a < INTR[1]]
    mod = [(a, d) for a, d in c["segs"] if mo <= a < MOD_T_END]
    assert len(exe) + len(mod) + len(kc) == len(c["segs"]) and len(kc) == 1 and len(kcp) == 1, "teamvs: a segment outside its place"
    mb = bytearray(max(a + len(d) for a, d in mod) - mo)
    for a, d in mod: mb[a - mo:a - mo + len(d)] = d
    mb += bytes(-len(mb) % 4)
    ka, kd = kc[0]; kd = kd + bytes(-len(kd) % 4)
    kpa, kpd = kcp[0]; kpd = kpd + bytes(-len(kpd) % 4)
    ho, hp = s["kc_hdr"] - ka, cp["sym"]["kc_hdr"] - kpa
    assert ka == INTR[0] and kpa == KC2_AT[0] and s["vs_magic"] == mo and 0 <= ho < len(kd) and ho == hp and len(kd) == len(kpd)
    assert struct.unpack_from("<I", kd, ho)[0] == struct.unpack_from("<I", kpd, hp)[0] == 0x4b435356
    vk = s["vs_kc"] - mo
    assert mb[vk:vk + 32] == bytes(32)
    # (watch mode, 2026-12-05: the module outgrew its room with the unused POPS-home source; mt_gate reads only the first
    #  entry, so the second is zero and its source is no longer carried)
    mb[vk:vk + 32] = struct.pack("<8I", mo + len(mb), ka, len(kd) // 4, ho, 0, 0, 0, 0)
    mb += kd
    assert mo + len(mb) <= MOD_T_END, "teamvs: module + copies %d B" % len(mb)
    c.update(cfg=cfg, exe=exe, ovl=(mo, bytes(mb)), kernel=[], kcram=[(ka, len(kd))], kcpops=[(kpa, len(kpd))],
             sizes=dict(exe=sum(len(d) for a, d in exe), module=len(mb) - len(kd), intr=len(kd)))
    return c


_CT = []


def code_t_once():
    if not _CT: _CT.append(code_t())
    return _CT[0]


def patches_t(read):
    """-> (EXE patches, code dict); the module goes into SEL.ARC (sel_patches_t)"""
    c = code_t_once(); cfg = c["cfg"]; s = c["sym"]
    assert (s["vm_tab9"], s["vm_tab8"], s["mt_sel_j"], s["mt_vsmode"]) == (VT9, VT8, SELJ, VSMODE), "teamvs fixed slots"
    for a, new, orig in c["hooks"]:
        assert read(a, len(orig)) == orig, "teamvs: %08x not stock" % a
    for lo, hi in cfg["strings"]:
        d = bytearray(read(lo, hi - lo))
        for old, new_, _, _ in cfg["tables"]:
            if lo <= old < hi: d[old - lo:old - lo + 20] = bytes(20)
        assert all(b == 0 or 0x09 <= b < 0x7f for b in d), "teamvs: %08x-%08x is not the stock string block" % (lo, hi)
    for lo, hi, prefix in cfg.get("spare", ()):
        assert read(lo, len(prefix)) == prefix, "teamvs: spare span %08x" % lo
    moved = [(new_, read(old, 20)) for old, new_, _, _ in cfg["tables"]]
    for a, d in c["exe"]:
        for new_, t in moved:
            assert a + len(d) <= new_ or a >= new_ + 20, "teamvs: code over a moved table"
    return c["exe"] + moved + [(a, new) for a, new, _ in c["hooks"]], c


def sel_patches_t(c, stock_sel=None):
    """[(SEL.ARC file offset, bytes)] in place: the module"""
    oa, od = c["ovl"]
    assert MOD_AT - 0x2000 <= oa and oa + len(od) <= MOD_T_END
    return [(oa - SEL_BASE, od)]


def _stock_exe(a, n):
    E = open(os.path.join(HERE, "..", "..", "disc", "SLUS_007.93"), "rb").read()
    return E[0x800 + a - 0x80010000:0x800 + a - 0x80010000 + n]
