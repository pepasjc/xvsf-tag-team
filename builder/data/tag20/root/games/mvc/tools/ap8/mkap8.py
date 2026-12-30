"""Build the MvC tag-hack disc with the 8 MB loader ("ap8", 1.0 line).

    python games/mvc/tools/ap8/mkap8.py NAME [--chd] [mktag.py options]          (NAME = mvc_ap8* / mvc_8*)

Same disc as tools/tagload/mktag.py (it does the whole build, every 1.0 option), plus:
  * the loader blob gets a tiny stub (ap8stub.c + entry8.S, blob word 0 -> j ap8_ent): no 8 MB -> tl_wrap = the 2 MB
    loader, unchanged; 8 MB -> the 8 MB module.
  * the 8 MB module = tools/tagload/tagload.c compiled again with the same defines + AP8MOD (placement region
    [AP8_START, AP8_TOP) in upper RAM, stock RLE sprite files for everybody, no SPU store, no --share pairs) + snd.c +
    ap8m.c, linked at MOD (0x80200000).  Its directories are copied from the blob at every battle (same layout,
    checked here).  Appended after the image; the blob's .dir8 entry points at it.
Objects go to tools/ap8/obj/.  Holds the shared lock games/mvc/work/mktag.lock (as mk.sh / the old mkap8).
"""
import os, sys, struct, subprocess, time, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT = os.path.abspath(os.path.join(GAME, "..", ".."))
TL = os.path.join(GAME, "tools", "tagload")
OBJ = os.path.join(HERE, "obj")
LOCK = os.environ.get("MKTAG_LOCK") or os.path.join(GAME, "work", "mktag.lock")   # mk11tv8.sh: the shared MVC_LOCK

MOD, PRIS, MODMAX = 0x80200000, 0x80210000, 0xF000   # (0x8020f000: ap8m.c CLUTS)
AP8_START = int(os.environ.get("AP8_START", "0x80220000"), 0)   # (env: test builds)
AP8_TOP = int(os.environ.get("AP8_TOP", "0x80340000"), 0)   # code + kind-6 sets + SPVC + assists; then the A0 cache
AP8_A0C = int(os.environ.get("AP8_A0C", "0x80220000"), 0)     # stock PLxx_10.A0 cache .. 0x80600000 (ap8m.c); the
                                                                # characters' code / sets / assists stay in the 2 MB region
BOOT8 = 0x8014d800              # boot stub (zero in the EXE image 0x800f229e-0x8014e500; diag discs use 0x8014e000)


def hi58():
    """low half of the 8 MB test's upper address: 6 MB above the word at 0x800858ac, which a region build moves (the lower
    address is carried over at the end of the build, the upper one is not in the executable)"""
    sys.path.insert(0, os.path.join(ROOT, "tools")); import region
    a = region.at(0x800858ac); assert a >> 16 == 0x8008 and not a & 0x8000, hex(a)
    return a & 0xffff


def boot8_code(prev):
    """boot stub between the --ach copy stub and the game's entry (user 2026-11-24: on 8 MB the INTRO row defaults
    to STOCK = full intros; 2 MB keeps the image's power-on value).  8 MB write test as entry8.S; only t0-t5
    (a0 / a1 / sp / gp untouched)."""
    sys.path.insert(0, os.path.join(GAME, "tools", "gameplay")); import optrows
    ib = optrows.BYTES["INTRO"]
    w = [0x3c088008, 0x8d0958ac, 0x3c0a8068, 0x01205827,          # lui t0,0x8008; lw t1,0x58ac(t0); lui t2,0x8068; nor t3,t1,0
         0xad4b0000 | hi58(), 0x8d4c0000 | hi58(), 0x8d0d58ac, 0xad0958ac,          # sw t3,hi; lw t4,hi; lw t5,lo; sw t1,lo
         0x158b0004, 0x00000000, 0x15a90002, 0x3c080000 | (ib + 0x8000 >> 16),   # bne t4,t3,+4; nop; bne t5,t1,+2; lui t0,%hi(INTRO)
         0xa1000000 | (ib & 0xffff),                              # sb zero,%lo(INTRO)(t0)
         0x3c080000 | (prev >> 16), 0x35080000 | (prev & 0xffff),  # lui t0; ori t0 (prev)
         0x01000008, 0]                                           # jr t0; nop
    return struct.pack("<%dI" % len(w), *w)


RAM8OPT = False
R8MENU, R8BYTE = 0x807dfe00, 0x807dff40   # --frames8: 8 MB menu routine + ARCADE FRAMES byte (0 = ON) in upper RAM


def _hl(a): return ((a + 0x8000) >> 16) & 0xFFFF, a & 0xFFFF


def fr8_menu(args):
    """--frames8 menu pieces (user 2026-11-24): on 8 MB the main-menu version line reads "<title> 8MB" and the EX OPTIONS
    INTRO row becomes ARCADE FRAMES ON / OFF (same slot; intros are always full on 8 MB).  The EX table lives in OPDEMO's
    slack (reloaded with the menu), so the resident version-line stub (mvcver, --titlefix) is routed through a routine in
    upper RAM (copied by the boot stub, 8 MB only) that re-points the INTRO row entry every main-menu frame and draws the
    text.  -> (routine bytes, row entry address, resident stub word address)"""
    sys.path.insert(0, os.path.join(GAME, "tools", "gameplay")); sys.path.insert(0, os.path.join(ROOT, "tools"))
    import mvcver, exopt, optrows
    from mipsasm import Asm
    title = mvcver.text_of(args)
    assert title and "--titlefix" in args and "--exopt" in args and "--introopt" in args, "--frames8 menu: needs --title --titlefix --exopt --introopt"
    rows = [l for l, v in exopt.rows(args)]
    code, syms = exopt.build(args + ["--ver=" + title])  # (as mktag: --title adds --ver=TITLE before EX OPTIONS is built)
    rowent = syms["ROWS"] + 24 * rows.index("INTRO")
    h_, l_ = _hl(syms["VER"])                          # the EX screen's version line: lui a0 / addiu a0 VER, lui a1 VERX
    vi = code.find(struct.pack("<2I", 0x3C040000 | h_, 0x24840000 | l_))
    assert vi >= 0 and vi % 4 == 0 and struct.unpack_from("<I", code, vi + 8)[0] >> 16 == 0x3C05, "EX OPTIONS version line code"
    verpos = optrows.SLACK + vi
    (org, rcode), _ = mvcver.resident_patches(title)
    text = title + " 8MB"
    x = mvcver.X_RIGHT - mvcver.CHAR_W * len(text)
    a = Asm(R8MENU)
    def la(r, lab_addr):
        h, l = _hl(lab_addr); a.lui(r, h); a.addiu(r, r, l - 0x10000 if l >= 0x8000 else l)
    a.label("r8menu")
    la("$t0", rowent)
    la("$t1", R8BYTE); a.sw("$t1", 0, "$t0")
    a.addiu("$t1", "$zero", 2); a.sw("$t1", 4, "$t0")
    strs = [("lab", b"ARCADE FRAMES"), ("on", b"ON"), ("off", b"OFF"), ("txt", text.encode())]
    n_code = 2 + 3 + 2 + 3 * 3 + 1 + 2 + 3 * 3 + 2 + 2 + 3 + 4   # instructions before the strings (checked below)
    base = R8MENU + 4 * n_code; sa = {}
    if RAM8OPT: base += 4 * 12                          # the call of sel8_menu below
    for k, b_ in strs: sa[k] = base; base += (len(b_) + 4) // 4 * 4
    la("$t1", sa["lab"]); a.sw("$t1", 8, "$t0")
    la("$t1", sa["on"]); a.sw("$t1", 12, "$t0")
    la("$t1", sa["off"]); a.sw("$t1", 16, "$t0")
    a.sw("$zero", 20, "$t0")
    la("$t0", verpos)                                  # EX OPTIONS footer: the same "... 8MB" text, centred
    h2, l2 = _hl(sa["txt"])
    for k_, w_ in enumerate((0x3C040000 | h2, 0x24840000 | l2, 0x3C050000 | (0x100 - 4 * len(text)))):
        a.lui("$t1", w_ >> 16); a.ori("$t1", "$t1", w_ & 0xFFFF); a.sw("$t1", 4 * k_, "$t0")
    if RAM8OPT:                                         # sel8.c sel8_menu: the 8MB MODE row, ON / OFF (once the engine is in)
        a.lui("$t0", 0x8080); a.lw("$t1", 0x8000 - 0x10000, "$t0")          # ST->magic (SEL8_ST)
        a.lui("$t2", 0x3138); a.ori("$t2", "$t2", 0x4c53); a.bne("$t1", "$t2", "nom8"); a.nop()
        a.lui("$t0", 0x807e); a.lw("$t1", 0xff50 - 0x10000, "$t0"); a.nop()
        a.jalr("$t1"); a.nop(); a.nop()
        a.label("nom8")
    la("$a0", sa["txt"])
    a.lui("$a1", x); a.ori("$a1", "$a1", mvcver.Y)
    a.lui("$a2", 0x0800 | mvcver.COLOUR); a.jal(mvcver.FONT); a.ori("$a2", "$a2", 1)
    a.lw("$ra", 0x10, "$sp"); a.nop(); a.jr("$ra"); a.addiu("$sp", "$sp", 0x18)
    if RAM8OPT: n_code += 12
    assert a.size() == 4 * n_code, (a.size(), n_code)
    for k, b_ in strs: a.label(k); a.blob(b_ + b"\0" * (4 - len(b_) % 4))
    rt = a.assemble()
    assert a.labels()["lab"] == sa["lab"] and a.labels()["txt"] == sa["txt"] and len(rt) <= R8BYTE - R8MENU
    hook = org + 8                                     # mvcver.build: word 2 = lui a0, %hi(text)
    assert struct.unpack_from("<I", rcode, 8)[0] >> 16 == 0x3C04, "resident stub layout"
    fr8_menu.verpos = verpos
    if RAM8OPT:                                         # what sel8_menu needs to know about the EX OPTIONS screen
        assert "NR" in syms, "--ram8opt: EX OPTIONS without the row count byte (--ps23)"
        h, l = _hl(syms["ROWS"])
        at = [code.find(struct.pack("<2I", w0 << 16 | h, w1 << 16 | l)) for w0, w1 in ((0x3C02, 0x2442), (0x3C11, 0x2631))]
        assert min(at) >= 0 and len(rows) <= 9, ("EX OPTIONS table references", at, rows)
        fr8_menu.m8 = dict(M8ROWS=syms["ROWS"], M8NR=syms["NR"], M8LA1=optrows.SLACK + at[0], M8LA2=optrows.SLACK + at[1],
                           M8TXT=sa["txt"] + len(title))
        if "ARCADE FRAMES" in rows:               # --solo-frames: the 2 MB game's own row goes (one row sets both
            cnt = [code.find(struct.pack("<4I", 0x3C0D8001, 0x91AD1768, a_, b_)) for a_, b_ in ((0x25CEFFFF, 0x01CD7021), (0x2508FFFF, 0x010D4021))]
            assert min(cnt) >= 0 and rows[-1] == "ARCADE FRAMES", ("EX OPTIONS row count", cnt, rows)
            fr8_menu.m8.update(M8CNT1=optrows.SLACK + cnt[0] + 8, M8CNT2=optrows.SLACK + cnt[1] + 8)   # bytes), so does "one row less with TAG ON"
    return rt, rowent, hook, optrows.BYTES["INTRO"]


