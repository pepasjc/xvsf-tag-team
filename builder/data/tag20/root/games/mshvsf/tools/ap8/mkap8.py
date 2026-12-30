"""Build the MSHvSF tag-hack disc with the optional 8 MB loader ("ap8").

    python tools/ap8/mkap8.py NAME [--chd] [--content DIR | --arcade SET.zip [PARENT.zip]] [mktag.py options]
                                                                                    (NAME = mshvsf_ap8*)

Same disc as tools/tagload/mktag.py (it does the whole build), with these differences:
  * the loader blob read into the sprite decode arena each battle is linked with tools/ap8/ap8.c and its entry is
    ap8_main instead of tl_main.  Without 8 MB, ap8_main calls tl_main at once: the 2 MB loader, unchanged, same
    data.  The resident glue and every EXE patch are those of the 2 MB build (checked).
  * --content DIR (tools/ap/build8.py output, from the user's own arcade ROMs): the restored sprite files and
    animation patches are appended after the end of the image, the 8 MB loader uses them (tl8_dir in the blob).
    Never ship such a disc: it contains arcade-derived graphics.

Build products go to tools/ap8/obj/ (nothing is written into tools/tagload/).  mktag.py itself still builds the
decoder patches (common/dsp), so the run holds the shared lock games/mshvsf/work/mktag.lock.
"""
import os, sys, struct, subprocess, time, contextlib, json, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
TL = os.path.join(GAME, "tools", "tagload")
OBJ = os.path.join(HERE, "obj")
LOCK = os.path.join(GAME, "work", "mktag.lock")
sys.path.insert(0, TL)

# upper RAM layout of ap8.c (keep in sync)
LATE8MAX = 200                                    # a partner's sprite file: at most so many sectors are read in the fight intro
UP = 0x80200000
WA = 0x1c000
CODE8, CODE8MAX, CODE8N = UP + 0x1000 + 4 * WA, 0x3000, 0x3000      # ap8.c itself (up8.S)
CACHE = CODE8 + (CODE8MAX if "--l2g" in sys.argv else 0)
C_A0CAP = 0x32000
HLPCAP = 0x6000
NCSMAX = 16
S8_CODE, S8_CODEMAX = 0x807f0000, 0x4000         # s8/s8.h: engine code, state above it (to 0x80800000)
CUTN = 0x17 * 72                                  # ap8.c struct cut8 (TAG OFF: the partners' own files), at the engine file's end (s8.h S8_CUT)
S8_FAR, S8_FARMAX = 0x807f5800, 0xa000           # s8/s8.h: COMMON.SN8 far part (1.2; a 2 KB margin below 0x80800000)
FAR = b""                                         # its bytes (main: sn8build.far_split)
# 1.1 8 MB (--exopt): ARCADE FRAMES ON / OFF is the last EX OPTIONS row (--afrow, exopt.py: option byte OPTB + 9 =
# AFOPT, 0 = ON; shown only on an 8 MB console).  (Before 2026-11-24 the slack had no room: FRAME SKIP / SPEED METER rows
# were removed since.)  OPTB is the meter's flag word (tools/speed/meter.py), fixed: exopt.screen asserts optb == AFOPT_OPTB.  --l2g: its own EXE gate is the 8 MB menu's span
# 0x80011bd4 (ap8menu.S), so g2gate8.S has it in pieces; the 8 MB path never runs g2get (whole files from upper RAM).
EXOPT = "--exopt" in sys.argv
OPTB = 0x800243c0                                 # exopt option bytes (mktag: the meter's flag word); AFOPT = OPTB + 9
RAM8OPT = "--ram8opt" in sys.argv                 # EX OPTIONS row 8MB MODE ON / OFF (option byte OPTB + 11)
assert not RAM8OPT or EXOPT and "--excard" in sys.argv and "--vsbg" not in sys.argv, "--ram8opt needs --exopt and --excard, and the jingle's --vsbg reader does not know it"
LIST8 = "--list8" in sys.argv                     # packed character blocks and one list of reads from the VS sequence on (s8/list8.h, docs/LOADTIME.md 25)
PRE8, PRE8N = LIST8, 2048                         # pre8.c: read in the main menu what a boot's first battle reads once (docs/LOADTIME.md 27)
LATE8 = next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--late8=")), LATE8MAX)     # (tests) sectors of a sprite file's tail
L2G = "--l2g" in sys.argv                         # the 2 MB game's packed frame groups: its gate goes to g2gate8.S's places


@contextlib.contextmanager
def lock(timeout=3600):
    t0 = time.time()
    while True:
        try:
            os.mkdir(LOCK); break
        except FileExistsError:
            if time.time() - t0 > timeout: raise SystemExit("mktag.lock held for an hour: " + LOCK)
            time.sleep(5)
    try:
        yield
    finally:
        os.rmdir(LOCK)


def link(GCC, pad):
    ld, objs = ("link8u.ld", ["up8.o", "glue.o", "tagload.o", "snd.o", "rdz.o"]) if L2G else (
        "link8.ld", ["entry8.o", "glue.o", "tagload.o", "snd.o", "rdz.o", "ap8.o"])
    subprocess.check_call([GCC + "ld", "-T", os.path.join(HERE, ld), "--defsym", "PAD=%d" % pad, *objs, "-o", "ap8.elf"], cwd=OBJ)
    out = {}
    for sec in (".glue", ".heapcap", ".blob", ".rdloop", ".rdent"):
        p = os.path.join(OBJ, "ap8" + sec + ".bin")
        subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", sec, "ap8.elf", p], cwd=OBJ)
        out[sec] = open(p, "rb").read()
    sym = {}
    for l in subprocess.check_output([GCC + "nm", "-n", "ap8.elf"], cwd=OBJ).decode().splitlines():
        p = l.split()
        if len(p) == 3: sym[p[2]] = int(p[0], 16) & 0xFFFFFFFF
    return out, sym


