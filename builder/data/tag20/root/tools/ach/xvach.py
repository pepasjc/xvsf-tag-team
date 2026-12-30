"""XvSF built-in achievements: blob + patches (tools/ach runtime, tools/ach/xvsf/port.c + set.py).

    python tools/mktagdisc.py NAME --logo --title --ach        (mktagdisc calls apply() last; without --ach nothing changes)

See docs/ACHIEVEMENTS.md.  Hooks (each checked against the word it replaces):
    0x800285e0  jal 0x8002d1e8 (first call of the frame routine)  -> jal ach_frame  (popup, after the frame's lists are reset)
    present     jal DrawSync (the one in tools/speed/frame present.S)  -> jal ach_idle  (evaluation while the GPU draws)
    0x80028638 + OPDEMO 0x8009bf54  jal 0x800987c0 (main-menu routine) -> jal ach_menuin (ACHIEVEMENTS page, OPTION on cursor 5)
    P/P4/OPDEMO.BIN: main-menu text table -> ours (6 items), 6 lines drawn, cursor wraps in 0..5
    header pc0 -> the boot copy (0x800a0000, zero in the EXE image), which chains to the previous entry
"""
import hashlib, os, struct, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import achbuild
import importlib.util
GAMEDIR = os.path.join(HERE, "xvsf")
_spec = importlib.util.spec_from_file_location("xv_ach_set", os.path.join(GAMEDIR, "set.py"))
SET = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(SET)

EXE_BASE, EXE_HDR = 0x80010000, 0x800
COPY_AT, COPY_END = 0x800a0000, 0x800c0000      # zero in the EXE image, below the boot cards (0x800c0000-0x800f0000)
PRESENT = (0x80028b58, 0x80028d60)
DRAWSYNC = 0x80016454
OVL_FILE, OVL_BASE = "P/P4/OPDEMO.BIN", 0x80098000
jal = lambda t: 0x0C000000 | (t >> 2 & 0x03FFFFFF)
# words replaced (SHA-1 of the stock words: the sources carry no game code)
OVL_SITES = [(0x80098748, 2), (0x80098770, 1), (0x80098794, 1), (0x80098948, 2)]
OVL_SHA = "ce0919101830bf545007cc8558d7d0b3af41e1f3"     # SHA-1 of the stock words at OVL_SITES (the sources carry no game code)


OVL_AT = [0x80098748, 0x8009874c, 0x80098770, 0x80098794, 0x80098948, 0x8009894c, 0x8009bf54]   # port.c ovl_at


# XvSF: the shared span 0x80007600-0x80007a00 ends at 0x80007880: the START skip module with the ARCADE BALANCE option
# starts there (tools/skippatch.py BASE_BAL, docs/BALANCE.md)
SPANS = [(a, 0x80007880) if (a, b) == (0x80007600, 0x80007A00) else (a, b) for a, b in achbuild.SPANS]
assert SPANS != achbuild.SPANS


VSMENU = False  # --vsmenu (mktagdisc): VERSUS CPU main-menu row
VSMODE_AT = 0x80010008   # = tools/mtap/xvmtap.VSMODE (mt_vsmode)
EX = None       # 1.4: tools/expatch.py symbols (mktagdisc --ex sets it): the EX module owns the menu overlay patch
SYNC_LEN = 0x1000               # the sync module (xvsf/sync.c): 2 sectors behind OPDEMO.BIN, loaded with it
SYNC_MAGIC = 0x434e5953
SYNC_AT = None                  # where that is in RAM (apply(): the end of the file's last sector, 0x800cc000 with the US file)
FTAB_OVL = 0x8003d92c           # file table entry 2, OPDEMO.BIN (BCD MSF, size); entry 1 = SELECT.BIN
INFMETER = False  # --infmeter (mktagdisc, needs EX): INFINITE SUPER METER row = the EX module's extra-row hook ex_xrow


