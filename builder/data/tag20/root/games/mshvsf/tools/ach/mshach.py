"""MSHvSF built-in achievements: build the blob and the patches (tools/ach runtime, port.c, set.py).

Used by tools/tagload/mktag.py --ach.  See docs/ACHIEVEMENTS.md.

    parts(read_exe, read_ovl)  -> dict(exe=[(addr, bytes)], ovl=[(addr, bytes)], pc0=new pc0 (or None),
                                       ram=[(addr, bytes)] (the two images + zeroed BSS, for savestate tests), info)
read_exe(addr, n) reads the EXE image as it is about to be written (after every other patch), read_hdr(off, n) its
header (pc0 at +0x10: the boot copy chains to it), stock_ovl(addr, n) the stock main-menu overlay (OPDEMO.BIN at
0x80094800), to check the words that are replaced.
"""
import hashlib, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path[:0] = [HERE, os.path.join(ROOT, "tools", "ach"), os.path.join(ROOT, "tools")]
import achbuild, region
import importlib.util
_spec = importlib.util.spec_from_file_location("msh_ach_set", os.path.join(HERE, "set.py"))
SET = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(SET)

HOOK_IDLE = (0x800208d4, "6d057716c0c25b4ec8c430a70f35c30ea74611fc")    # present: jal DrawSync (a0 = 0) -> jal ach_idle (A + 0x10); SHA-1 of the stock word
HOOK_FRAME = (0x80020c64, "f34c9c4c755480e1e5ad85c705a3d13b5f182592")   # main frame: jal frame begin (ClearOTag) -> jal ach_frame (A + 0x00)
MENU_SHA = "966a55e4ed80d50becd7933713b6acad960b29fe"                     # stock menu words at 0x8009942c, 0x80099434, 0x800994c0
COPY_AT, COPY_END = 0x80140000, 0x80150000 # zero in the stock EXE image, above the boot cards (0x80100000-0x80140000)
OVL = 0x80094800
# main menu (OPDEMO.BIN / OPE.ARC entry 0): text table, 7 entries drawn at stride 13 from our copy
MENU = ["BATTLE", "VERSUS", "TRAINING", "HERO BATTLE", "ACHIEVEMENTS", "OPTION", "GALLERY"]
STOCK_TAB = 0x800b5e3c
OPT_H = 0x80099e44; GAL_H = OPT_H + 0x4c          # (written as an offset: the game-data scan flags two adjacent literals equal to OPDEMO words)
jal = lambda t: struct.pack("<I", 0x0C000000 | (t >> 2 & 0x03FFFFFF))
w32 = lambda *v: struct.pack("<%dI" % len(v), *v)


OVL_AT = [0x8009942c, 0x80099434, 0x800994b8, 0x800994c0, 0x80099c8c, 0x80099c90, 0x800b6274, 0x800b6278, 0x800b627c]   # port.c ovl_at
# 1.1 options (games/mshvsf/tools/gameplay/exopt.py; mktag.py sets these): EXOPT = the EX OPTIONS state handler (8th
# menu item, state 8, port.c PORT_EXOPT), POPBYTE = the ACHIEVEMENT POPUP option byte (port.c PORT_POPBYTE)
# (INFBYTE: --infmeter's option byte, port.c PORT_INFBYTE)
EXOPT = POPBYTE = MENUTAB = VSMENU = INFBYTE = None          # (MENUTAB: the 8-line menu text table, exopt's, in the OPE.ARC slack)
# MSHvSF's START skip lives at 0x80007c00-0x80008000: our span below it may reach 0x80007c00
SPANS = [(a, 0x80007CC0 if b == 0x80007A00 else b) for a, b in achbuild.SPANS]      # (the START skip starts at 0x80007cc0)