def build_s8():
    """8 MB voice streaming: engine + battle sound (s8/s8.c, s8/snd8e.c) linked at S8_CODE, a disc file (not in the
    blob) -> code bytes (4-padded).  Its own function: the release builder prebakes it (no compiler there)."""
    import mktag
    GCC, CF = mktag.GCC, mktag.CF
    os.makedirs(OBJ, exist_ok=True)
    import pepa.systems.ps1
    INFDIR = os.path.join(os.path.dirname(pepa.systems.ps1.__file__), "c")
    inf = ["-DLIST8", "-I" + INFDIR, "-DINFLATE_SM_ADDR=0x80100000"]                # list8.h LIST8_TAB
    objs = []
    for f, opt in ([("s8/s8.c", "-Os"), ("s8/snd8e.c", "-Os"), ("s8/list8.c", "-Os"), (os.path.join(INFDIR, "inflate.c"), "-O2"),
                    (os.path.join(INFDIR, "inflate_asm.S"), "-Os")]):
        objs.append(os.path.splitext(os.path.basename(f))[0] + ".o")
        subprocess.check_call([GCC + "gcc"] + inf + CF + [opt, "-ffreestanding", "-msoft-float", "-Wall", "-c", os.path.join(HERE, f), "-o", objs[-1]], cwd=OBJ)
    subprocess.check_call([GCC + "ld", "-T", os.path.join(HERE, "s8", "s8.ld"), *objs, "-o", "s8.elf"], cwd=OBJ)
    subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", ".text", "s8.elf", "s8.bin"], cwd=OBJ)
    code = open(os.path.join(OBJ, "s8.bin"), "rb").read()
    print("s8: engine %d of %d bytes" % (len(code), S8_CODEMAX - CUTN))
    assert len(code) <= S8_CODEMAX - CUTN, "engine binary %d B" % len(code)
    return code + bytes(S8_CODEMAX - len(code))                 # (cut_dir: the table)


def build_pre8():
    """pre8.c linked behind the achievements' menu module -> its sector without the table (add_content), the address"""
    import mktag, mshach, ahead
    GCC, CF = mktag.GCC, mktag.CF
    at = mshach.MOD_AT + mshach.MOD_SECTORS * 2048
    subprocess.check_call([GCC + "gcc"] + CF + ["-Os", "-fno-shrink-wrap", "-ffreestanding", "-msoft-float", "-Wall", "-c", os.path.join(HERE, "pre8.c"), "-o", "pre8.o"], cwd=OBJ)
    open(os.path.join(OBJ, "pre8.ld"), "w").write("SECTIONS {\n  .text 0x%08x : { *(.text.start) *(.text*) *(.rodata*) *(.data*) *(.sdata*) *(.sbss*) *(.bss*) *(COMMON) }\n"
        "  /DISCARD/ : { *(.reginfo) *(.MIPS.*) *(.pdr) *(.comment) *(.gnu.*) *(.mdebug*) *(.eh_frame) }\n}\n" % at)
    subprocess.check_call([GCC + "ld", "-T", "pre8.ld", "pre8.o", "-o", "pre8.elf"], cwd=OBJ)
    subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", ".text", "--set-section-flags", ".text=alloc,load,contents", "pre8.elf", "pre8.bin"], cwd=OBJ)
    code = open(os.path.join(OBJ, "pre8.bin"), "rb").read()
    print("pre8: %d of %d bytes at %#x" % (len(code), PRE8N - 4, at))
    assert len(code) <= PRE8N - 4 and code[8:12] == struct.pack("<I", 0x38455250), "the main menu's reader: %d bytes" % len(code)
    assert at == ahead.PRE8
    return code + bytes(PRE8N - 4 - len(code)) + struct.pack("<I", ahead.PRE8MARK), at


def build_up8():
    """--l2g: the 8 MB loader linked at CODE8 against the blob (ap8.elf) -> (bytes, symbols)"""
    import mktag
    GCC = mktag.GCC
    subprocess.check_call([GCC + "ld", "-T", os.path.join(HERE, "up8.ld"), "--defsym", "CODE8=0xffffffff%x" % CODE8, "-R", "ap8.elf",
                           "entry8.o", "ap8.o", "-o", "up8.elf"], cwd=OBJ)
    subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", ".up8", "up8.elf", "up8.bin"], cwd=OBJ)
    code = open(os.path.join(OBJ, "up8.bin"), "rb").read()
    assert len(code) % 4 == 0 and len(code) <= CODE8N - 4 and CODE8N % 2048 == 0 and CODE8N <= CODE8MAX, "8 MB loader %d B" % len(code)
    sym = {}
    for l in subprocess.check_output([GCC + "nm", "-n", "up8.elf"], cwd=OBJ).decode().splitlines():
        p = l.split()
        if len(p) == 3 and CODE8 <= int(p[0], 16) & 0xFFFFFFFF < CODE8 + CODE8MAX: sym[p[2]] = int(p[0], 16) & 0xFFFFFFFF
    print("up8: 8 MB loader %d of %d bytes at %#x" % (len(code), CODE8N - 4, CODE8))
    return code + bytes(CODE8N - 4 - len(code)), sym