def boot8_fr(prev, args):
    """boot stub with the --frames8 menu (8 MB only after the write test): INTRO byte STOCK, the routine copied to
    R8MENU, ARCADE FRAMES byte = 0 (ON), resident stub word 2 -> j r8menu (its delay slot = the stub's addiu a0: harmless)"""
    sys.path.insert(0, os.path.join(ROOT, "tools")); sys.path.insert(0, os.path.join(GAME, "tools", "gameplay"))
    from mipsasm import Asm
    import optrows
    rt, rowent, hook, ib = fr8_menu(args)
    a = Asm(BOOT8)
    for w in (0x3c088008, 0x8d0958ac, 0x3c0a8068, 0x01205827, 0xad4b0000 | hi58()):
        a.word(w)                                      # 8 MB write test (as boot8_code / entry8.S): lo, ~lo -> hi
    a.lui("$t4", 0xbfc0); a.lw("$t4", 0, "$t4"); a.nop()   # BIOS-ROM read: drains the CPU write buffer (real hardware
                                                           # answers a load right after a store from RAM, not the buffer)
    for w in (0x8d4c0000 | hi58(), 0x8d0d58ac, 0xad0958ac):
        a.word(w)                                      # lw t4, hi; lw t5, lo; sw t1, lo (lo back)
    a.bne("$t4", "$t3", "done"); a.nop()
    a.bne("$t5", "$t1", "done"); a.nop()
    h, l = _hl(ib); a.lui("$t0", h); a.sb("$zero", l - 0x10000 if l >= 0x8000 else l, "$t0")
    def la(r, v):
        h, l = _hl(v); a.lui(r, h); a.addiu(r, r, l - 0x10000 if l >= 0x8000 else l)
    la("$t0", 0); la("$t1", R8MENU); la("$t2", 0)     # src / end patched below (data label)
    a.label("cp")
    a.lw("$t3", 0, "$t0"); a.addiu("$t0", "$t0", 4); a.sw("$t3", 0, "$t1"); a.bne("$t0", "$t2", "cp"); a.addiu("$t1", "$t1", 4)
    la("$t0", R8BYTE); a.sb("$zero", 0, "$t0")
    # read-back check (SwanStation's 2 MB mode answers the write test from open bus): the routine's first and last word
    # must read back from upper RAM, else no hook (the version line / EX table stay stock)
    a.lui("$t4", 0xbfc0); a.lw("$t4", 0, "$t4"); a.nop()   # drain the write buffer before reading the copy back
    la("$t0", R8MENU); la("$t1", 0); a.lw("$t2", 0, "$t0"); a.lw("$t3", 0, "$t1"); a.nop(); a.bne("$t2", "$t3", "done"); a.nop()
    la("$t0", R8MENU + len(rt) - 4); la("$t1", 0); a.lw("$t2", 0, "$t0"); a.lw("$t3", 0, "$t1"); a.nop(); a.bne("$t2", "$t3", "done"); a.nop()
    jw = 0x08000000 | (R8MENU >> 2 & 0x3FFFFFF)
    la("$t0", hook); h, l = _hl(jw); a.lui("$t1", (jw >> 16) & 0xFFFF); a.ori("$t1", "$t1", jw & 0xFFFF); a.sw("$t1", 0, "$t0")
    a.label("done")
    a.lui("$t0", prev >> 16); a.ori("$t0", "$t0", prev & 0xFFFF); a.jr("$t0"); a.nop()
    a.label("data"); a.blob(rt)
    code = bytearray(a.assemble()); L = a.labels()
    src, end = L["data"], L["data"] + len(rt)
    def put(o, r, v):                                  # la r, v at byte offset o (lui + addiu)
        h, l = _hl(v); struct.pack_into("<2I", code, o, 0x3C000000 | r << 16 | h, 0x24000000 | r << 21 | r << 16 | l)
    i0 = (L["cp"] - BOOT8) // 4 - 6                    # the three la's before cp: t0 src, t1 dst, t2 end
    put(i0 * 4, 8, src); put((i0 + 4) * 4, 10, end)
    rb = [i for i in range(0, len(code) - 8, 4) if struct.unpack_from("<2I", code, i) == (0x3C090000, 0x25290000)]
    assert len(rb) == 2, rb                            # the read-back checks' source words (la t1, 0)
    put(rb[0], 9, src); put(rb[1], 9, end - 4)
    assert len(code) <= 0x800 and BOOT8 + len(code) <= 0x8014e000
    print("ap8: frames8 menu: routine %d B at %#x, EX row entry %#x (INTRO -> ARCADE FRAMES, byte %#x), version hook %#x, EX footer %#x, boot stub %d B" % (
        len(rt), R8MENU, rowent, R8BYTE, hook, fr8_menu.verpos, len(code)))
    fr8_menu.rowent = rowent; fr8_menu.ib = ib
    return bytes(code)


@contextlib.contextmanager
def lock(timeout=7200):
    t0 = time.time()
    while True:
        try:
            os.mkdir(LOCK); break
        except (FileExistsError, PermissionError):
            if time.time() - t0 > timeout: raise SystemExit("mktag.lock held for two hours: " + LOCK)
            time.sleep(5)
    try:
        yield
    finally:
        os.rmdir(LOCK)


def r2k(x): return (x + 2047) & ~2047


def nm(GCC, elf, cwd):
    sym = {}
    for l in subprocess.check_output([GCC + "nm", "-n", elf], cwd=cwd).decode().splitlines():
        q = l.split()
        if len(q) == 3: sym[q[2]] = int(q[0], 16) & 0xFFFFFFFF
    return sym