# (1.2 --achhero) + the HERO BATTLE achievements (set.py HERO), appended after the 46: every existing achievement keeps
# its id and bit; the card block (tools/ach/ach.c ra_block: bits[16], room for 128) is unchanged, and ACH_GROW makes the
# runtime read a block of the 46-achievement builds (1.1, 1.2 betas) instead of rejecting it for its count.
# They do not fit the release runtime (spans full: 28 B free, the 7 need 656 B more; docs/ACHIEVEMENTS.md "HERO BATTLE").
# TESTROOM (--achroomtest, TEST images only): the ACHIEVEMENTS page is compiled out (ACH_GDIAG_NOPAGE) for the room.
HERO = TESTROOM = False

# (1.2 --achsplit) resident core + menu module.  The module rides after a copy of OPE.ARC (the menu archive the game loads
# whole, in sector units, to ARC_BASE): a disc item after every other one, the game's file table entry FTAB_OPE points at
# the copy with the size grown by MOD_SECTORS sectors, so the menu loads the module to MOD_AT with itself.
ARC, ARC_BASE, ARC_FILE_SIZE = "OPE.ARC", 0x800947cc, 0x15ca94
ARC_SECTORS = (ARC_FILE_SIZE + 2047) // 2048                     # 698 (the last one holds exopt's slack)
MOD_AT = ARC_BASE + ARC_SECTORS * 2048                            # 0x801f17cc
MOD_SECTORS = int(os.environ.get("ACH_MODSECT", "4"))             # 8 KB (module with the sync code: about 7 KB); ACH_MODSECT: RAM-watch test images
FTAB_OPE = 0x80024ecc                                             # file table entry of OPE.ARC (BCD MSF, size)
MODULE = None                                                     # the module's bytes (code() with SPLIT)
MOD_PATTERN = 0x5AC3A53C
TAIL = b""                                                        # more sectors that come in behind the module (tools/ap8/mkap8.py pre8.c)


def ope_size():
    return ARC_SECTORS * 2048 + MOD_SECTORS * 2048 + len(TAIL)


def module_fill():
    """RAM-watch test images: the module area filled with word = address ^ MOD_PATTERN"""
    return b"".join(struct.pack("<I", (MOD_AT + 4 * i) ^ MOD_PATTERN) for i in range(MOD_SECTORS * 512))


class _Set:                      # the set as built: SET's text settings, ACHS per the options above
    def __init__(self, achs, split=False):
        self.ACHS, self.TEXT = achs, dict(SET.TEXT, split=True) if split else SET.TEXT


def achs():
    """a region build: the addresses of the game's own bytes in the conditions are the other region's (ours, in kernel RAM, stay)"""
    a = list(SET.ACHS) + (SET.HERO if HERO else [])
    if not region.PORT: return a
    at = lambda m: m.group(1) + "%06x" % (region.at(0x80000000 | int(m.group(2), 16)) & 0xffffff) if int(m.group(2), 16) >= 0x10000 else m.group(0)
    return [dict(x, memaddr=re.sub(r"(0x.)([0-9a-f]{6})", at, x["memaddr"])) for x in a]


def build(defines=None):
    if HERO:
        defines = dict(defines or {}, ACH_GROW=1)
        if os.environ.get("ACH_NOGROW"): defines.pop("ACH_GROW")     # (test of the test: tests/mshachcard_scen.py must fail)
        if TESTROOM: defines["ACH_GDIAG_NOPAGE"] = 1
    if SPLIT:
        assert not TESTROOM, "--achroomtest: not with --achsplit"
        defines = dict(defines or {}, ACH_SPLIT=1, MOD_AT="0x%08xu" % MOD_AT, MOD_WORDS=MOD_SECTORS * 512)
        segs, info = achbuild.build_spans(HERE, _Set(achs(), split=True), SPANS, defines=defines)
        global MODULE
        MODULE, minfo = build_module(info["sym"], defines)
        info.update(module=minfo)
        return segs, info
    return achbuild.build_spans(HERE, _Set(achs()) if HERO else SET, SPANS, defines=defines)