def build(defines=None):
    spans = SPANS
    defines = dict(defines or {})
    defines["POP_W"] = 366              # 368-dot mode over a 384-dot buffer: this much is on the screen
    if not os.environ.get("ACH_COST"): defines["ACH_NOCOST"] = 1      # (room; ACH_COST=1: test builds with the cost counters)
    if EX:
        defines = dict(defines, EX_MENUIN="0x%08xu" % EX["ex_menuin"], EX_POP="0x%08xu" % (EX["ex_opt"] + 3))
        if VSMENU: defines.update(ACH_VSMENU="1", ACH_VSMODE="0x%08xu" % VSMODE_AT)     # --vsmenu: ACHIEVEMENTS on cursor 5 (tools/mtap/mtmenu.h)
        if INFMETER:                # row drawn by our ach_imrow at the EX page's layout (tools/expatch.py LAYOUT)
            import expatch
            defines.update(ACH_INFMETER="1", IM_LX="%d" % expatch.LAYOUT["EX_LX"], IM_VX="%d" % expatch.LAYOUT["EX_VX0"])   # 2026-11-25: shared value columns
    if SYNC_AT: defines = dict(defines or {}, SYNC_ENTRY="%d" % (SYNC_AT + 8))      # (decimal: tools/regioncc.py maps hex literals
    if "--meter" in sys.argv:       # TEST builds with the speed meter (tools/meterpatch.py): keep its kernel ranges free
        base = SPANS if "--arcbal" in sys.argv else achbuild.SPANS          # (no ARCADE BALANCE module: whole 7600 span)
        spans = [(a, min(b, 0x80009A90) if a == 0x80009A10 else b) for a, b in base if a != 0x80009410]
    small = ["-fno-shrink-wrap", "-fno-tree-sink", "-fno-tree-fre"]                      # (120 bytes: the spans are full)
    if os.environ.get("XV_PORT") == "jp":       # (the other disc's addresses take 180 bytes more)
        small += ["-fno-tree-loop-im", "-fno-move-loop-invariants"]
    return achbuild.build_spans(GAMEDIR, SET, spans, defines=defines, cflags={"ach.o": small})


def build_sync(csym):
    """the sync module, linked at SYNC_AT against the runtime's symbols -> SYNC_LEN bytes, its symbols"""
    out = os.path.join(GAMEDIR, "obj"); G = achbuild.GCC
    achbuild.run([G + "gcc"] + achbuild.CF + ["-I" + HERE, "-I" + GAMEDIR, "-DSYNC_MODULE=1", "-include", os.path.join(GAMEDIR, "port.h"),
                  "-c", os.path.join(GAMEDIR, "sync.c"), "-o", "sync.o"], out)
    need = [l.split()[-1] for l in subprocess.check_output([G + "nm", "-u", "sync.o"], cwd=out, text=True).splitlines() if l.strip()]
    miss = [n for n in need if n not in csym]
    assert not miss, "sync module: not in the runtime: %s" % miss
    open(os.path.join(out, "sync.ld"), "w").write("OUTPUT_ARCH(mips) ENTRY(_mstart) SECTIONS { . = %d; .m : { KEEP(*(.text.entry)) *(.text*) *(.rodata*) "
        "*(.data*) *(.sdata*) *(.sbss*) *(.bss*) *(COMMON) . = ALIGN(4); _mend = .; } /DISCARD/ : { *(.comment) *(.pdr) *(.reginfo) *(.MIPS.*) "
        "*(.gnu.*) *(.note*) } }" % SYNC_AT)
    achbuild.run([G + "ld", "--gc-sections", "-T", "sync.ld", "-o", "sync.elf"] + ["--defsym=%s=0x%08x" % (n, csym[n]) for n in need] + ["sync.o"], out)
    achbuild.run([G + "objcopy", "-O", "binary", "-j", ".m", "sync.elf", "sync.bin"], out)
    sym = {p[2]: int(p[0], 16) & 0xffffffff for p in (l.split() for l in subprocess.check_output([G + "nm", "sync.elf"], cwd=out, text=True).splitlines()) if len(p) == 3}
    m = open(os.path.join(out, "sync.bin"), "rb").read(); n = sym["_mend"] - SYNC_AT
    assert n <= SYNC_LEN - 4, "sync module %d bytes, room %d" % (n, SYNC_LEN - 4)
    assert struct.unpack_from("<I", m)[0] == SYNC_MAGIC
    return m.ljust(SYNC_LEN - 4, b"\0") + struct.pack("<I", SYNC_MAGIC), dict(sym, size=n)