def build_blob8():
    import mktag, region
    GCC, CF = mktag.GCC, mktag.CF
    os.makedirs(OBJ, exist_ok=True)
    cc = lambda args: subprocess.check_call([GCC + "gcc"] + CF + args, cwd=OBJ)
    # the 2 MB loader inside (no 8 MB / not a tag fight) gets mktag.build_blob's defines: the same 2 MB behaviour
    shrink = next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--testshrink=")), 0)
    if L2G:
        shrink, xdef, gdef = mktag.blob_defs()
        xdef, gdef = ["-DREGION_SHRINK=%d" % shrink] + xdef.split(), gdef.split()
    else: xdef = ["-DREGION_SHRINK=%d" % shrink] + (["-DMCFIX"] if "--mcfix" in sys.argv else []) + ([] if "--noa0copy" in sys.argv else ["-DA0COPY"]) + (
        ["-DPSTALL=1"] if "--pstall" in sys.argv else []) + (
        ["-DHERO"] if "--hero" in sys.argv else [])           # (1.2) HERO BATTLE (mode 5) is a tag fight: both loaders (mktag build_blob)
    if not L2G: gdef = []
    cc(["-Os", "-ffreestanding", "-msoft-float", "-Wall"] + xdef + ["-c", os.path.join(TL, "tagload.c"), "-o", "tagload.o"])
    import re
    nt = int(re.search(r"(?m)^#define NT (\d+)", open(os.path.join(TL, "tagload.c")).read()).group(1))
    cc(["-Os", "-ffreestanding", "-msoft-float", "-Wall", "-DNT=%d" % nt, "-DSND_NL=%d" % mktag.sndbuild.nl()] + (["-DCALLS_ON"] if mktag.CALLS() else []) + (["-DHERO"] if "--hero" in sys.argv else []) + (["-DTAGOPT"] if "--tagopt" in sys.argv else []) + (["-DAFOPT=0x%xu" % (OPTB + 9)] if EXOPT else []) + (["-DRAM8OPT=0x%xu" % (OPTB + 11)] if RAM8OPT else []) +
       (["-DWORK2=0x80140000u"] if "--work2" in sys.argv else []) +       # GitHub #23: code copies in the 2 MB area
       (["-DUPPER", "-DCODE8=0x%xu" % CODE8] if L2G else []) +
       ["-fno-tree-loop-distribute-patterns", "-fno-move-loop-invariants"] +
       ["-c", os.path.join(HERE, "ap8.c"), "-o", "ap8.o"])
    if L2G:
        assert RAM8OPT, "--l2g needs --ram8opt"
        cc(["-DCODE8=0x%x" % CODE8, "-DCODE8N=0x%x" % CODE8N, "-DRAM8OPT=0x%x" % (OPTB + 11),
            "-c", os.path.join(HERE, "up8.S"), "-o", "up8.o"])
    cc(gdef + ["-c", os.path.join(TL, "glue.S"), "-o", "glue.o"])
    mktag.sndbuild.objects(GCC, CF, OBJ)                       # tools/snd/snd.c (full sound banks, v10)
    mktag.rdz_object(GCC, CF, OBJ)                             # (1.2 load time) compressed stock files, tools/tagload/rdz.c
    cc(["-c", os.path.join(HERE, "entry8.S"), "-o", "entry8.o"])
    eng = build_s8()
    # mktag.py reserves ceil((blob + 4) / 2048) sectors for the blob but appends the strong decoder + the check word
    # after it: pad the blob so that they fit in those sectors
    strong = os.path.getsize(mktag.DSHDEC) if os.path.exists(mktag.DSHDEC) else 0
    if mktag.DEFER(): strong = 0                               # mktag.py reserves a sector for the payload, the padding would not fit
    out, sym = link(GCC, 0)
    L = len(out[".blob"]); pad = 0
    while -(-(L + pad + 4) // 2048) * 2048 < L + pad + strong + 4: pad += 4
    if pad: out, sym = link(GCC, pad)
    blob = out[".blob"]
    if L2G: assert blob[8:12] == struct.pack("<I", 0x3c180000 | (region.at(sym["rdz"]) + 0x8000 >> 16 & 0xffff)), "up8.S: the second entry is not at 8"
    assert -(-(len(blob) + 4) // 2048) * 2048 >= len(blob) + strong + 4
    assert sym["heapcap"] == 0x80010df8 and sym["heapcap_end"] <= 0x80010e90
    assert sym["glue"] == 0x80013580 and sym["glue_end"] <= 0x800136e0, "glue outside its range"
    if L2G: assert blob[:4] == struct.pack("<I", 0x08000000 | (region.at(mktag.ARENA + 0x14) >> 2 & 0x3FFFFFF))
    else: assert blob[:4] == struct.pack("<I", 0x08000000 | ((sym["ap8_main"] >> 2) & 0x3FFFFFF))
    assert mktag.ARENA + len(blob) + strong < 0x80091e00, "blob too big for the arena"
    # the resident part must be the 2 MB build's (same source, same flags): compare with the 2 MB link script
    ref = os.path.join(OBJ, "ref.elf")
    subprocess.check_call([GCC + "ld", "-T", os.path.join(TL, "link.ld"), "glue.o", "tagload.o", "snd.o", "rdz.o", "-o", ref], cwd=OBJ)
    for sec in (".glue", ".heapcap", ".rdloop", ".rdent"):
        p = os.path.join(OBJ, "ref" + sec + ".bin")
        subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", sec, ref, p], cwd=OBJ)
        assert open(p, "rb").read() == out[sec], "resident %s differs from the 2 MB build" % sec
    print("ap8 blob", len(blob), "bytes (pad %d, arena limit %d)" % (pad, 0x80091e00 - mktag.ARENA))
    import menus
    if not EXOPT: menus.AP8 = (sym["tl_dbg"] + 13, sym["tl_dbg"] + 15)   # OPTION line "ARCADE FRAMES": flag, show-if
    else:
        sys.path.insert(0, os.path.join(GAME, "tools", "gameplay")); import exopt
        exopt.TLDBG = sym["tl_dbg"]                                      # EX OPTIONS row ARCADE FRAMES: shown if tl_dbg[15]
    if L2G:                                                    # the 8 MB loader's file (add_content fills its tables)
        build_blob8.up, us = build_up8()
        for k in ("tl8_dir", "tl8_snd", "ap8_main", "rdz8"): sym[k] = us[k]
        if "--vspre" in sys.argv:                              # the VS sequence reads them the first time (tools/jingle/mshjg.c)
            mktag.UP8 = dict(JG_UP8=CODE8, JG_UP8N=CODE8N, JG_S8=S8_CODE, JG_S8N=r2k(len(eng)), JG_OFF8=OPTB + 11, FLUSHCACHE=sym["flushcache"])
    build_blob8.sym = sym
    build_blob8.rd = mktag.rd_sections(sym, lambda sec: out[sec])
    return out[".glue"], blob, sym, out[".heapcap"]


# resident menu part (ap8menu.S): small dead EXE ranges (tools/gameplay/deadcode.py candidates under 96 bytes,
# no j / jal into them from the EXE or any disc file incl. *.ARC: tools/speed/ahead.refcheck; see CODESPACE.md)
MRANGES = {"p": (0x80011bd4, 0x80011c28), "q": (0x800222cc, 0x80022310), "r": (0x8004c6e4, 0x8004c724),
           "s": (0x8003c2c4, 0x8003c2f4), "t": (0x8005795c, 0x8005798c), "u": (0x8007a8f4, 0x8007a920)}
# --l2g: ends of claimed dead ranges nothing uses (after exsc, exopt's a / c, a0mem's C3 / C5), docs/CODESPACE.md
GRANGES = {"v": (0x8003d994, 0x8003d9c0), "w": (0x8003b7f8, 0x8003b808), "x": (0x80010e80, 0x80010e90), "y": (0x80013a90, 0x80013a9c), "z": (0x800147e4, 0x800147f0)}
if L2G: MRANGES.update(GRANGES)
MENU_AT, OVL_BASE = 0x800994e0, 0x80094800


def menu_src():
    """ap8menu.S, with --l2g its ap8wr0 swapped for g2gate8.S's pieces"""
    import slib
    text = open(os.path.join(HERE, "ap8menu.S")).read()
    if not L2G: return text
    P = slib.pieces(text); del P["ap8wr0"]
    return "".join(P.values()) + "".join(slib.pieces(open(os.path.join(HERE, "g2gate8.S")).read()).values())


def gate_defs():
    import l2
    at = l2.g2at()
    return dict(G2AT=at, G2ENT=at + 4, G2END=l2.GG.build(at)[1]["g2endm"], MAGIC_HI=l2.MAGIC_HI)


def gate_syms(title):
    """l2.exe_patches: where the gate is (its bytes come with menu_part)"""
    menu_part(title)
    return menu_part.syms


def menu_part(title):
    """EXE patches of ap8menu.S (unused range bytes = break) and the OPDEMO word -> (exe, overlay word)"""
    sys.path[:0] = [os.path.join(GAME, "tools", "speed"), os.path.join(GAME, "tools", "gameplay")]
    import slib, menuversion, ahead, region
    ahead.refcheck(extra=list(MRANGES.values()))
    hook = menu_part.hook = menuversion.build(title)[1]
    x = menuversion.X_RIGHT - menuversion.CHAR_W * (len(title) + 4)
    defs = dict(TLDBG=build_blob8.sym["tl_dbg"], MENUHOOK=hook, MARKX=x, MARKY=menuversion.Y, RAM8OPT=OPTB + 11 if RAM8OPT else 0,
                PRE8=ahead.symbols()["ah_pre8"] if menu_part.pre8 else 0)
    assert hook == ahead.DEFS["MENUVER"]
    if L2G: defs.update(gate_defs())
    out, syms, plan = slib.pack(menu_src(), region.room(MRANGES), defs)
    menu_part.syms = syms
    if region.PORT: assert len(out.get("z", b"")) <= 4, "chunk z: the spare file table entry of a region build is at 0x800147e8 (tools/regiongame.py)"
    exe = []
    for k, (lo, hi) in region.room(MRANGES).items():
        b = out.get(k, b"")
        exe.append((lo, b + struct.pack("<I", 0x0000000d) * ((hi - lo - len(b)) // 4)))
    return exe, struct.pack("<I", 0x08000000 | (syms["ap8menu"] >> 2 & 0x3ffffff))


def r2k(x): return (x + 2047) & ~2047


def geometry(content, sn8=None):
    """cache slot geometry for the files of this disc -> (cs, c_dsp, c_hlp, c_ap8, ncs), and the A0 checks;
    sn8 = {bank: .SN8 bytes} (tools/snd/sn8build.py): a slot part for the character's file, COMMON's below the engine
    (geometry.c_sn8 / geometry.comat)"""
    import mktag
    dmax = 0; amax = 0
    for c in range(mktag.NCHAR):
        a0, a0size, iv = mktag.a0_file(c)
        n, = struct.unpack_from("<I", a0); assert n == 3
        o3, = struct.unpack_from("<I", a0, 20)                 # sec3 offset = header + sec1 + sec2
        span = iv[1] - iv[0]
        nf = 0
        if content and os.path.exists(os.path.join(content, "PL%02X.AP8" % c)):
            nf = struct.unpack_from("<I", open(os.path.join(content, "PL%02X.AP8" % c), "rb").read(), 12)[0]
            amax = max(amax, os.path.getsize(os.path.join(content, "PL%02X.AP8" % c)))
        assert 0x1c + 8 + span + 8 + o3 + 8 + 4 * nf <= WA, ("work area", c)
        assert r2k(len(a0) + mktag.dhdr_len(a0)) <= C_A0CAP, ("a0", c)
        dmax = max(dmax, len(mktag.stock_dsp(c)))
        if content and os.path.exists(os.path.join(content, "SP_PL%02X.DSP" % c)):
            dmax = max(dmax, os.path.getsize(os.path.join(content, "SP_PL%02X.DSP" % c)))
        h = os.path.join(mktag.FILES, f"HLP{c:02X}.SE")
        assert not os.path.exists(h) or r2k(os.path.getsize(h)) <= HLPCAP
    c_dsp = C_A0CAP; c_hlp = c_dsp + r2k(dmax); c_ap8 = c_hlp + HLPCAP; cs = c_ap8 + r2k(amax)
    top = 0x80800000
    geometry.c_sn8 = geometry.comat = 0
    if sn8:
        # voice streaming disc: ap8.c packs the cache records in one arena (exact sizes) up to COMMON.SN8; the four
        # biggest records of a battle (list ids 0x17-0x19 are separate records of the files of 2 / 8 / 7) must fit
        import sn8build
        geometry.comat = top = S8_CODE - r2k(len(sn8[sn8build.S.COMMON]))
        sn8[sn8build.S.COMMON] = sn8build.far_patch(sn8[sn8build.S.COMMON], top, S8_FAR)
        rec = {}
        for c in range(0x1a):
            f = {0x17: 2, 0x18: 8, 0x19: 7}.get(c, c)
            a0 = mktag.a0_file(f)[0]
            d = len(mktag.stock_dsp(f))
            ap = 0
            if content and os.path.exists(os.path.join(content, "SP_PL%02X.DSP" % f)):
                d = max(d, os.path.getsize(os.path.join(content, "SP_PL%02X.DSP" % f)))
                ap = os.path.getsize(os.path.join(content, "PL%02X.AP8" % f))
            rec[c] = r2k(len(a0) + mktag.dhdr_len(a0)) + r2k(d) + r2k(ap) + r2k(len(sn8[f]))
        worst = sum(sorted(rec.values())[-4:])
        print("arena %#x (%.2f MB), worst four records %#x (%.2f MB)" % (top - CACHE, (top - CACHE) / 2 ** 20, worst, worst / 2 ** 20))
        assert worst <= top - CACHE, "four characters do not fit in the cache arena"
        return cs, c_dsp, c_hlp, c_ap8, NCSMAX
    ncs = min(NCSMAX, (top - CACHE) // cs)
    assert ncs >= 4, "four characters do not fit in the cache"
    return cs, c_dsp, c_hlp, c_ap8, ncs


def pack_stream(raw, room, end=False):
    """data (whole sectors) packed for ap8.c take() -> (whole sectors: [zeros][raw deflate], stream offset, bytes the stream
    decodes to).  It is read so that it ends `room` bytes behind the end of the data's own place and is decoded forwards in
    place: after k bytes of the stream the output must not pass byte k of it.  end: the stream leaves out the last 8 bytes, zeros
    (the file's last sector is not full), so it is still 8 bytes ahead at its end.  An even offset: the decoder reads halfwords."""
    import zlib
    n = len(raw); assert n % 2048 == 0 and (not end or not any(raw[-8:])), "pack_stream: no zeros at the end"
    head = raw[:-8] if end else raw
    z = zlib.compressobj(9, zlib.DEFLATED, -15, 9); pk = z.compress(head) + z.flush()
    pk += bytes(len(pk) & 1)
    total = r2k(len(pk)); soff = total - len(pk); gap = n + room - len(pk)       # gap: the stream's first byte in the data's place
    d = zlib.decompressobj(-15); out = 0
    for k in range(0, len(pk), 64):                             # a step's output against its start, byte by byte where that
        d0, o0 = d.copy(), out                                  #  is too coarse
        out += len(d.decompress(pk[k:k + 64]))
        for i in range(k, min(k + 64, len(pk)) if out > gap + k else 0):
            o0 += len(d0.decompress(pk[i:i + 1]))
            assert o0 <= gap + i + 1, "pack_stream: the output passes the input"
    assert zlib.decompressobj(-15).decompress(pk) == head and total <= n + room
    return bytes(soff) + pk, soff, len(head)


def wsum(b):
    b += bytes(-len(b) % 4)
    return (0x5a17 + sum(struct.unpack("<%dI" % (len(b) // 4), b))) & 0xffffffff


def cut_file(c):
    """TAG OFF: character c as an assist partner -> (his file without the sprites, the relocation table behind it; the sprites; the
    helper bank as a .SN8), the parts of his cache record (ap8.c CUT)"""
    import mktag, sn8build
    a, tab, se = mktag.cut_parts(c)
    n, o1, n1, o2, n2, o3, n3 = struct.unpack_from("<7I", a)
    assert n == 3 and o3 == o2 + n2 and o3 % 4 == 0 and o3 + n3 == len(a), "PL%02X_11.A0: sections" % c
    assert 0x1c + 128 + o3 <= WA
    return a[:o3] + tab, a[o3:], sn8build.helper(se)


def pack_block(a0, dsp, ap8, sn8, late=None, first=8):
    """a character's block on the disc and its entry pk[] (ap8.c struct pk8): [.SN8][stream 1][stream 2].  Stream 1: A0, animation
    patch, the head of the sprite file (each in whole sectors, the record's order); stream 2: the sprite file's tail, at most
    `late` sectors, which a partner's load leaves for the fight intro.  At least the first `first` sectors are head."""
    whole = lambda b: b + bytes(-len(b) % 2048)
    late = LATE8 if late is None else late
    d = whole(dsp); nd = len(d) // 2048; tail = max(0, min(late, nd - first)); head = nd - tail
    if any(d[-8:]): tail, head = 0, nd                          # (never: the last sector is full)
    one = whole(a0) + whole(ap8) + d[:head * 2048]
    s2 = pack_stream(d[head * 2048:], 0, True) if tail else (b"", 0, 0)
    s1 = pack_stream(one, tail * 2048 - len(s2[0]), not tail)
    ent = struct.pack("<6H7I", len(s1[0]) // 2048, len(s2[0]) // 2048, s1[1], s2[1], head, tail, s1[2], s2[2],
                      wsum(a0), wsum(dsp), wsum(d[:head * 2048]), wsum(ap8), wsum(sn8))
    return whole(sn8) + s1[0] + s2[0], ent


menu_part.pre8 = 0                                              # main: the address of pre8.c


def add_content(name, content, blob, sym, geo, sn8=None):
    """append the content files (and the .SN8 voice streaming files) after the end of the built image, fill tl8_dir
    and tl8_snd in the blob on the disc.
    (1.2 load time, docs/LOADTIME12.md) voice streaming discs: a character with restored content gets one BLOCK laid
    out exactly like its cache record (ap8.c layout(): [A0 + table][sprites][animation patch][.SN8], each part in
    whole sectors): a cache miss reads the block in one go.  The directory entries of its sprite file, patch and .SN8
    point into the block (the per-part path reads the same bytes); the A0 is a copy of the one the 2 MB loader reads."""
    import mktag
    out = os.path.join(mktag.BUILD, name + ".bin")
    files = []
    for c in range(0x17 if content else 0):
        d = os.path.join(content, "SP_PL%02X.DSP" % c); a = os.path.join(content, "PL%02X.AP8" % c)
        files.append((open(d, "rb").read(), open(a, "rb").read()) if os.path.exists(d) and os.path.exists(a) else None)
    files += [None] * (0x17 - len(files))
    sec = lambda b: (len(b) + 2047) // 2048
    blk = {c: mktag.a0_file(c)[0] for c in range(0x17) if files[c] and sn8 and "--noblk" not in sys.argv}
    blk = {c: a0 + bytes(mktag.dhdr_len(a0)) for c, a0 in blk.items()}     # the record has the size of the A0 on the disc
    pk, pents = {}, b""
    for c in blk: pk[c], e = pack_block(blk[c], files[c][0], files[c][1], sn8[c]); pk[c] = (pk[c], e)
    cut = {}                                                    # TAG OFF: the assist partners' files, the same way
    if sn8 and "--tagopt" in sys.argv:
        cut = {c: cut_file(c) for c in range(1, 0x17)}
        cut = {c: (x, *pack_block(x[0], x[1], b"", x[2], first=1)) for c, x in cut.items()}
    end = os.path.getsize(out) // 2352
    img = mktag.Img(out)
    n = sum(sec(x[0]) + sec(x[1]) for x in files if x) + sum(sec(b) - sec(sn8[c]) for c, (b, e) in pk.items())
    n += sum(sec(x[0]) + sec(x[1]) + sec(b) for x, b, e in cut.values())
    nsn = sum(sec(b) for b in sn8.values()) + sec(FAR) + sec(bytes(S8_CODEMAX)) + (CODE8MAX // 2048 if L2G else 0) if sn8 else 0
    if n + nsn: img.extend(end, n + nsn + 150)
    lba = end; ents = b""; bents = b""; snpos = {}
    own = lba                                                   # the engine and the 8 MB loader (filled below), in front of COMMON: one read
    if sn8 and L2G: lba += (S8_CODEMAX + CODE8N) // 2048        #  in the main menu (pre8.c)
    com = {}                                                    # first what the first battle of a boot wants, COMMON's two parts,
    if sn8:                                                     #  then the packed blocks, one after the other, then the plain
        import sn8build                                         #  files the 8 MB loader falls back to and reads a partner's tail from
        com[0] = mktag.msf(lba) + struct.pack("<I", len(sn8[sn8build.S.COMMON])); img.wsectors(lba, sn8[sn8build.S.COMMON]); lba += sec(sn8[sn8build.S.COMMON])
        com[1] = (mktag.msf(lba) if FAR else bytes(4)) + struct.pack("<I", len(FAR))
        if FAR: img.wsectors(lba, FAR); lba += sec(FAR)
        snpos[sn8build.S.COMMON] = com[0]
    ct = [{}, {}, {}, {}, {}]                                    # struct cut8: a0, dsp, blk, sn, pk
    for c, x in enumerate(files):
        if c not in pk:
            pents += bytes(40); bents += bytes(8); continue
        data, e = pk[c]
        snpos[c] = mktag.msf(lba) + struct.pack("<I", len(sn8[c]))
        bents += mktag.msf(lba) + struct.pack("<I", len(data)); pents += e
        img.wsectors(lba, data); lba += sec(data)
        p = struct.unpack("<6H", e[:12])
        print("packed block %02X: %d -> %d + %d sectors (tail %d) + %d voices" % (c, sec(blk[c]) + sec(x[0]) + sec(x[1]), p[0], p[1], p[5], sec(sn8[c])))
    for c, (x, b, e) in cut.items():
        ct[2][c] = mktag.msf(lba) + struct.pack("<I", len(b)); ct[3][c] = mktag.msf(lba) + struct.pack("<I", len(x[2])); ct[4][c] = e
        img.wsectors(lba, b); lba += sec(b)
    if cut: print("cut-down partners: %d sectors before the fight, %d packed, %d plain" % (
        sum(sec(x[2]) + struct.unpack_from("<H", e)[0] for x, b, e in cut.values()), sum(sec(b) for x, b, e in cut.values()), sum(sec(x[0]) + sec(x[1]) for x, b, e in cut.values())))
    for c, x in enumerate(files):
        for data in x or []:
            img.wsectors(lba, data); ents += mktag.msf(lba) + struct.pack("<I", len(data)); lba += sec(data)
        if not x: ents += bytes(16)
    for c, (x, b, e) in cut.items():
        for i in (0, 1): img.wsectors(lba, x[i]); ct[i][c] = mktag.msf(lba) + struct.pack("<I", len(x[i])); lba += sec(x[i])
    cutd = b"".join(ct[i].get(c, bytes(40 if i == 4 else 8)) for i in range(5) for c in range(0x17))
    assert len(cutd) == CUTN
    low = bytearray(blob[:-4])                                    # --l2g: the tables are in the 8 MB loader's own file
    base = CODE8 if L2G else mktag.ARENA
    if L2G: blob = build_blob8.up + bytes(4)
    d8 = sym["tl8_dir"] - base
    assert blob[d8:d8 + 4] == b"AP8D"
    CHR = 24 + 8 * len(mktag.TIERDIRS) + 2 * mktag.NCOST         # sizeof(struct chr), tagload.c
    t = sym["tl_dir"] - mktag.ARENA + 8                          # tagload.c struct dir: chr.a0 of every character
    assert low[t - 8:t - 4] == struct.pack("<I", 0x4c474154)
    a0s = b"".join(bytes(low[t + CHR * c:t + CHR * c + 8]) for c in range(0x17))
    dirb = b"AP8D" + struct.pack("<6I", *geo, 1 if n else 0) + ents + a0s + bents + pents
    assert len(dirb) == 28 + 0x17 * 72, "struct dir8 size (ap8.c)"
    blob = bytearray(blob[:-4])
    blob[d8:d8 + len(dirb)] = dirb
    if sn8:
        pos = dict(snpos)
        for c in [sn8build.S.COMMON] + list(range(0x17)):
            if c in pos: continue
            pos[c] = mktag.msf(lba) + struct.pack("<I", len(sn8[c]))
            img.wsectors(lba, sn8[c]); lba += sec(sn8[c])
        ds = sym["tl8_snd"] - base
        assert blob[ds:ds + 4] == b"SN8D"
        code = build_s8()[:-CUTN] + cutd
        if L2G: cpos = mktag.msf(own) + struct.pack("<I", len(code)); img.wsectors(own, code)
        else: cpos = mktag.msf(lba) + struct.pack("<I", len(code)); img.wsectors(lba, code); lba += (len(code) + 2047) // 2048
        csum = (0x5a17 + sum(struct.unpack("<%dI" % (len(code) // 4), code))) & 0xffffffff
        fpos = com[1] if FAR else bytes(8)
        wsum0 = lambda b: wsum(b) - 0x5a17 & 0xffffffff
        comsum = 0x5a17 * (2 if FAR else 1) + wsum0(sn8[sn8build.S.COMMON]) + (wsum0(FAR) if FAR else 0) & 0xffffffff
        sdb = b"SN8D" + struct.pack("<3I", 1, csum, geometry.comat) + cpos + pos[sn8build.S.COMMON] + b"".join(pos[c] for c in range(0x17)) + fpos + struct.pack("<I", comsum)
        blob[ds:ds + len(sdb)] = sdb
        print("sn8: %d sectors (COMMON at %#x, slot part %#x, far part %d bytes at %#x)" % (nsn, geometry.comat, geometry.c_sn8, len(FAR), S8_FAR))
    if L2G:
        assert sn8, "--l2g: voice streaming discs only"
        up = bytes(blob)
        o = sym["up8_ent"] - mktag.ARENA
        assert low[o:o + 4] == b"UP8D"
        up += struct.pack("<I", (-1 - sum(struct.unpack("<%dI" % (len(up) // 4), up))) & 0xffffffff)
        assert len(up) == CODE8N
        at = own + S8_CODEMAX // 2048
        low[o:o + 4] = mktag.msf(at)
        img.wsectors(at, up)
        if PRE8:                                               # the main menu's reader: its table, sectors one after the other
            import mshach, region
            tab, p = b"", own
            for a, k in ((S8_CODE, S8_CODEMAX), (CODE8, CODE8N), (geometry.comat, len(sn8[sn8build.S.COMMON])), (S8_FAR, len(FAR))):
                assert k                                       # (pre8.c takes them all: struct ljob)
                tab += struct.pack("<3I", p, a, sec(bytes(k))); p += sec(bytes(k))
            t = mshach.LBA_AT + mshach.ARC_SECTORS + mshach.MOD_SECTORS; b = bytearray(img.rsec(t))
            assert bytes(b) == mshach.TAIL and b[8:12] == struct.pack("<I", 0x38455250) and not any(b[12:68]), "the main menu's reader is not behind the module"
            b[12:68] = tab + struct.pack("<2I", region.at(menu_part.hook), 0x5a17 - wsum(FAR) & 0xffffffff); img.wsectors(t, bytes(b))
        if mktag.UP8: mktag.vsruns.up8 = up + code + bytes(mktag.up8run() - len(up) - len(code))
        blob = low
    assert lba <= end + n + nsn, "%d sectors, room for %d" % (lba - end, n + nsn)
    blob += struct.pack("<I", -sum(struct.unpack(f"<{len(blob) // 4}I", blob)) & 0xFFFFFFFF)
    dmy_lba, dmy_size = mktag.LBA["DMY.DAT"]
    img.wsectors(dmy_lba, bytes(blob))
    if "--vspre" in sys.argv:                                  # the blob is also in the VS screen's runs
        for i, (l, x) in enumerate(mktag.vsruns.at): img.wsectors(l, mktag.vsruns(bytes(blob), i))
    img.fix()
    print("content: %d characters, %d sectors appended at %d; cache slot %#x x %d; %d one-read blocks" % (
        sum(1 for x in files if x), n, end, geo[0], geo[4], len(blk)))
    return bytes(blob)


def main(argv):
    import mktag, hackver
    hackver.check(argv)
    name = next((a for a in argv[1:] if not a.startswith("--")), None)
    assert name and name.startswith("mshvsf_ap8"), "build names: mshvsf_ap8*"
    content = next((a.split("=", 1)[1] for a in argv if a.startswith("--content=")), None)
    if "--content" in argv: content = argv[argv.index("--content") + 1]
    chd = "--chd" in argv
    arc = []
    if "--arcade" in argv:
        i = argv.index("--arcade") + 1
        while i < len(argv) and not argv[i].startswith("--"): arc.append(argv[i]); i += 1
        sys.path.insert(0, os.path.join(GAME, "tools", "ap"))
        import build8
        prg, roms, desc = build8.read_arcade(arc)
        content = os.path.join(GAME, "work", "ap", "b8", "set_" + hashlib.sha1(json.dumps(desc, sort_keys=True).encode()).hexdigest()[:10]
                               + ("_introfx" if "--introfx" in argv else "") + ("_norijp" if "--norijp" in argv else ""))
        # --introfx: Blackheart's intro pool animations (build8.INTRO_FX_SET) restored too (8 MB content only)
        build8.main(["build8", "--arcade"] + arc + ["--out", content] + (["--introfx"] if "--introfx" in argv else [])
                    + (["--norijp"] if "--norijp" in argv else []))
    # --sn8arc ZIP [ZIP]: the sound ROMs for the arcade voices when the frames come from --content (release builder)
    snarc = []
    if "--sn8arc" in argv:
        i = argv.index("--sn8arc") + 1
        while i < len(argv) and not argv[i].startswith("--"): snarc.append(argv[i]); i += 1
    args = [a for a in argv[1:] if a not in ("--chd", "--content", "--arcade", "--sn8arc", "--introfx") and a != content and a not in arc
            and a not in snarc and not a.startswith("--content=")]
    sys.path.insert(0, os.path.join(GAME, "tools", "snd"))
    import sn8build
    # 8 MB voice streaming (arcade voices with --arcade; --sn8stock: stock voices; --nosn8: none, the v10 banks)
    # --sn8full (1.1 8 MB, user): arcade voices to the arcade sample's own end, not cut to the PS1 span
    sn8 = None if "--nosn8" in argv else sn8build.all_files(None if "--sn8stock" in argv else (arc or snarc or None),
                                                            full="--sn8full" in argv)
    args = [a for a in args if a not in ("--nosn8", "--sn8stock", "--sn8full", "--work2")]
    args = [a for a in args if a != "--list8" and not a.startswith("--late8=")]
    assert LIST8 and L2G and sn8, "ap8.c needs --list8, --l2g and the voice streaming files"
    global FAR
    FAR = b""
    if sn8:     # (1.2) COMMON's hyper-finish calls + more voice items above the engine state (s8.h S8_FAR): arena room
        sn8 = dict(sn8)
        sn8[sn8build.S.COMMON], FAR = sn8build.far_split(sn8[sn8build.S.COMMON], S8_FARMAX,
                                                         {i for i in range(sn8build.S.FINISH, 0x640)})
    if "--a0copy" not in argv:               # (1.2) no A0 copies: 8 MB fights never read tier files (dual image size)
        args.append("--noa0copy"); sys.argv.append("--noa0copy")
    args = [a for a in args if a != "--a0copy"]
    if "--norijp" in args and (arc or snarc) and not any(a.startswith("--noriarc=") for a in args):
        args.append("--noriarc=" + "|".join(arc or snarc))       # (1.2) Norimaro's English balloon / hyper text: the same set
    mktag.NORI_ARGV = [argv[0]] + args
    if content and "--norijp" in args:       # the restored SP_PL11 must start with the --noriarc frames (build8.py --norijp)
        on, ext = mktag.nori_cfg()
        cf = os.path.join(content, "SP_PL11.DSP")
        if os.path.exists(cf):
            assert ext and ext.check(open(cf, "rb").read()), "content SP_PL11.DSP was built without build8.py --norijp (or another arcade set)"
    if L2G:
        import l2
        title = next((a.split("=", 1)[1] for a in args if a.startswith("--title=")), None)
        assert title, "--l2g needs --title (the menu part)"
        l2.GATE8 = lambda: gate_syms(title)
    with lock():
        geo = geometry(content, sn8)
        if PRE8:
            sys.path.insert(0, os.path.join(GAME, "tools", "ach")); import mshach
            os.makedirs(OBJ, exist_ok=True); mshach.TAIL, menu_part.pre8 = build_pre8()
        mktag.build_blob = build_blob8
        allp = mktag.allpatches
        p0, o0 = allp.patches, allp.overlay_patches
        allp.patches = lambda title=allp.menuversion.DEFAULT, msyms=None: p0(title, msyms) + (menu_part(title)[0] if title else [])
        allp.overlay_patches = lambda title=allp.menuversion.DEFAULT, msyms=None: o0(title, msyms) + (
            [("OPDEMO.BIN", MENU_AT - OVL_BASE, menu_part(title)[1])] if title else [])
        if EXOPT: args = args + ["--afrow"]                  # EX OPTIONS row ARCADE FRAMES (8 MB discs only)
        patches, blob, sym = mktag.main([argv[0]] + args)
        blob = add_content(name, content, blob, sym, geo, sn8)
    if chd:
        out = os.path.join(mktag.BUILD, name)
        subprocess.check_call([mktag.toolenv.chdman(), "createcd", "-i", out + ".cue", "-o", out + ".chd", "-f"],
                              stdout=subprocess.DEVNULL)
        print("chd:", out + ".chd")


if __name__ == "__main__":
    main(sys.argv)