# (1.2 --achsplit) the menu module: tools/ach/ach.c with ACH_SPLIT=2 (module.c), the descriptions (gen/set_desc.c) and the
# card icon, linked at MOD_AT; every symbol it takes from the core is defined from the core's link (--defsym)
SPLIT = False
MLD = """OUTPUT_ARCH(mips)
ENTRY(_mstart)
SECTIONS {
	.mod 0x%08x : { KEEP(*(.text.entry)) *(.text*) *(.rodata*) . = ALIGN(4); _mro_end = .;
		*(.data*) *(.sdata*) *(.sbss*) *(.bss*) *(COMMON) . = ALIGN(4); _mend = .; }
	/DISCARD/ : { *(.comment) *(.pdr) *(.reginfo) *(.MIPS.*) *(.gnu.*) *(.note*) }
}
"""


def build_module(csym, defines):
    """-> (the module's MOD_SECTORS * 2048 bytes, sealed: +4 words, +8 sum), info"""
    import subprocess
    GCC = achbuild.GCC
    out = os.path.join(HERE, "obj")
    gen = os.path.join(out, "gen")
    D = ["-D%s=%s" % (k, v) for k, v in dict(defines, ACH_SPLIT=2).items()] + ["-DACH_BASE=0x%08x" % achbuild.SPAN_BASE]
    inc = ["-I" + os.path.join(ROOT, "tools", "ach"), "-I" + HERE, "-include", os.path.join(HERE, "port.h")]
    objs = []
    for src, obj in ((os.path.join(HERE, "module.c"), "mod.o"), (os.path.join(gen, "set_desc.c"), "mdesc.o"),
                     (os.path.join(gen, "icon.c"), "micon.o")):
        achbuild.run([GCC + "gcc"] + achbuild.CF + ["-fdata-sections", "-fno-merge-constants"] + inc + D + ["-c", src, "-o", obj], out)
        objs.append(obj)
    und = set()
    for o in objs:
        for l in subprocess.check_output([GCC + "nm", "-u", o], cwd=out).decode().splitlines():
            und.add(l.split()[-1])
    defd = set()
    for o in objs:
        for l in subprocess.check_output([GCC + "nm", "--defined-only", o], cwd=out).decode().splitlines():
            defd.add(l.split()[-1])
    need = sorted(und - defd)
    miss = [n for n in need if n not in csym]
    assert not miss, "menu module: not in the core: %s" % miss
    open(os.path.join(out, "mod.ld"), "w").write(MLD % MOD_AT)
    achbuild.run([GCC + "ld", "--gc-sections", "-T", "mod.ld", "-o", "mod.elf"] + ["--defsym=%s=0x%08x" % (n, csym[n]) for n in need] + objs, out)
    achbuild.run([GCC + "objcopy", "-O", "binary", "-j", ".mod", "mod.elf", "mod.bin"], out)
    msym = {}
    for l in subprocess.check_output([GCC + "nm", "-n", "mod.elf"], cwd=out).decode().splitlines():
        p = l.split()
        if len(p) == 3: msym[p[2]] = int(p[0], 16) & 0xFFFFFFFF
    assert msym["_mstart"] == MOD_AT
    end, ro = msym["_mend"] - MOD_AT, msym["_mro_end"] - MOD_AT
    m = bytearray(open(os.path.join(out, "mod.bin"), "rb").read())
    m += bytes(end - len(m))
    room = MOD_SECTORS * 2048
    assert len(m) <= room, "menu module %d bytes, room %d (%d sectors)" % (len(m), room, MOD_SECTORS)
    w = struct.unpack("<%dI" % (ro // 4), bytes(m[:ro]))
    assert w[0] == 0x4d484341 and w[1] == w[2] == w[3] == 0
    struct.pack_into("<2I", m, 4, ro // 4, sum(w[4:]) & 0xffffffff)
    info = dict(at=hex(MOD_AT), size=len(m), ro=ro, room=room, free=room - len(m), core_syms=len(need),
                sym={k: v for k, v in msym.items() if k in ("sel", "top", "sync_on", "mod_page", "mod_idle", "_mro_end", "_mend")})
    return bytes(m) + bytes(room - len(m)), info


def code(prev_pc0, ovl_sum):
    """our code only (no word of the game): prev_pc0 = the EXE entry
    the copy stub chains to, ovl_sum = sum of the menu-overlay words (as the disc has them) the runtime patches in RAM.
    -> dict(exe=[(addr, bytes)] (the boot copy only), ovl=[] (nothing on the disc), pc0, ram, hooks, info)"""
    d = dict(PORT_OVL_SUM="0x%08xu" % ovl_sum, ACH_NOCOST=1, CARD_SIMPLE=1, ACH_NOWD=1)      # (room: no cost counters, one card message, no watchdog)
    if EXOPT: d.update(PORT_EXOPT="0x%08xu" % EXOPT, PORT_MENUTAB="0x%08xu" % MENUTAB)
    if VSMENU: d["PORT_VSMENU"] = "0x%08xu" % VSMENU     # --vsmenu: mt_vsmode (tools/mtap/mtap4.py VSMODE); 9 menu lines
    if POPBYTE: d["PORT_POPBYTE"] = "0x%08xu" % POPBYTE
    if INFBYTE: d["PORT_INFBYTE"] = "0x%08xu" % INFBYTE   # --infmeter: INFINITE SUPER METER ON = no human side
    segs, info = build(d)
    sym = info["sym"]
    A0 = achbuild.SPAN_BASE
    hooks = [(HOOK_IDLE[0], 0x0C000000 | ((A0 + 0x10) >> 2 & 0x03FFFFFF)), (HOOK_FRAME[0], 0x0C000000 | (A0 >> 2 & 0x03FFFFFF))]
    copy = achbuild.copy_stub_spans(COPY_AT, segs, hooks, prev_pc0, gd=sym.get("ach_gd"))      # (ACH_GDIAG builds only)
    assert COPY_AT + len(copy) <= COPY_END
    inf = {k: v for k, v in info.items() if k != "size"}
    return dict(exe=[(COPY_AT, copy)], ovl=[], pc0=COPY_AT, ram=segs, hooks=hooks, info=inf)


def parts(read_exe, read_hdr, stock_ovl=None, cur_ovl=None):
    """code() + the checks against the image being written (hook sites, zero copy area, stock menu words);
    cur_ovl(addr, n) reads the menu overlay as the disc will have it (other patches applied)"""
    for at, stock in (HOOK_IDLE, HOOK_FRAME):
        assert hashlib.sha1(read_exe(at, 4)).hexdigest() == stock, "hook site %08x not stock" % at
    if stock_ovl:      # the stock words we replace (menus.py may have changed some already)
        assert hashlib.sha1(stock_ovl(0x8009942c, 4) + stock_ovl(0x80099434, 4) + stock_ovl(0x800994c0, 4)).hexdigest() == MENU_SHA
        st = stock_ovl(STOCK_TAB, 84)
        names = [st[12 * i:12 * i + 12].split(bytes(1))[0].decode() for i in range(7)]
        assert names[:4] == MENU[:4] and names[5:] == ["OPTION", "GALLERY"], names
    rd = cur_ovl or stock_ovl
    places = OVL_AT + ([0x800b6280, 0x80099428] if EXOPT else [])
    if region.PORT: ovl_sum = sum(region.ovl_words_at("DAT/OPDEMO.BIN", rd(OVL, 149016), places)) & 0xffffffff
    else: ovl_sum = sum(struct.unpack("<I", rd(a, 4))[0] for a in places) & 0xffffffff
    c = code(struct.unpack("<I", read_hdr(0x10, 4))[0], ovl_sum)
    copy = c["exe"][0][1]
    assert read_exe(COPY_AT, len(copy)) == bytes(len(copy)), "copy area not zero in the EXE image"
    return c


if __name__ == "__main__":
    segs, info = build(dict(PORT_OVL_SUM="0u", ACH_NOCOST=1, CARD_SIMPLE=1, ACH_NOWD=1))
    print({k: (hex(v) if isinstance(v, int) and v > 0x80000000 else v) for k, v in info.items() if k not in ("sym", "size")})