def jword(a): return struct.pack("<I", 0x08000000 | ((a >> 2) & 0x3FFFFFF))


def uncut_header():
    """per character the code-item words the 2 MB build changed for frame substitution (--redcut / --wmhover), with
    their stock values: the 8 MB module puts them back (ap8m.c ap8_uncut).  Built by comparing mktag's code item with
    the same item built without those two options; any other difference is an error."""
    import mktag
    cut = [a for a in ("--redcut", "--wmhover") if a in sys.argv]
    rows, tot = [], 0
    for c in mktag.CHARS:
        it = mktag.a0_item(c)[0][0]
        argv0 = list(sys.argv)
        sys.argv[:] = [a for a in sys.argv if a not in cut]
        try:
            st = mktag.a0_item(c)[0][0]
        finally:
            sys.argv[:] = argv0
        assert len(it) == len(st), c
        diff = [k for k in range(0, len(it), 2) if it[k:k + 2] != st[k:k + 2]]
        if not diff: continue
        rows.append([c, len(diff)] + sum(([k, struct.unpack_from("<H", st, k)[0]] for k in diff), []))
        tot += len(diff)
    assert all(k < 0x100000 for r in rows for k in r)
    print("ap8: uncut %d frame-table words in %d characters" % (tot, len(rows)))
    w = sum(rows, []) + [0]
    NL = chr(10)
    return "static const u32 uncut_tab[] = {" + NL + ("," + NL).join(", ".join("%d" % x for x in w[i:i + 16]) for i in range(0, len(w), 16)) + NL + "};" + NL