def code(prev_pc0, ds, ovl_sum):
    """our code only (the release builder prebakes this: builder/xvb/pipeline.py PREBAKED): prev_pc0 = the EXE entry
    the copy stub chains to, ds = the present routine's DrawSync call site, ovl_sum = sum of the stock menu-overlay
    words the runtime patches in RAM.  -> dict(copy, hooks, segs, info)"""
    segs, info = build(dict(PORT_OVL_SUM="0x%08xu" % ovl_sum))
    sym = info["sym"]
    A0 = achbuild.SPAN_BASE
    hooks = [(0x800285e0, jal(A0)), (ds, jal(A0 + 0x10))]
    hooks.append((EX["ex_achmenu"], sym["ach_menuin"]) if EX else (0x80028638, jal(sym["ach_menuin"])))   # EX: its menu wrapper calls ours
    if INFMETER:                    # the EX module's extra row (+ --excard's meter byte pointer) -> ours, written by the stub
        hooks.append((EX["ex_xrow"], sym["ach_imrow"]))     # like the other hooks: only when the runtime is installed (2026-12-01;
        if "ex_imptr" in EX:        # in the image they pointed into the empty spans on PS2 / PS3 / PS2 POPS: EX OPTIONS page broken)
            hooks.append((EX["ex_imptr"], sym["ach_im"]))
    if SYNC_AT: info["sync"], info["syncsym"] = build_sync(sym)
    copy = achbuild.copy_stub_spans(COPY_AT, segs, hooks, prev_pc0, gd=sym.get("ach_gd"))      # (ACH_GDIAG builds only)
    inf = {k: v for k, v in info.items() if k not in ("sym", "size", "sync", "syncsym")}
    if SYNC_AT: inf["sync_bytes"] = info["syncsym"]["size"]
    if INFMETER: return dict(copy=copy, hooks=hooks, segs=segs, info=inf, sym=sym, sync=info.get("sync"), syncsym=info.get("syncsym"), imrow=sym["ach_imrow"], im=sym["ach_im"])
    return dict(copy=copy, hooks=hooks, segs=segs, info=inf, sym=sym, sync=info.get("sync"), syncsym=info.get("syncsym"))