def build_blob8(orig):
    import mktag
    GCC, CF = mktag.GCC, mktag.CF
    os.makedirs(OBJ, exist_ok=True)
    seen = []
    cc0 = mktag.subprocess.check_call
    def spy(cmd, *a, **k):
        if any(str(x).endswith("tagload.c") for x in cmd): seen.append(list(cmd))
        return cc0(cmd, *a, **k)
    mktag.subprocess.check_call = spy
    try:
        glue, res, blob, rsym = orig()                  # the 2 MB build (tagload.o, snd.o, glue.o in tools/tagload)
    finally:
        mktag.subprocess.check_call = cc0
    assert len(seen) == 1, seen
    cc = lambda args, cwd=OBJ: subprocess.check_call([GCC + "gcc"] + CF + args, cwd=cwd)
    cc(["-c", os.path.join(HERE, "entry8.S"), "-o", "entry8.o", "-DHI58=0x%x" % hi58()] + (["-DDRAIN8"] if FR8 else []))   # FR8: write-buffer drain
    o = lambda n: os.path.join(OBJ, n)
    t = lambda n: os.path.join(TL, n)
    subprocess.check_call([GCC + "ld", "-T", os.path.join(HERE, "link8.ld"), "glue.o", "tagload.o", "snd.o",
                           o("entry8.o"), "-o", o("ap8.elf")], cwd=TL)   # link8.ld names glue.o
    out = {}
    for sec in (".g1", ".g2", ".res", ".rh", ".hg", ".blob", ".post"):
        p = o("ap8" + sec + ".bin")
        subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", sec, "ap8.elf", p], cwd=OBJ)
        out[sec] = open(p, "rb").read()
    sym = nm(GCC, "ap8.elf", OBJ)
    mktag.PLAN = mktag.plan_code("ap8.elf", OBJ)         # (it calls into this blob)
    rd = lambda s: open(t("tagload" + s + ".bin"), "rb").read()
    for sec in (".g1", ".g2", ".res", ".rh", ".hg", ".post"):
        assert out[sec] == rd(sec), "resident %s differs from the 2 MB build" % sec
    for k in ("glue", "flushcache", "blobent", "heapcap", "tl_entry", "tl_dbg", "dshptr", "dsaptr", "hcguard", "rhook",
              "tl_pend", "post", "post_list", "tl_wrap"):
        assert sym[k] == rsym[k], k
    b = bytearray(out[".blob"])
    assert sym["tl_wrap"] == 0x80092c50, hex(sym["tl_wrap"])
    sys.path.insert(0, os.path.join(ROOT, "tools")); import region; jw = lambda k: jword(region.at(sym[k]))
    assert b[:4] == jw("tl_wrap") and b[8:12] == jw("tl_restore")
    b[:4] = jw("ap8_ent")
    grow = len(b) - len(blob)
    print("ap8: blob %d B (2 MB blob %d, stub +%d)" % (len(b), len(blob), grow))
    assert sym["blob_end"] - sym["snd_dir"] == rsym["blob_end"] - rsym["snd_dir"]
    # ---- the module ----
    cmd = seen[0]
    i = cmd.index("-o"); cmd = cmd[:i] + ["-o", o("tagload8.o")] + cmd[i + 2:]
    cmd += ["-DAP8MOD"] + (["-DAP8FR"] if FR8 and not MENUONLY else []) + (["-DAP8UP", "-DAP8_START=0x%08xu" % AP8_START, "-DAP8_TOP=0x%08xu" % AP8_TOP] if os.environ.get("AP8UP") else [])
    L = mktag.lba_map()
    a0sz = r2k(max(L["PL%02X_10.A0" % c][1] for c in mktag.CHARS))
    assert (0x80600000 - AP8_A0C) // a0sz >= 6, "A0 cache: fewer than 6 slots"
    subprocess.check_call(cmd, cwd=TL)
    S8 = os.path.join(HERE, "s8")                         # obj/snd.o: the blob's defines + SND8 (voice streaming, s8/snd8.inc)
    mktag.sndbuild.objects(GCC, CF + ["-DSND8", "-I", S8], OBJ)
    cc(["-Os", "-ffreestanding", "-msoft-float", "-Wall", "-c", os.path.join(S8, "s8.c"), "-o", "s8.o"])
    open(o("uncut.h"), "w").write(uncut_header())
    cc(["-Os", "-ffreestanding", "-msoft-float", "-Wall", "-I", OBJ, "-DAP8_BSDIR=0x%08xu" % sym["snd_dir"]] + (["-DAP8FR"] if FR8 and not MENUONLY else []) + (["-DRAM8OPT"] if RAM8OPT else []) +
        ["-DAP8FR_" + x.upper() for x in os.environ.get("FR8_DBG", "").split(",") if x] + [
        "-DAP8_A0C=0x%08xu" % AP8_A0C] + (["-DAP8RC"] if RC8 else []) + (["-DAP8DEFER=%du" % int(os.environ.get("DEFER8_SECT", "340"))] if DEFER8 else []) + [ "-DAP8_A0SZ=0x%xu" % a0sz,
        "-c", os.path.join(HERE, "ap8m.c"), "-o", "ap8m.o"])
    objs = ["ap8m.o", "tagload8.o", "snd.o", "s8.o"]
    if RC8:                                             # --rcache: per-match file cache in front of RD (rc.c) + pepa inflate
        import pepa.systems.ps1 as _p
        pc = os.path.join(os.path.dirname(_p.__file__), "c")
        inf = ["-DINFLATE_SM_ADDR=0x807dfc00", "-I", pc]     # InflateSm (0x1c0 B) between rc's state and the menu routine
        cc(["-Os", "-ffreestanding", "-msoft-float", "-Wall"] + inf + (["-DRCDBG"] if os.environ.get("RCDBG") else []) +
           (["-DAP8DEFER=1"] if DEFER8 else []) +
           ["-c", os.path.join(HERE, "rc.c"), "-o", "rc.o"])
        cc(["-O2", "-ffreestanding", "-msoft-float"] + inf + ["-c", os.path.join(pc, "inflate.c"), "-o", "inflate.o"])
        cc(inf + ["-c", os.path.join(pc, "inflate_asm.S"), "-o", "inflate_asm.o"])
        objs += ["rc.o", "inflate.o", "inflate_asm.o"]
    undef, defd = set(), set()
    for ob in objs:
        for l in subprocess.check_output([GCC + "nm", ob], cwd=OBJ).decode().splitlines():
            q = l.split()
            if len(q) == 2 and q[0] == "U": undef.add(q[1])
            elif len(q) == 3 and q[1] in "TDBRCGSV": defd.add(q[2])
    need = sorted((undef - defd) - {"m_sdir", "m_end"})
    miss = [x for x in need if x not in sym]
    assert not miss, ("module symbols not in the blob", miss)
    open(o("mod.ld"), "w").write(
        "SECTIONS {\n  .mod 0x%08x : { ap8m.o(.text.start) *(.text) *(.text.*) *(.rodata*) *(.data*) *(.sdata*) *(.sbss*) "
        "*(.bss*) *(COMMON) . = ALIGN(4); *(.dir8m) . = ALIGN(4); m_sdir = .; *(.sdir) . = ALIGN(4); *(.dir) . = ALIGN(4); m_end = .; }\n"
        "  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }\n}\n" % MOD)
    defs = sum((["--defsym", "%s=0x%08x" % (x, sym[x])] for x in need), [])
    subprocess.check_call([GCC + "ld", "-T", "mod.ld"] + defs + objs + ["-o", "mod.elf"], cwd=OBJ)
    subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", ".mod", "mod.elf", "mod.bin"], cwd=OBJ)
    msym = nm(GCC, "mod.elf", OBJ)
    mod = open(o("mod.bin"), "rb").read()
    assert msym["m_end"] - msym["m_sdir"] == sym["blob_end"] - sym["snd_dir"], "module directory layout differs"
    assert len(mod) == msym["m_end"] - MOD and len(mod) % 4 == 0
    assert r2k(len(mod)) <= MODMAX, "module %d B > %d" % (len(mod), MODMAX)
    build_blob8.mod = mod
    build_blob8.msym = msym
    print("ap8: module %d B at %#x (tl_main %#x), A0 cache %#x-0x80600000 (%d x %#x), %d blob symbols" %
          (len(mod), MOD, msym["tl_main"], AP8_A0C, min(8, (0x80600000 - AP8_A0C) // a0sz), a0sz, len(need)))
    glue = [(a, out[s]) for (a, _), s in zip(glue, (".g1", ".g2", ".hg", ".rh"))]
    return glue, out[".res"], bytes(b), sym


SEL8 = False                                            # --sel8: the select-screen engine (sel8.c, docs/LOADTIME.md 14)
SEL8_BASE, SEL8_TOP, SEL8_ST = 0x807f0000, 0x807f8000, 0x807f8000   # copied by the 8 MB boot chain; sel8.h
SEL8_STSZ = 0x800
SEL8_HOLE = 0x807d1940, 0x807d2000                      # --ram8opt: free between s8's list staging and rc.c's arena range


def build_sel8(exe=None):
    """sel8.c linked at SEL8_BASE -> (image bytes up to the end of .dir, bss end, symbols); exe(address, n) = the EXE's
    bytes, for --ram8opt (the words 8MB MODE OFF puts back)"""
    import mktag
    GCC, CF = mktag.GCC, mktag.CF
    os.makedirs(OBJ, exist_ok=True)
    cc = lambda args: subprocess.check_call([GCC + "gcc"] + CF + args, cwd=OBJ)
    import pepa.systems.ps1 as _p
    pc = os.path.join(os.path.dirname(_p.__file__), "c")
    inf = ["-DINFLATE_SM_ADDR=0x807f8800", "-I", pc]       # sel8.h SEL8_SM: its own copy of pepa inflate
    m8 = []
    if RAM8OPT:
        sys.path.insert(0, os.path.join(ROOT, "tools")); import region
        w = lambda at, n: struct.unpack("<%dI" % n, region.stock_code(region.at(at), 4 * n, exe))
        play = w(0x80086fc8, 9)
        assert (play[0], play[8]) == (0x92230011, 0xafa30034) and w(0x8001bc88, 2) == (0x~~~~~~~~, 0x~~~~~~~~) and w(
            0x80022f54, 1) == (0x0c005c98,), "--ram8opt: the voice streaming's hook sites"
        v = dict(fr8_menu.m8, M8RD0=w(RD_AT, 2)[0], M8RD1=w(RD_AT, 2)[1])
        m8 = ["-DRAM8OPT", "-DM8PLAY=" + ",".join("0x%08xu" % (x ^ 0x5ec7a11d) for x in play)] + ["-D%s=0x%08xu" % x for x in v.items()] + ["-fdata-sections"]
    cc(["-Os", "-mno-check-zero-division", "-ffreestanding", "-msoft-float", "-Wall"] + m8 + inf + ["-c", os.path.join(HERE, "sel8.c"), "-o", "sel8.o"])
    cc(["-O2", "-ffreestanding", "-msoft-float"] + m8[-1:] + inf + ["-c", os.path.join(pc, "inflate.c"), "-o", "sel8inf.o"])
    cc(inf + ["-c", os.path.join(pc, "inflate_asm.S"), "-o", "sel8infa.o"])
    open(os.path.join(OBJ, "sel8.ld"), "w").write(
        "SECTIONS {\n" + ("  .hole 0x%08x (NOLOAD) : { s8_hole = .; *(.bss.lsub) *(.bss.pd) s8_hole_z = .; *(.hole) s8_hole_end = .; }\n" % SEL8_HOLE[0]
                          if RAM8OPT else "") +
        "  .sel 0x%08x : { sel8.o(.text) *(.text) *(.text.*) *(.rodata*) *(.data*) *(.sdata*) . = ALIGN(4); *(.dir) . = ALIGN(4); s8_img_end = .; }\n"
        "  .bss : { *(.sbss*) *(.bss*) *(COMMON) . = ALIGN(4); s8_bss_end = .; }\n"
        "  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }\n}\n" % SEL8_BASE)
    subprocess.check_call([GCC + "ld", "-T", "sel8.ld", "sel8.o", "sel8inf.o", "sel8infa.o", "-o", "sel8.elf"], cwd=OBJ)
    subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", ".sel", "sel8.elf", "sel8.bin"], cwd=OBJ)
    sym = nm(GCC, "sel8.elf", OBJ)
    img = open(os.path.join(OBJ, "sel8.bin"), "rb").read()
    # sel8.c fills s8's state for COMMON.SN8 by word offsets (S8STW): check them against s8.h
    open(os.path.join(OBJ, "s8off.c"), "w").write(
        "typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;\n#include \"s8.h\"\n"
        "#define O(f) __builtin_offsetof(struct s8st, f)\n"
        "char o_magic[O(magic) + 1], o_vspu[O(vspu) + 1], o_commsf[O(commsf) + 1], o_comn[O(comn) + 1], "
        "o_comsum[O(comsum) + 1], o_size[sizeof(struct s8st)];\n")
    cc(["-I", os.path.join(HERE, "s8"), "-c", "s8off.c", "-o", "s8off.o"])
    so = {q[3]: int(q[1], 16) for q in (l.split() for l in subprocess.check_output([GCC + "nm", "-S", "s8off.o"], cwd=OBJ).decode().splitlines()) if len(q) == 4}
    assert (so["o_magic"] - 1, so["o_vspu"] - 1, so["o_commsf"] - 1, so["o_comn"] - 1, so["o_comsum"] - 1, so["o_size"]) == \
        (0, 13 * 4, 71 * 4, 72 * 4, 73 * 4, 0x17ec), ("sel8.c S8STW offsets differ from s8.h", so)
    assert len(img) == sym["s8_img_end"] - SEL8_BASE and len(img) % 4 == 0
    if RAM8OPT:
        assert sym["s8_hole_z"] - sym["s8_hole"] == 1472 and sym["s8_hole_end"] <= SEL8_HOLE[1], ("sel8 hole", sym["s8_hole_z"], sym["s8_hole_end"])
    assert sym["s8_bss_end"] <= SEL8_TOP, "sel8 image + bss %#x > %#x" % (sym["s8_bss_end"], SEL8_TOP)
    assert struct.unpack_from("<2I", img, sym["sel8d"] - SEL8_BASE) == (0x44384c53, 0)
    return img, sym


SEL8_LL = 0x807fe000                                    # the late loader in upper RAM (free: below the game's stack,
                                                        # 0x807fee00-0x80800000; dual8.py's 8 MB branch copies it there)
SEL8_LL_SRC = 0x8014dd80                                # ... from the EXE's stub page (dual8.py LL_SRC, wiped with it)
SEL8_NSECT = 17                                         # sectors of the image on the disc; the last one lands on SEL8_ST and holds the
SEL8_SETS = 0x4f0                                       # words of the other R8 set (sel8.h SEL8_SETS), which the bss loop leaves alone
SEL8_LLMAG = 0x4c4c3853                                 # 'S8LL': the loader's data (image msf, bytes) follows
RD_AT, FTAB_AT, ASYNC_AT, SPARE_IDX = 0x80024800, 0x800255e4, 0x8007b718, 0x1ab


def sel8_ll(img_len, sym, rdw):
    """docs/LOADTIME.md 15 (the 2 MB boot of l15): the sel8 image is not in the EXE.  On 8 MB, dual8.py's DUAL stub copies
    this loader to SEL8_LL and points RD (the game's file loader) at it.  At the game's first RD call it puts RD's two
    words back, reads the image with RD itself (the spare file-table entry, synchronously) to SEL8_BASE, zeroes the bss
    and the state, calls sel8_boot() (its hooks), flushes the caches and goes on with the game's own RD call.
    rdw = RD's two stock words.  -> bytes (the image's msf / size words after the 'S8LL' marker: add_module)"""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from mipsasm import Asm
    a = Asm(SEL8_LL)
    def li(r, v): a.lui(r, v >> 16 & 0xFFFF); a.ori(r, r, v & 0xFFFF)
    def flush(): a.addiu("$t2", "$zero", 0xa0); a.jalr("$t2"); a.addiu("$t1", "$zero", 0x44)
    a.addiu("$sp", "$sp", -56)
    for k, r in enumerate(("$ra", "$a0", "$a1", "$s0", "$s1")): a.sw(r, 16 + 4 * k, "$sp")
    li("$t0", RD_AT); li("$t1", rdw[0]); a.sw("$t1", 0, "$t0"); li("$t1", rdw[1]); a.sw("$t1", 4, "$t0")
    flush()
    li("$s0", FTAB_AT + 8 * SPARE_IDX)                 # the spare entry -> the image (saved, put back after)
    a.lw("$t0", 0, "$s0"); a.nop(); a.sw("$t0", 36, "$sp")
    a.lw("$t0", 4, "$s0"); a.nop(); a.sw("$t0", 40, "$sp")
    li("$t1", 0); a.label("dat_ref")                   # (la t1, data: patched below)
    a.lw("$t0", 4, "$t1"); a.nop(); a.sw("$t0", 0, "$s0")
    a.lw("$t0", 8, "$t1"); a.nop(); a.sw("$t0", 4, "$s0")
    li("$s1", ASYNC_AT)                                # synchronous read (async / busy words saved, 0)
    a.lw("$t0", 0, "$s1"); a.nop(); a.sw("$t0", 44, "$sp"); a.sw("$zero", 0, "$s1")
    a.addiu("$a0", "$zero", SPARE_IDX); li("$a1", SEL8_BASE); a.jal(RD_AT); a.nop()
    a.lw("$t0", 44, "$sp"); a.nop(); a.sw("$t0", 0, "$s1")
    a.lw("$t0", 36, "$sp"); a.nop(); a.sw("$t0", 0, "$s0")
    a.lw("$t0", 40, "$sp"); a.nop(); a.sw("$t0", 4, "$s0")
    li("$t0", sym["sel8d"]); a.lw("$t1", 0, "$t0"); li("$t2", 0x44384c53); a.bne("$t1", "$t2", "skip"); a.nop()
    li("$t0", SEL8_BASE + img_len); li("$t1", SEL8_ST + SEL8_SETS)
    a.label("z"); a.sw("$zero", 0, "$t0"); a.addiu("$t0", "$t0", 4); a.bne("$t0", "$t1", "z"); a.nop()
    flush()
    a.jal(sym["sel8_boot"]); a.nop()
    flush()                                            # (the hooks: code the game may have run already)
    a.label("skip")
    for k, r in enumerate(("$ra", "$a0", "$a1", "$s0", "$s1")): a.lw(r, 16 + 4 * k, "$sp")
    a.nop()
    a.j(RD_AT); a.addiu("$sp", "$sp", 56)
    a.label("data"); a.word(SEL8_LLMAG); a.word(0); a.word(0)
    L = a.labels()
    code = bytearray(a.assemble())
    o = (L["dat_ref"] - SEL8_LL) - 8                   # the li t1, 0 before dat_ref
    struct.pack_into("<2I", code, o, 0x3C090000 | L["data"] >> 16, 0x35290000 | L["data"] & 0xFFFF)
    assert SEL8_LL_SRC + len(code) <= 0x8014e000 and SEL8_LL + len(code) <= 0x807fee00
    print("ap8: sel8 late loader %d B (EXE %#x -> %#x), image %d B (+ bss to %#x)" % (len(code), SEL8_LL_SRC, SEL8_LL,
          img_len, sym["s8_bss_end"]))
    return bytes(code)


SEL8_IMG = None                                         # parts(): (image bytes, symbols); add_module puts it on the disc
SEL8_C8, SEL8_R8F = None, None                         # add_blocks / add_module: the c8d / r8d.f words (sel8d copies)
SEL8_C8O = None                                         # add_blocks: the c8o words (TAG OFF's R8 files)
SEL8_STG = None                                         # add_module: [(stock msf, copy msf)] of the stage files
SEL8_COM = None                                         # add_module: COMMON.SN8 (msf word, LBA, bytes) for sel8d


def sel8_dir(mus_lba, mus_nsect, mus_nsamp):
    """sel8d words (sel8.h struct sel8dir): music stream, the stock XA track's sectors (head parking), onset delay,
    lead blocks, volume factor, stream samples per vblank (q8), flags (bit 0 music, 1 park)"""
    sys.path.insert(0, HERE)
    import xamus
    spv = 44100.0 * 0xdb7 / 0x1000 / (44100.0 / 737.23)  # stream samples per vblank (SwanStation: 737.23 SPU ticks / vblank)
    flags = int(os.environ.get("SEL8_FLAGS", "0x2d"), 0)  # bit 0 music, 1 park (off: the stage copies), 2 picks,
                                                           # 3 hovered characters, 5 COMMON.SN8 at the menus
    c8 = sel8_words(SEL8_C8, SEL8_R8F and SEL8_R8F[::2])
    stg = sum((list(x) for x in (SEL8_STG or [])), []) + [0] * (20 - 2 * len(SEL8_STG or []))
    assert len(c8) == 0x17 * 8 and len(stg) == 20
    return struct.pack("<16I", 0x44384c53, 1, mus_lba, mus_nsect, mus_nsamp, xamus.TRACK["lba0"], xamus.TRACK["lba1"],
                       int(os.environ.get("SEL8_DELAY", "15")), 0, int(os.environ.get("SEL8_VOL", "61868")),
                       int(round(spv * 256)), flags, int(os.environ.get("SEL8_INF", "0x100000"), 0),
                       int(os.environ.get("SEL8_DWELL", "30")), int(os.environ.get("SEL8_LINE", "140")),
                       int(os.environ.get("SEL8_STALL", "4"))) + struct.pack("<%dI" % (len(c8) + 20), *(c8 + stg)) +         struct.pack("<6I", int(os.environ.get("SEL8_VSLINE", "190"), 0), int(os.environ.get("SEL8_DLINE", "175"), 0),
                    int(os.environ.get("SEL8_DFLAGS", "1" if DEFER8 else "0"), 0), *(SEL8_COM or (0, 0, 0)))


def sel8_words(c8, msfs):
    """rc.c's words with the block's sectors in the top byte of its MSF and the R8 file's own MSF in their place"""
    out = [0] * (0x17 * 8)
    for c in range(1, 0x17 if c8 else 0):
        w = c8[8 * c:8 * c + 8]
        assert w[0] < 1 << 24 and w[1] < 256, ("block", c, w)
        out[8 * c:8 * c + 8] = [w[0] | w[1] << 24, msfs[c]] + w[2:]
    return out


RC8 = False                                             # --rcache (main sets it)
DEFER8 = False                                          # --defer8: partners' R8 records after the load (docs/LOADTIME.md 15)
R8HEAD_KEY = 0xC8000048                                 # block item key of an R8 head (no disc MSF has the top bits; | c << 8)
MENUONLY = "menuonly" in os.environ.get("FR8_DBG", "").split(",")   # (bisect) boot stub + 8 MB menu only, no frames module
SPEED8 = False                                          # --frames8-speed (main sets it)
ASCUT8 = False                                          # --frames8-ascut (main sets it)
FR8 = None                                              # --frames8: {char: PLxx.R8 bytes} (main sets them)
FR8S = None                                             # .. and --solo-frames: the files of TAG OFF (solo_files)
R8LO, R8HI = 0x80220000, 0x80600000                     # ap8r.c arena range 0 (range 1 0x80740000-0x807d0000)


def r8_files(arcade, out=None):
    """arcade frames (--frames8): tools/ap/build8.py run on the user's arcade set + the stock disc at build time;
    cached in work/ap8fr/cache_<key> (key = builder sources + the inputs' sizes / times).  --frames8-dir=DIR: `out`, the
    folder build8.py has already written (tools/recipe20.py runs it as a step).  -> {char: PLxx.R8 bytes}"""
    import hashlib, json
    sys.path.insert(0, os.path.join(GAME, "tools", "ap"))
    import build8
    disc = os.path.join(GAME, "disc", "mvc.bin")
    h = hashlib.sha1()
    keeps = [os.path.join(os.path.dirname(build8.__file__), "keep8.json")]
    if SPEED8: keeps.append(os.path.join(os.path.dirname(build8.__file__), "keep8_speed.json"))
    for f in [build8.__file__, build8.aplib.__file__, build8.dsp.__file__] + keeps:
        h.update(open(f, "rb").read())
    for f in arcade + [disc]:
        st = os.stat(f); h.update(("%s %d %d" % (os.path.basename(f), st.st_size, int(st.st_mtime))).encode())
    h.update(os.environ.get("FR8_STOCKCH", "").encode())   # (bisect) mains built without restored animations
    given = out; out = out or os.path.join(GAME, "work", "ap8fr", "cache_" + h.hexdigest()[:16])
    man = os.path.join(out, "manifest.json")
    if given: assert os.path.exists(man), "--frames8-dir: %s is not finished" % given
    if not os.path.exists(man):
        env = dict(os.environ, FR8_KEEP=keeps[1]) if SPEED8 else {k: v for k, v in os.environ.items() if k != "FR8_KEEP"}
        subprocess.check_call([sys.executable, build8.__file__, "--arcade"] + arcade + ["--disc", disc, "--out", out + ".tmp"], env=env)
        if os.path.exists(out): import shutil; shutil.rmtree(out)
        os.rename(out + ".tmp", out)
    m = json.load(open(man))
    fs = {}
    for c in range(1, 0x17):
        e = m["chars"].get("%02X" % c, {})
        assert "error" not in e and e, ("arcade frames: character %02X not built" % c, e)
        fs[c] = open(os.path.join(out, "PL%02X.R8" % c), "rb").read()
        assert hashlib.sha1(fs[c]).hexdigest() == e["sha1"]["r8"]
    for x in range(0x16):                            # special partners (DAxx.R8, key 0x100 + id)
        e = m.get("assists", {}).get("%02X" % x)
        assert e, "arcade frames: assist %02X not built" % x
        fs[0x100 + x] = open(os.path.join(out, "DA%02X.R8" % x), "rb").read()
        assert hashlib.sha1(fs[0x100 + x]).hexdigest() == e["sha1"]
        if ASCUT8:                                   # --frames8-ascut: keep the 2 MB --ascut assist frame cuts on 8 MB
            sys.path.insert(0, os.path.join(GAME, "tools", "assist")); import ascut          # (speed = 1.0 8 MB)
            r = bytearray(fs[0x100 + x]); w = struct.unpack_from("<16I", r, 0)
            for f, o, old, new in json.load(open(os.path.join(ascut.OUT, "ascut.json")))["DA%02X" % x]:
                t = w[4] + 4 * f
                assert f < w[6] and struct.unpack_from("<H", r, t)[0] == old, ("ascut", x, f)
                struct.pack_into("<H", r, t, new)
            struct.pack_into("<I", r, 48, 1)        # word 12 = 1: assist table carries the --ascut words (audit8.py)
            fs[0x100 + x] = bytes(r)
    big = sorted(r2k(len(f)) for c, f in fs.items() if c < 0x100)[-4:] + sorted(r2k(len(f)) for c, f in fs.items() if c >= 0x100)[-2:]
    assert sum(big) <= R8HI - R8LO, "arcade frames: the four largest characters + two largest assists do not fit arena range 0"
    print("ap8: frames8 %s: %d R8 files, %d B, four largest %d B of %d (restored records %d)" % (
        os.path.basename(out), len(fs), sum(len(f) for f in fs.values()), sum(big), R8HI - R8LO,
        sum(struct.unpack_from("<I", f, 44)[0] for f in fs.values())))
    print("ap8: frames8 assists restored records %s" % {"%02X" % (c - 0x100): struct.unpack_from("<I", f, 44)[0] for c, f in fs.items() if c >= 0x100 and struct.unpack_from("<I", f, 44)[0]})
    return fs


def solo_files(folder):
    """TAG OFF: the complete frame sets (tools/ap/full8.py) with every tile as a fast record (common/dsp/fxrec.py)"""
    sys.path.insert(0, os.path.join(ROOT, "common", "dsp"))
    import fxrec, hashlib
    from pepa.engines.capcom_dsp import dsp
    cache = os.path.join(GAME, "work", "ap8fr", "solo")
    os.makedirs(cache, exist_ok=True)
    out = {}
    for c in range(1, 0x17):
        with open(os.path.join(folder, "PL%02X.R8" % c), "rb") as f: raw = f.read()
        path = os.path.join(cache, hashlib.sha1(raw + fxrec.routine()).hexdigest() + ".r8")
        if not os.path.isfile(path):
            w = struct.unpack_from("<16I", raw)
            assert w[0] == 0x31463852 and w[1] == c and w[3] + w[2] == len(raw), ("solo file", c)
            x = dsp.DSP(raw[w[3]:]); x.decode_all()
            new = fxrec.only(x)
            with open(path + ".tmp", "wb") as f: f.write(struct.pack("<16I", *w[:2], len(new), *w[3:]) + raw[64:w[3]] + new)
            os.replace(path + ".tmp", path)
        with open(path, "rb") as f: out[c] = f.read()
    big = max(len(f) for f in out.values())
    print("ap8: TAG OFF: %d R8 files as records, %d B, largest %d B (restored records %d)" % (
        len(out), sum(map(len, out.values())), big, sum(struct.unpack_from("<I", f, 44)[0] for f in out.values())))
    return out


def sn8_files(arcade):
    """{bank index: .SN8 bytes} in sndbank.bank_names() order (tools/snd/sn8build.py); arcade = [zip paths] or None"""
    import sn8build
    fs = sn8build.all_files(arcade)
    return [fs[n] for n in sn8build.S.bank_names()]


def zr8(raw):
    """raw DEFLATE of an R8 file + the bytes its record must reserve for the in-place decode (rc.c rc_fetch: the
    deflated sectors sit at the END of the reserve and decode forward from its start).  The CD delivers whole sectors;
    after input sector k has arrived the decoder may have written everything zlib outputs for sectors 0..k, while it
    may still read from sector k on: so out(k) + 256 <= reserve - zsect + 2048 * k for every k."""
    import zlib
    co = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
    z = co.compress(raw) + co.flush()
    do = zlib.decompressobj(-15)
    out, need = 0, 0
    zs = r2k(len(z))
    for k in range(0, len(z), 2048):
        out += len(do.decompress(z[k:k + 2048]))
        need = max(need, out + 256 - k + zs)
    out += len(do.flush())
    assert out == len(raw) and zlib.decompress(z, -15) == raw
    return z, max(r2k(len(raw)), r2k(need))


def add_blocks(name, mod, img, end, total, tail, sn8lba):
    """--rcache: per character 01-16 one block at the end of the image, [header][code item a0 | set st | .SN8] and
    then its PLxx.R8 deflated (rc.c).  The items' sectors are copied from the built image (a0 / st: the 8 MB loader's
    own items, NAME.items.json; .SN8: the bank file s8 reads for that character, Mega Man's variants excluded); keys =
    their MSF.  c8d (module) = {msf, sectors} of block, {msf, bytes} of the deflated R8, raw size, reserve."""
    import json, mktag
    items = {nm_: (l, n_) for l, n_, nm_ in json.load(open(os.path.join(mktag.BUILD, name + ".items.json")))}
    o = build_blob8.msym["c8d"] - MOD
    assert struct.unpack_from("<2I", mod, o) == (0x44423843, 0)
    lba = end + total
    ents, zs, rs = [0] * 8, 0, 0
    solo, zso = [0] * 8, 0
    def word(b): return struct.unpack("<I", mktag.msf(b))[0]
    def deflated(raw, bl, blk):                         # the file at lba -> its words
        nonlocal lba
        z, resv = zr8(raw); zl = lba
        tail.append((zl, z)); lba += r2k(len(z)) // 2048
        zp = z + bytes(r2k(len(z)) - len(z))           # rc.c in_more: a sentinel no sector of this file ends with
        ends = {struct.unpack_from("<I", zp, k + 2044)[0] for k in range(0, len(zp), 2048)}
        sent = 0x5a5aa5a5
        while sent in ends: sent += 1
        return [word(bl), len(blk) // 2048, word(zl), len(z), len(raw), resv, sent,
                sum(struct.unpack("<%dI" % (-(-len(raw) // 4)), raw + bytes(-len(raw) % 4))) & 0xFFFFFFFF]
    def _rd(l):
        img.f.seek(l * 2352 + 24); return img.f.read(2048)
    for c in range(1, 0x17):
        its = []
        for key in ("a0/%d" % c, "st/%d" % c):
            l, k = items[key]; its.append((l, k * 2048))
        its = [(l, n_, b"".join(_rd(l + i) for i in range(n_ // 2048))) for l, n_ in its]
        if c != 0x10:                                   # .SN8 bank of character c (snd.c bix: c < 0x10 -> c, else c - 1);
            l, f = sn8lba[c if c < 0x10 else c - 1]     # its bytes from the build (not written to the image yet)
            its.append((l, r2k(len(f)), f + bytes(r2k(len(f)) - len(f))))
        if DEFER8:                                      # item 3: the R8's head, raw (docs/LOADTIME.md 15): header, record
            R = struct.unpack_from("<10I", FR8[c], 0)     # patches, frame table, the sprite file's header - what the
            h = r2k(max(R[3] + 0x20, R[4] + 4 * R[6], R[9] + 8 * R[8]))   # module needs at load when the rest of a
            assert h <= 0x4000, (c, h)                    # partner's record comes later (key: R8HEAD_KEY | c << 8)
            its += [(None, h, FR8[c][:h])]
        hdr = [0x31423843, c, len(its)]
        data, off = b"", 2048
        for l, nbytes, d in its:
            assert len(d) == nbytes
            hdr += [struct.unpack("<I", mktag.msf(l))[0] if l is not None else R8HEAD_KEY | c << 8, nbytes, off]
            data += d; off += nbytes
        blk = struct.pack("<%dI" % len(hdr), *hdr); blk += bytes(2048 - len(blk)) + data
        bl = lba; tail.append((bl, blk)); lba += len(blk) // 2048
        ents += deflated(FR8[c], bl, blk)
        zs += ents[-5]; rs += r2k(len(FR8[c]))
        if FR8S:                                        # TAG OFF's file: behind the other one, a short way from the block
            solo += deflated(FR8S[c], bl, blk); zso += solo[-5]
    if DEFER8:                                          # --defer8: each R8 again as LZ4 (lz4w.py), read and decoded in the
        import hashlib, lz4w                            # fight intro (DEFLATE decodes too slowly in its idle time)
        cd = os.path.join(GAME, "work", "ap8fr", "lz4")
        os.makedirs(cd, exist_ok=True)
        l4 = []
        for c in range(1, 0x17):
            raw = FR8[c]
            cp = os.path.join(cd, hashlib.sha1(raw).hexdigest() + ".lz4")
            if os.path.isfile(cp): z = open(cp, "rb").read()
            else:
                z = lz4w.compress(raw)
                assert lz4w.decompress(z, len(raw)) == raw
                open(cp, "wb").write(z)
            zp = z + bytes(r2k(len(z)) - len(z))
            ends = {struct.unpack_from("<I", zp, k + 2044)[0] for k in range(0, len(zp), 2048)}
            sent = 0x5a5aa5a5
            while sent in ends: sent += 1
            resv = r2k(max(r2k(len(raw)), lz4w.inplace_reserve(z, len(raw)) - len(z) + len(zp)))
            l4 += [lba, len(zp) // 2048, len(z), resv, sent]
            tail.append((lba, zp)); lba += len(zp) // 2048
        o4 = build_blob8.msym["l4d"] - MOD
        assert struct.unpack_from("<2I", mod, o4) == (0x44344c38, 0)
        struct.pack_into("<2I%dI" % len(l4), mod, o4, 0x44344c38, 1, *l4)
        print("ap8: defer8: 22 LZ4 R8 streams, %d sectors (%.3f of the raw R8)" % (sum(l4[1::5]), sum(l4[2::5]) / rs))
    struct.pack_into("<2I%dI" % len(ents), mod, o, 0x44423843, 1, *ents)
    global SEL8_C8, SEL8_C8O
    SEL8_C8 = list(ents)
    if FR8S:
        o = build_blob8.msym["c8o"] - MOD
        assert struct.unpack_from("<2I", mod, o) == (0x4f423843, 0)
        struct.pack_into("<2I%dI" % len(solo), mod, o, 0x4f423843, 1, *solo)
        o = build_blob8.msym["r8o"] - MOD
        assert struct.unpack_from("<2I", mod, o) == (0x4f523852, 0)
        struct.pack_into("<2I46I", mod, o, 0x4f523852, 1, *(w for c in range(0x17) for w in (solo[8 * c + 2], solo[8 * c + 4])))
        SEL8_C8O = list(solo)
        print("ap8: TAG OFF: R8 deflated %d of %d B" % (zso, sum(map(len, FR8S.values()))))
    print("ap8: rcache: 22 character blocks, %d sectors; R8 deflated %d of %d B (%.2f)" % (lba - end - total, zs, rs, zs / rs))
    return lba - end


def add_module(name, blob, sym, sn8=None):
    """module (+ the .SN8 files) after the end of the built image; tl8_dir in the blob on the disc (its word 2 keeps the
    sum at 0); the module's s8d directory points at the .SN8 files"""
    import mktag
    mod = bytearray(build_blob8.mod)
    out = os.path.join(mktag.BUILD, name + ".bin")
    end = os.path.getsize(out) // 2352
    img = mktag.Img(out)
    n = r2k(len(mod)) // 2048
    tail = []
    sn8lba = []
    if SEL8:                                            # sel8: the stage files (FTAB 0-9) again, first of the 8 MB items:
        global SEL8_STG                                 # the confirm's stage read then seeks 10-20 k sectors from the
        SEL8_STG = []                                   # select's reads, as far as from the stock XA stream (its timing)
        L = mktag.lba_map()
        lba = end + n
        for k in range(10):
            sl, ssz = mktag.STAGEZ_AT[k] if mktag.STAGEZ_AT else L["BG%02d.ARC" % k]
            data = bytearray()
            for i in range((ssz + 2047) // 2048):
                img.f.seek((sl + i) * 2352 + 24); data += img.f.read(2048)
            tail.append((lba, bytes(data)))
            SEL8_STG.append((struct.unpack("<I", mktag.msf(sl))[0], struct.unpack("<I", mktag.msf(lba))[0]))
            lba += len(data) // 2048
        n0 = lba - end - n
    else:
        n0 = 0
    if sn8:
        o = build_blob8.msym["s8d"] - MOD
        assert struct.unpack_from("<2I", mod, o) == (0x44384e53, 0)
        lba = end + n + n0
        ents = []
        sn8lba = []
        for k, f in enumerate(sn8):
            assert len(f) <= (0x60000 if k == 0 else 0x38000), ("SN8 file too big for its upper RAM area", k, len(f))
            samp = struct.unpack_from("<I", f, 16)[0]
            ents.append(struct.unpack("<I", mktag.msf(lba))[0]); ents += [len(f), samp]
            tail.append((lba, f)); sn8lba.append((lba, f)); lba += r2k(len(f)) // 2048
        struct.pack_into("<2I%dI" % len(ents), mod, o, 0x44384e53, 1, *ents)
        global SEL8_COM
        SEL8_COM = (ents[0], sn8lba[0][0], ents[1])
        print("ap8: %d .SN8 files, %d sectors (COMMON %d B, largest bank %d B)" % (len(sn8), lba - end - n - n0, len(sn8[0]), max(len(f) for f in sn8[1:])))
        total = lba - end
    else:
        total = n + n0
    if FR8 and not MENUONLY:
        o = build_blob8.msym["r8d"] - MOD
        assert struct.unpack_from("<2I", mod, o) == (0x52443852, 0)
        lba = end + total
        ents = [0, 0]
        for c in list(range(1, 0x17)) + [0x100 + x for x in range(0x16)]:    # r8dir: f[0x17] (f[0] unused), a[0x16]
            f = FR8[c]
            ents += [struct.unpack("<I", mktag.msf(lba))[0], len(f)]
            tail.append((lba, f)); lba += r2k(len(f)) // 2048
        struct.pack_into("<2I%dI" % len(ents), mod, o, 0x52443852, 1, *ents)
        global SEL8_R8F
        SEL8_R8F = list(ents[:0x17 * 2])
        print("ap8: %d .R8 files, %d sectors" % (len(FR8), lba - end - total))
        total = lba - end
    if RC8 and FR8 and not MENUONLY:                    # rc.c c8d: the per-character blocks (docs/LOADTIME.md 13)
        total = add_blocks(name, mod, img, end, total, tail, sn8lba)
    if SEL8:                                            # sel8: the select BGM as an SPU-ADPCM stream (xamus.py)
        sys.path.insert(0, HERE)
        import xamus
        mus, nsamp = xamus.build(mktag.SRC_BIN)
        ml = end + total
        tail.append((ml, mus)); total += len(mus) // 2048

        im, isym = SEL8_IMG
        d = sel8_dir(ml, len(mus) // 2048, nsamp)
        im = bytearray(im)
        o = isym["sel8d"] - SEL8_BASE
        assert im[o:o + 8] == struct.pack("<2I", 0x44384c53, 0), "sel8d not in the image"
        im[o:o + len(d)] = d
        n_im = (SEL8_NSECT - 1) * 2048
        assert len(im) <= n_im and SEL8_BASE + n_im == SEL8_ST
        other = sel8_words(SEL8_C8O, SEL8_C8O[2::8]) if SEL8_C8O else sel8_words(SEL8_C8, SEL8_R8F and SEL8_R8F[::2])
        other = struct.pack("<155I", 0, *(w for c in range(1, 0x17) for w in other[8 * c + 1:8 * c + 8]))
        assert SEL8_SETS + len(other) <= SEL8_STSZ
        last = bytes(SEL8_SETS) + other
        il = end + total
        tail.append((il, bytes(im) + bytes(n_im - len(im)) + last + bytes(2048 - len(last)))); total += SEL8_NSECT
        el, _ = mktag.lba_map()["SLUS_010.59"]          # the loader's data words (EXE): the image's msf, bytes
        sec = bytearray(img.rbytes(el, 0, r2k(0x8014e000 - 0x80010000 + 0x800)))
        q = sec.find(struct.pack("<I", SEL8_LLMAG), SEL8_LL_SRC - 0x80010000 + 0x800)
        assert q > 0 and q % 4 == 0 and sec[q + 4:q + 12] == bytes(8), "sel8 late loader not in the EXE"
        struct.pack_into("<2I", sec, q + 4, struct.unpack("<I", mktag.msf(il))[0], SEL8_NSECT * 2048)
        img.wsectors(el + q // 2048, bytes(sec[q // 2048 * 2048:q // 2048 * 2048 + 2048]))
        print("ap8: sel8: select BGM stream %d sectors at LBA %d (%d samples), image %d B at LBA %d" % (
            len(mus) // 2048, ml, nsamp, len(im), il))
    mod = bytes(mod)
    img.extend(end, total + 150)
    img.wsectors(end, mod + bytes(n * 2048 - len(mod)))
    for lba, f in tail: img.wsectors(lba, f)
    d8 = sym["tl8_dir"] - mktag.ARENA
    b = bytearray(blob)
    assert b[d8:d8 + 12] == bytes(12) and len(b) % 4 == 0
    assert sum(struct.unpack("<%dI" % (len(b) // 4), b)) & 0xFFFFFFFF == 0, "blob sum"
    struct.pack_into("<3I", b, d8, struct.unpack("<I", mktag.msf(end))[0], len(mod), 0)
    struct.pack_into("<I", b, d8 + 8, -sum(struct.unpack("<%dI" % (len(b) // 4), b)) & 0xFFFFFFFF)
    img.wsectors(mktag.lba_map()["DMY1.DAT"][0], bytes(b) + bytes(-len(b) % 2048))
    img.fix()
    print("ap8: module %d B at LBA %d" % (len(mod), end))


def main(argv):
    name = next((a for a in argv[1:] if not a.startswith("--")), None)
    assert name and name.startswith(("mvc_ap8", "mvc_8")), "build names: mvc_ap8* / mvc_8*"
    assert not any(a.startswith("--force") or a == "--stockmeter" for a in argv), "test-team builds: use mktag.py"
    chd = "--chd" in argv
    arcade = []
    if "--arcade" in argv:                              # the user's mvsc.zip (sound ROMs): arcade voices in the .SN8 files
        arcade = [argv[argv.index("--arcade") + 1]]
        argv = [a for i, a in enumerate(argv) if a != "--arcade" and argv[i - 1] != "--arcade"]
    global FR8
    global ASCUT8
    global SPEED8
    ASCUT8 = "--frames8-ascut" in argv
    SPEED8 = "--frames8-speed" in argv
    fr8 = "--frames8" in argv or ASCUT8 or SPEED8                          # arcade animation frames (tools/ap/build8.py from the arcade set)
    global RC8
    RC8 = "--rcache" in argv                            # per-match file cache (rc.c, docs/LOADTIME.md 13)
    global SEL8
    SEL8 = "--sel8" in argv                             # select-screen engine (sel8.c, docs/LOADTIME.md 14)
    global RAM8OPT
    RAM8OPT = "--ram8opt" in argv                       # EX OPTIONS row 8MB MODE ON / OFF (sel8.c sel8_menu)
    assert not RAM8OPT or (SEL8 and fr8), "--ram8opt needs --sel8 --frames8"
    global DEFER8
    DEFER8 = "--defer8" in argv                         # partners' R8 records read in the fight intro (docs/LOADTIME.md 15)
    assert not DEFER8 or (SEL8 and RC8), "--defer8 needs --sel8 --rcache"
    nosn8 = "--nosn8" in argv                           # A/B: 8 MB without voice streaming (the 2 MB sound plan)
    fr8dir = next((a.split("=", 1)[1] for a in argv if a.startswith("--frames8-dir=")), None)
    args = [a for a in argv[1:] if a not in ("--chd", "--nosn8", "--frames8", "--frames8-ascut", "--frames8-speed", "--rcache", "--sel8", "--defer8", "--ram8opt")
            and not a.startswith("--frames8-dir=")]
    if fr8:
        assert arcade, "--frames8 needs --arcade (the user's mvsc.zip)"
        FR8 = r8_files(arcade, fr8dir)
        global FR8S
        solo = next((a.split("=", 1)[1] for a in argv if a.startswith("--solo-frames=")), None)
        FR8S = solo_files(solo) if solo and RC8 and SEL8 else None
    sys.argv = [argv[0]] + args                         # mktag.py reads its options at import
    sys.path.insert(0, TL); sys.path.insert(0, os.path.join(ROOT, "tools"))
    import hackver; hackver.check(args)
    sys.path.pop(0)
    import mktag
    if "--ach" in args and "--logo" in args and "--introopt" in args:   # 8 MB: INTRO default STOCK (boot stub)
        sys.path.insert(0, os.path.join(GAME, "tools", "ach", "core")); import mvcore   # --ach: rc4 core (mktag's import)
        cs0, parts0 = mvcore.achbuild.copy_stub_spans, mvcore.parts
        prev = []
        def cs(at, segs, hooks, prev_pc0, gd=None):
            prev.append(prev_pc0)
            return cs0(at, segs, hooks, BOOT8, gd)
        def parts(*a, **k):
            r = parts0(*a, **k)
            nxt = prev[0]
            bc = boot8_fr(nxt, args) if FR8 else boot8_code(nxt)
            assert len(prev) == 1 and a[0](BOOT8, len(bc)) == bytes(len(bc)), "boot stub area not zero"
            r["exe"].append((BOOT8, bc))
            if SEL8:                                    # the select engine: its late loader in the stub page (dual8.py
                global SEL8_IMG                         # copies it to upper RAM on 8 MB); the image goes on the disc
                img, ssym = build_sel8(a[0])
                SEL8_IMG = (img, ssym)
                rdw = struct.unpack("<2I", a[0](RD_AT, 8))
                ll = sel8_ll(len(img), ssym, rdw)
                assert a[0](SEL8_LL_SRC, len(ll)) == bytes(len(ll)), "sel8 loader area not zero"
                r["exe"].append((SEL8_LL_SRC, ll))
            print("ap8: boot stub %#x (INTRO STOCK on 8 MB) -> %#x" % (BOOT8, prev[0]))
            return r
        mvcore.achbuild.copy_stub_spans, mvcore.parts = cs, parts
    with lock():
        orig = mktag.build_blob
        mktag.build_blob = lambda: build_blob8(orig)
        patches, blob, sym = mktag.main([argv[0]] + args)
        sn8 = None if nosn8 else sn8_files(arcade or None)
        add_module(name, blob, sym, sn8)
    if chd:
        out = os.path.join(mktag.BUILD, name)
        subprocess.check_call([mktag.toolenv.chdman(), "createcd", "-i", out + ".cue", "-o", out + ".chd", "-f"],
                              stdout=subprocess.DEVNULL)
        print("chd:", out + ".chd")


if __name__ == "__main__":
    main(sys.argv)