def apply(f, lmap, exe_read, exe_write, orig, touched):
    """the boot copy only: it checks that every target span is zero, copies the runtime, writes the hooks into the
    loaded EXE and flushes; the menu overlay is patched in RAM by the runtime (port.c port_ovl).  The disc's EXE code
    and overlay files stay stock."""
    u32 = lambda a: struct.unpack("<I", exe_read(a, 4))[0]
    assert u32(0x800285e0) == jal(0x8002d1e8) and u32(0x80028638) == jal(EX["ex_menuin"] if EX else 0x800987c0), "frame / menu hook site not stock"
    if EX: assert u32(EX["ex_achmenu"]) == 0, "EX ex_achmenu not zero"
    ds = [a for a in range(PRESENT[0], PRESENT[1], 4) if u32(a) == jal(DRAWSYNC)]
    assert len(ds) == 1, "present: DrawSync call not found once: %s" % ds
    prev_pc0 = struct.unpack("<I", exe_read(EXE_BASE - EXE_HDR + 0x10, 4))[0]
    l0 = lmap[OVL_FILE][0]
    def ovl_rd(a, n):
        o = a - OVL_BASE; out = bytearray()
        for i in range(n):
            f.seek((l0 + (o + i) // 2048) * 2352 + 24 + (o + i) % 2048); out += f.read(1)
        return bytes(out)
    stock = b"".join(ovl_rd(a, 4 * n) for a, n in OVL_SITES)
    assert hashlib.sha1(stock).hexdigest() == OVL_SHA, "menu overlay not stock"
    assert struct.unpack("<I", ovl_rd(0x8009bf54, 4))[0] == jal(0x800987c0), "OPDEMO: menu call not stock"
    ovl_sum = sum(struct.unpack("<I", ovl_rd(a, 4))[0] for a in OVL_AT) & 0xffffffff
    global SYNC_AT
    SYNC_AT = OVL_BASE + (lmap[OVL_FILE][1] + 2047 & ~2047) if VSMENU else None      # (sync_module() needs the SELECT.BIN copy)
    c = code(prev_pc0, ds[0], ovl_sum)
    copy, info = c["copy"], c["info"]
    assert COPY_AT + len(copy) <= COPY_END and exe_read(COPY_AT, len(copy)) == bytes(len(copy)), "copy area not zero"
    exe_write(COPY_AT, copy)
    exe_write(EXE_BASE - EXE_HDR + 0x10, struct.pack("<I", COPY_AT))
    if INFMETER:                    # the EX module's extra row (BSS, zero in the image; the 8 MB module would own it) -> ours
        assert u32(EX["ex_xrow"]) == 0, "EX ex_xrow not zero"     # (the boot copy writes it: hooks)
        if "ex_imptr" in EX:        # --excard: the EX module saves / loads INFINITE SUPER METER through this pointer
            assert u32(EX["ex_imptr"]) == 0, "EX ex_imptr not zero"
        print("infinite meter: row %08x, byte %08x (ex_xrow %08x)" % (c["imrow"], c["im"], EX["ex_xrow"]))
    print("achievements: %d (%d pts), runtime %d bytes in %d spans %s (free %d), copy %08x (%d bytes), idle hook %08x" % (
        info["achievements"], info["points"], info["image"], len(c["segs"]), info["segments"], info["free"], COPY_AT, len(copy), ds[0]))
    print("achievements sym: ach_bits %08x ach_dbg %08x ach_v %08x" % (c["sym"]["ach_bits"], c["sym"]["ach_dbg"], c["sym"]["ach_v"]))
    if SYNC_AT: print("achievements sync: module %d of %d B at %08x, sync_on %08x" % (c["syncsym"]["size"], SYNC_LEN, SYNC_AT, c["syncsym"]["sync_on"]))
    return c


def sync_module(f, lmap, exe_read, exe_write, touched, c, name):
    """the module's sectors: OPDEMO.BIN grows over the first ones of SELECT.BIN, its neighbour on the disc, which nothing
    reads any more (file table entry 1 points at the longer copy in DMY.DAT: call this after that is written)"""
    import json
    lba, size = lmap[OVL_FILE]; n = (size + 2047) // 2048; sel, ssize = lmap["P/P4/SELECT.BIN"]
    bcd = lambda b: (b >> 4) * 10 + (b & 15)
    def entry(a):
        e = exe_read(a, 8); return (bcd(e[0]) * 60 + bcd(e[1])) * 75 + bcd(e[2]) - 150, struct.unpack_from("<I", e, 4)[0]
    assert entry(FTAB_OVL) == (lba, size), "file table entry 2 is not OPDEMO.BIN"
    assert entry(FTAB_OVL - 8)[0] != sel, "SELECT.BIN is still read from its own place"
    assert sel == lba + n and SYNC_AT == OVL_BASE + n * 2048 and SYNC_LEN <= ssize, "SELECT.BIN does not follow OPDEMO.BIN"
    for i in range(SYNC_LEN // 2048):
        f.seek((lba + n + i) * 2352); raw = f.read(24)
        assert raw[15] == 2 and not raw[18] & 0x20, "not a mode 2 form 1 sector"
        f.seek((lba + n + i) * 2352 + 24); f.write(c["sync"][2048 * i:2048 * i + 2048]); touched.add(lba + n + i)
    exe_write(FTAB_OVL + 4, struct.pack("<I", n * 2048 + SYNC_LEN))
    json.dump(dict(at=SYNC_AT, lba=lba + n, ach_sym={k: v for k, v in c["sym"].items() if k.startswith(("ach_", "port_", "page_")) or k == "sel"},
                   sync_sym=c["syncsym"]), open(name + ".sync.json", "w"), indent=1)
    print("achievements sync: OPDEMO.BIN %d -> %d bytes, sectors %d-%d" % (size, n * 2048 + SYNC_LEN, lba + n, lba + n + SYNC_LEN // 2048 - 1))


if __name__ == "__main__":
    segs, info = build(dict(PORT_OVL_SUM="0u"))
    print({k: (hex(v) if isinstance(v, int) and v > 0x80000000 else v) for k, v in info.items() if k not in ("sym", "size")})
