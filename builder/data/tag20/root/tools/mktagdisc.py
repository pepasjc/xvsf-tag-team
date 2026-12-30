"""Build the "four full characters" disc: build/<name>.bin/.cue (default name xvsf_tag22; --noflush = diagnosis build).

Sprite/effects variants on the disc (tools/tagload chooses per battle, model tools/tagpolicy.py):
     base     build/FASTDIR   (XVM1)  in place of the A/A0 originals      + build/EFFDEFAULT in place of A/A2/SP_EFF1.NSP
     strong   build/STRONGDIR (XVH1)                              \
     mid      build/MIDDIR    (XVM1, sustained-super tiles RLE)    \  in the DMY.DAT extent, located by
     fat      build/FATDIR    (XVM1, hot tiles RLE)                /  the directory sector
     stock effects file (RLE, from disc/files)                    /
  A character whose mid file is byte-identical to its base file is not stored twice: its mid entry
  is the in-place file.
Directory sector (also in DMY.DAT, read to 0x801fe004 once per battle): 19 x code file, 19 x strong,
19 x fat, 19 x mid, 1 x stock effects entries (BCD MSF + pad, u32 size) = 616 bytes, then the loader's
policy code (section .ram of tools/tagload, linked at 0x801fe26c).

Relocation table (u16 little endian, word index = offset/4 inside the overlay):
     PTR list ... 0xFFFF         32-bit pointers:   word += delta
     J list   ... 0xFFFF         j / jal:           target field += delta >> 2
     (HI, LO) pairs ... 0xFFFF   lui + lo16:        a = (hi<<16) + (s16)lo + delta; lo = a; hi = (a+0x8000)>>16

    python mktagdisc.py [name] [--breakfill] [--build] [--chd]
        --build      recompile tools/tagload (needs a MIPS toolchain, see tools/toolenv.py)
        --breakfill  test disc: the dead-code ranges are filled with break, loader NOT installed
        --logo       boot card before the game starts (tools/logopatch.py); changes the image; without --nospeed
                     also the second card (fan-patch notice, tools/card2patch.py)
        --ach        built-in achievements (tools/ach/xvach.py, docs/ACHIEVEMENTS.md); changes the image
        --vsmenu     with --ex: VERSUS CPU main-menu row below VERSUS (tools/mtap/mtmenu.h; replaces --mtap / --vscpu)
        --teamvs     (1.5) replaces --vsmenu: the row is TEAM VERSUS (common/mtap/mtteam.c, tools/mtap/mtteam.h; docs/TEAM_VERSUS.md)
        --achfix     with --ach: "Last One Standing" needs the 1st pick down (tools/ach/xvsf/set.py; 1.5)
        --infmeter   with --ex --ach: EX OPTIONS row INFINITE SUPER METER OFF / ON (default OFF; ON = the stock hidden
                     HYPER COMBO GAUGE FULL in battle: supers spend, the meter refills; achievements never unlock;
                     tools/ach/xvsf/port.c ACH_INFMETER)
        --noskip     no START skip of the end of a match (tools/skippatch.py; default on in the 1.3 US
                     configuration, never with --nospeed / --nosound)
        --noarcbal   no ARCADE BALANCE option line (tools/arcbalpatch.py, docs/BALANCE.md; default on with the START skip)
        --apodlg     1.4 final: Apocalypse pre-fight dialogue (JP arcade) with our own English text (tools/apodlg.py;
                     loader built with -DAPODLG in tools/tagload/apo; PL08 code + text, 19 tile files in DMY.DAT)
        --nofskip    1.4 final: no FRAME SKIP row (EX OPTIONS page + battle pause menu), option forced OFF (= stock)
        --nosmeter   1.4 final (with --nofskip): no SPEED METER row; battle pause menu stock (test builds keep it)
        --perfect    1.4 final: PERFECT needs the whole team undamaged like the arcade (0x8003b780 bnez -> nop)
        --trsync     1.4 (with --ex): fix of a stock bug - START on the attract demo's SCORE / VS RANKING screen could garble the
                     screen (the attract -> title transition cleared the draw buffers without waiting for the GPU)
        --rdfix      1.4 (with --ex, issue #15): fix of a stock bug - a Raging Demon that ends the match left its voice in SPU
                     noise mode; the bank loader's silence wait (0x8004cb68) then never ended (NOW LOADING + noise).  The wait
                     now keys off noise voices and clears NON first (tools/expatch.py RDFIX).
        --voldef     1.4 (issue #5): power-on OPTION defaults BGM VOLUME 3 / S.E. VOLUME 5 (stock 4 / 4; scale 0-8 stars).
                     Boot init 0x800f00a0-0x800f00b8 only; a memory card save still loads the player's own values.
        --txtcap / --glowfix / --bisonfx   1.5 fixes of GitHub #11 / #10 / #24 (tools/x15patch.py, work/x15/NOTES.md)
        --random     1.5 (with --teamvs / --vsmenu): VERSUS stage select RANDOM entry ("?" picture, every fight rolls a stage) and
                     the hold-START character roulette (tools/rndsel.py, docs/RANDOM_SELECT.md); env RNDTRAP=1 = the
                     write-trap test disc (stage name slot 11 poisoned)
        --satpal     test candidate (with --teamvs / --vsmenu): the Sega Saturn extra colours, SELECT + HP / HK on the select
                     (tools/satpal.py, tools/satpal_cols.py, docs/SATPAL.md)
        --voxoff     1.5 load time (needs --rdfix): the bank loader's silence wait (0x8004cb18) finds silence at once - released
                     voices get the fastest release before battle loads (tools/snd/snddir.c). Keep --rdfix at the
                     shared wait for other loads (#33).
        --skipblack  1.5 fix of GitHub #7: the SHORT CUT quick path blacks out the loading screen (tools/skip/xvskip.c QBLACK)
        --dq         1.5 speed engine stage 1: deferred pre-decode (tools/speed15/s15.py, docs/SPEED_ENGINE.md section 4);
                     needs --ex (EX OPTIONS' idle callback); applied last.  Env POPS_FORCE=1 (the POPS_FORCE twin of --ach)
                     also builds its PS2 POPS path (never queue: the stock synchronous pre-decode) for the emulators
        --dsr1=f|d2|d|dlu   TEST images (1.5 + the DSR1 sprite codec, tools/codec13/xvdsr.py): a fourth sprite tier (DSR1
                     files, build/dsr<V>/ from `xvdsr.py tiers V`) + a DSR1 effects file; their decoder + global model are one
                     block read per battle when the team does not fit on XVM1 (tagload.c -DDSR, loader built in
                     tools/tagload/apodsr_<V>; two-sector directory).  The block ends 2 KB above LIMIT (xvdsr.BLOCK_END: its
                     last sector over the first directory sector, dead after the load), which makes dlu fit every team of
                     every stage (xvbench/xvsurvey.py: 0 on STRONG, incl. stage 0).  STRONG stays in the loader as the plan of a
                     team that would not fit (none).  Needs --apodlg (the 1.5 loader); without the flag the image is unchanged
        --tag-frames=DIR  part of the restored arcade animations in TAG battles (tools/tagframes.py; sets of tools/ap/afparts.py;
                     docs/SPRITE3.md).  Env TF_STEP=n: survey every nth team only (test builds)
        --title[=TEXT]  version line on the main menu (tools/titlepatch.py; default text "TAG HACK 1.3", "TAG HACK 1.0.1" with --nospeed, "TAG HACK 1.1" with --nosound); changes the image
"""
import hashlib, os, struct, subprocess, sys, json, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import reloc
from mkdisc import fix_sector, CHDMAN, BUILD
import region

DSRC = os.path.join(HERE, "tagload")                  # loader sources
D = os.path.join(HERE, region.TAGDIR)                 # loader build directory (US: the source directory itself)
import toolenv
GCC = toolenv.mips_prefix()
EXE_BASE, EXE_HDR = 0x80010000, 0x800
_jal = lambda t: 0x0C000000 | ((t >> 2) & 0x03FFFFFF)
FTABLE = region.A(0x8003d91c)
HOOK_AT, HOOK_ORIG = region.C(0x8002b1ac), _jal(region.F(0x80054fe4))       # jal pool init        -> glue      (US 0x0C0153F9)
EFFHOOK_AT, EFFHOOK_ORIG = region.C(0x8002b154), _jal(region.F(0x80054054))  # jal load set 0x26    -> effglue   (US 0x0C015015)
# section -> (address, end of the dead range it may use)
CHUNKS = {".chunke": (0x80015604, 0x800156a0), ".chunkf": (0x8001667c, 0x80016718), ".chunkd": (0x800168a4, 0x80016a54),
          ".chunkc": (0x80016bcc, 0x80016ce8), ".chunka": (0x800171c8, 0x80017350), ".dbg": (0x80017350, 0x80017360),
          ".chunkb": (0x800173b8, 0x800175d0), ".chunkg": (0x8008f4d0, 0x8008f558)}
BOSSHOOK_AT, BOSSHOOK_ORIG = region.C(0x8002b2d0), _jal(region.F(0x8002de3c))   # jal file read (extra boss file 0x10c) -> bossfin (US 0x0C00B78F)
if region.REGION != "us":                             # the same dead ranges, located in this region's executable
    CHUNKS = {k: (region.C(a), region.C(a) + (e - a)) for k, (a, e) in CHUNKS.items()}
LOADER_MACROS = dict(A_FTABLE=region.A(0x8003d91c), A_D130=region.A(0x8003d130), A_POOLSIZE=region.A(0x8004382c), A_IDS=region.A(0x800423b2),
                     A_INITTAB=region.A(0x8003d83c), A_LOADFILE=region.F(0x8002de3c), A_SPRLOAD=region.F(0x80053f78),
                     A_SETLOAD=region.F(0x80054054), A_POOLINIT=region.F(0x80054fe4))
RLEDIR = os.path.join(region.FILES, "A", "A0")              # stock RLE sprite files, read by the boss path
# 0x8008f4d0-0x8008f558 (break-tested free range; used by tag14/15) holds bossfin() since tag20.
DIR_MAGIC = 0x31445658                                # "XVD1" at byte 2040 of the directory sector, sum of words 0..509 at 2044
RESERVED = [(0x800146a8, 0x80015024)]                 # CdSearchFile (live)
FASTDIR, STRONGDIR, MIDDIR, FATDIR = "nspm", "nsph4", "nspm4", "nspfat2"   # base (in place), strong, mid, fat sprite files
# 1.1: strong tier = XVH1 + its most decoded tiles as stock RLE (work/speed/decode/strongrle.py 4); with --nospeed the
# 1.0.x strong files (build/nsp): decided when the build runs (the builder imports this module before setting argv)
_strongdir = lambda: "nsp" if "--nospeed" in sys.argv else STRONGDIR
EFFDEFAULT = "nspm_eff/SP_EFF1.NSP"                   # effects file in place of A/A2/SP_EFF1.NSP (XVM1)
EFFSTOCK = os.path.join(region.FILES, "A", "A2", "SP_EFF1.NSP")             # stock RLE effects file (DMY.DAT extent)
DIRADDR, DIRTABLES, RAMORG = 0x801fe004, (4 * 19 + 1) * 8, 0x801fe26c
POOL, LIMIT, LINKBASE = 19296, 0x801fe000, 0x800d1000


# ---- 1.1 continuous hot-tile tier (tools/speed/decode/hotfile.py): loader variant tools/tagload/hot (tagload.c -DHOT),
# in-place base files = build/nsphot/base, hot regions + hot directory sector in the DMY.DAT extent.  OFF by default (--hot to
# build it; no measured gain over the fat/mid tiers, and its resident code range is the upload worker's now).
HOTDIR = "nsphot"
HOT = False
_CONF0 = None


DIRSEC = 1                                            # sectors of a directory (2 with --dsr1)
DSRBLK = None                                         # --dsr1: xvdsr.block() of this build


def configure():
    """set the module globals for this build (the builder imports the module before it sets argv)"""
    global D, CHUNKS, DIRTABLES, RAMORG, FASTDIR, HOT, _CONF0, DIRSEC, DSRBLK, MIDDIR, FATDIR, EFFDEFAULT
    if _CONF0 is None: _CONF0 = (D, dict(CHUNKS), DIRTABLES, RAMORG, FASTDIR)
    D, CHUNKS, DIRTABLES, RAMORG, FASTDIR = _CONF0[0], dict(_CONF0[1]), _CONF0[2], _CONF0[3], _CONF0[4]
    DIRSEC, DSRBLK = 1, None
    global STRONGDIR
    STRONGDIR = "nsph4"
    if "--g4" in sys.argv:
        if not NEWDSM() or "--tagopt" not in sys.argv:
            raise ValueError("XvSF G4 requires --dsm3 or --dsm5, and --tagopt")
        STRONGDIR = NEWDSM() + "/g4"
    MIDDIR, FATDIR, EFFDEFAULT = "nspm4", "nspfat2", "nspm_eff/SP_EFF1.NSP"
    if NEWDSM():
        if DSR1() or "--noahead" not in sys.argv or "--hot" in sys.argv or "--nospeed" in sys.argv:
            raise ValueError("DSM3 / DSM5 need the 2 MB speed decoder and --noahead")
        FASTDIR, MIDDIR, FATDIR, EFFDEFAULT = [NEWDSM() + "/" + d for d in (FASTDIR, MIDDIR, FATDIR, EFFDEFAULT)]
    if TAGFRAMES() and not ("--g4" in sys.argv and APODLG() and any(a.startswith("--solo-frames=") for a in sys.argv)):
        raise ValueError("--tag-frames needs --dsm3 or --dsm5, --g4 --tagopt --apodlg and --solo-frames")
    HOT = "--hot" in sys.argv and "--nospeed" not in sys.argv and region.REGION == "us"   # opt-in: needs 0x80055c34-0x80055ebc (now upload's)
    if FORCETIER() and not HOT and not R12() and region.REGION == "us":
        D = os.path.join(D, "ft")                            # measurement builds (--forcetier): own build dir, tools/tagload untouched
    if R12() and not HOT and region.REGION == "us":
        D = os.path.join(D, "r12")                           # 1.3: --nospeed / --nosound keep the 1.2 loader (no -DBOSSP1), bit for bit
    if APODLG():                                             # 1.4 final: loader with -DAPODLG in its own build directory
        assert region.REGION == "us" and not HOT and not R12() and not FORCETIER(), "--apodlg: US 1.3+ loader only"
        D = os.path.join(D, "apo8" if os.environ.get("XV_APO8") else "apo")     # (relative to the loader base: the release
                                                             # builder's prebaked tree; apo8 = the 8 MB disc's -DAPO8 loader)
    if DSR1():                                               # 1.5 + DSR1 (test images): tagload.c -DDSR in its own directory
        assert APODLG() and not os.environ.get("XV_APO8") and not PREBUILT, "--dsr1: the 2 MB 1.5 loader (--apodlg), built here"
        sys.path.insert(0, os.path.join(HERE, "codec13")); import xvdsr
        assert DSR1() in xvdsr.VARIANTS, "--dsr1=%s: one of %s" % (DSR1(), list(xvdsr.VARIANTS))
        DSRBLK = xvdsr.block(DSR1(), xvdsr.BLOCK_END)        # ends 2 KB above LIMIT (over the first directory sector)
        D = os.path.join(HERE, region.TAGDIR, "apodsr_" + DSR1())
        DIRSEC = 2
        DIRTABLES += (19 + 1 + 19) * 8; RAMORG += (19 + 1 + 19) * 8     # + dsr[19], deff, blk[19] (tagload.c struct dir)
    if DEFER():
        assert TAGFRAMES() and not DSR1(), "--defer needs --tag-frames"
        DIRSEC = 2
    if HOT:
        D = os.path.join(HERE, region.TAGDIR, "hot")
        CHUNKS[".chunkh"] = (0x80055c34, 0x80055ebc)          # tools/speed/quad.py FREED range
        DIRTABLES += 8; RAMORG += 8                          # + the hot directory entry
        FASTDIR = HOTDIR + "/base"


PREBUILT = False      # the release builder (builder/xvb, no compiler) sets it: the --apodlg loader comes prebaked (tagload/apo, apo8)
NEWDSM = lambda: "sprite5" if "--dsm5" in sys.argv else "sprite3" if "--dsm3" in sys.argv else ""     # directory of the banks
R12 = lambda: "--nospeed" in sys.argv or "--nosound" in sys.argv     # the configurations that reproduce 1.0.1 / 1.1 images
APODLG = lambda: "--apodlg" in sys.argv                                 # 1.4 final: Apocalypse dialogue (tools/apodlg.py)
# 1.4 L2 study (work/x14/L2.md), measurement only, default off: --forcetier=C:T,... (hex character id : tier 0 base,
# 1 strong, 2 fat, 3 mid; unnamed characters base) -> tagload.c plan() -DFORCETIER, built in tools/tagload/ft
FORCETIER = lambda: next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--forcetier=")), None)
TAGFRAMES = lambda: next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--tag-frames=")), None)   # tools/tagframes.py
DEFER = lambda: "--defer" in sys.argv                                   # partners' sprite files in the fight intro (tools/tagload/defer.c)
DSR1 = lambda: next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--dsr1=")), None)   # (test images) DSR1 variant


HDIRADDR, HDIRCODE, HSTEPS = 0x801fd804, 0x801fdc7c, 9


def ahead_area():
    """the 2 sectors behind the directory sector: tools/speed/decode/ahead_sector.py (to 0x801fe804-0x801ff600); the
    cache entry points come from the upload module when it has them (else 0: predictions are discarded)"""
    sys.path.insert(0, os.path.join(HERE, "speed", "decode")); sys.path.insert(0, os.path.join(HERE, "speed"))
    import ahead_sector
    vc = (0, 0)
    try:
        import upload
        sy = upload.symbols() if hasattr(upload, "symbols") else {}
        if "vc_lookup" in sy and "vc_prefetch" in sy: vc = (sy["vc_lookup"], sy["vc_prefetch"])
    except Exception:
        pass
    img, sym = ahead_sector.build(vc)
    assert len(img) == 4096
    return img


def hot_dir_sector(regpos, steps):
    """hot directory sector: word 0 = &hplan, per character (u32 region msf, u8 steps, u8 0, 9 x (u16 S, u16 R - S,
    u16 gain)), code from +1144, magic 'XVHD' at 2040, checksum of words 0..509 at 2044 (tagload.c hplan)"""
    s = symbols()
    d = bytearray(2048)
    struct.pack_into("<I", d, 0, s["hplan"])
    for c in range(19):
        st = steps.get("%02X" % c, [])[:HSTEPS]
        o = 4 + 60 * c
        if c in regpos and st:
            d[o:o + 4] = msf(regpos[c])
            d[o + 4] = len(st)
            g0 = 0.0
            for k, (n, S, R, G) in enumerate(st):
                g = int(round((G - g0) * 3000)); g0 = G
                assert 0 <= S < 65536 and 0 < R - S < 65536 and 0 <= g < 65536, (c, k, S, R, g)
                struct.pack_into("<3H", d, o + 6 + 6 * k, S, R - S, g)
    code = open(os.path.join(D, "tagload.hram.bin"), "rb").read()
    assert HDIRADDR + 1144 == HDIRCODE and HDIRCODE <= s["hplan"] < HDIRCODE + len(code) and 1144 + len(code) <= 2040
    d[1144:1144 + len(code)] = code
    struct.pack_into("<I", d, 2040, 0x44485658)
    struct.pack_into("<I", d, 2044, sum(struct.unpack_from("<510I", d, 0)) & 0xFFFFFFFF)
    return bytes(d)


def build():
    cf = ["-mips1", "-G0", "-mno-abicalls", "-fno-pic"]
    if not R12():
        cf.append("-DBOSSP1")                         # 1.3: boss fight with the player on pad 2 on the new loader (tagload.c bossprep)
    elif not HOT and region.REGION == "us":           # tools/tagload/r12: the 1.2 loader, built from the same sources without -DBOSSP1
        os.makedirs(D, exist_ok=True)
        for fn in ("tagload.c", "glue.S", "link.ld"): shutil.copyfile(os.path.join(DSRC, fn), os.path.join(D, fn))
    if HOT:                                           # 1.1 loader: sources copied into tools/tagload/hot
        os.makedirs(D, exist_ok=True)
        for fn in ("tagload.c", "glue.S"): shutil.copyfile(os.path.join(DSRC, fn), os.path.join(D, fn))
        subprocess.check_call([GCC + "gcc", "-Os", "-ffreestanding", "-msoft-float", *cf, "-DHOT", "-c", "tagload.c", "-o", "tagload.o"], cwd=D)
        for fn in ("glue", "hotdata", "hotspr"):
            subprocess.check_call([GCC + "gcc", *cf, "-c", fn + ".S", "-o", fn + ".o"], cwd=D)
        subprocess.check_call([GCC + "ld", "-T", "link.ld", "glue.o", "hotdata.o", "hotspr.o", "tagload.o", "-o", "tagload.elf"], cwd=D)
        for sec in list(CHUNKS) + [".ram", ".ramb", ".hram"]:
            subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", sec, "tagload.elf", "tagload" + sec + ".bin"], cwd=D)
        open(os.path.join(D, "tagload.sym"), "w").write(subprocess.check_output([GCC + "nm", "-n", "tagload.elf"], cwd=D).decode())
        return
    extra = ["-DPOOL=%su" % a.split("=")[1] for a in sys.argv if a.startswith("--pool=")]      # experiment only
    if "--oldlayout" in sys.argv: extra.append("-DSLOTORDER")       # tag14 disc layout: characters loaded in slot order
    if "--noflush" in sys.argv: extra.append("-DNOFLUSH")           # diagnosis build: never call BIOS FlushCache
    if APODLG():                                                    # tools/tagload/apo: sources copied, -DAPODLG (bossfin + apofont)
        os.makedirs(D, exist_ok=True)
        for fn in ("tagload.c", "glue.S", "link.ld"): shutil.copyfile(os.path.join(DSRC, fn), os.path.join(D, fn))
        extra.append("-DAPODLG")
        if os.environ.get("XV_APO8"): extra.append("-DAPO8")     # 8 MB disc (mkap8disc): apo_ptr in .chunkf_data
        if TAGFRAMES():                                          # restored animations in tag battles (tools/tagframes.py)
            import tagframes
            extra += ["-DTAGFRAMES", "-DAFOPT=0x%08xu" % tagframes.AFOPT]
        if DEFER():
            shutil.copyfile(os.path.join(DSRC, "defer.c"), os.path.join(D, "defer.c"))
            extra.append("-DDEFER")
        if DSR1():                                               # (test images) DSR1 tier: two-sector directory, hook2
            extra += ["-DDSR", "-DDSR_BLK=%du" % DSRBLK["size"], "-DDSR_AT=0x%xu" % DSRBLK["at"]]
            ld = open(os.path.join(DSRC, "link.ld")).read()
            assert ld.count("OVERLAY 0x801fe26c") == 1
            open(os.path.join(D, "link.ld"), "w").write(ld.replace("OVERLAY 0x801fe26c", "OVERLAY 0x%08x" % RAMORG))
    if FORCETIER() and region.REGION == "us" and not R12():         # measurement build (see FORCETIER)
        ft = [0, 0, 0]
        for kv in FORCETIER().split(","):
            c, t = (int(x, 16) for x in kv.split(":")); assert 0 <= c < 19 and t in (0, 1, 2, 3)
            ft[c >> 3] |= t << 4 * (c & 7)
        os.makedirs(D, exist_ok=True)
        for fn in ("tagload.c", "glue.S", "link.ld"): shutil.copyfile(os.path.join(DSRC, fn), os.path.join(D, fn))
        extra += ["-DFORCETIER", *("-DFT%d=0x%08xu" % (k, v) for k, v in enumerate(ft))]
    if region.REGION != "us":                         # separate build directory: sources copied, addresses by -D, link script re-addressed
        os.makedirs(D, exist_ok=True)
        for fn in ("tagload.c", "glue.S"): shutil.copyfile(os.path.join(DSRC, fn), os.path.join(D, fn))
        ld = open(os.path.join(DSRC, "link.ld")).read()
        us_chunks = {".chunke": 0x80015604, ".chunkf": 0x8001667c, ".chunkd": 0x800168a4, ".chunkc": 0x80016bcc, ".chunka": 0x800171c8,
                     ".dbg": 0x80017350, ".chunkb": 0x800173b8, ".chunkg": 0x8008f4d0}
        for sec, a in us_chunks.items():
            assert ld.count(f"0x{a:08x}") == 1, sec
            ld = ld.replace(f"0x{a:08x}", f"0x{region.C(a):08x}")
        open(os.path.join(D, "link.ld"), "w").write(ld)
        extra += [f"-D{k}=0x{v:08x}" for k, v in LOADER_MACROS.items()]
    subprocess.check_call([GCC + "gcc", "-Os", "-ffreestanding", "-msoft-float", *cf, *extra, "-c", "tagload.c", "-o", "tagload.o"], cwd=D)
    subprocess.check_call([GCC + "gcc", *cf, *(["-DAPODLG"] if APODLG() else []), *(["-DAPO8"] if APODLG() and os.environ.get("XV_APO8") else []), *(["-DDSR"] if DSR1() else []), *(["-DDEFER"] if DEFER() else []), "-c", "glue.S", "-o", "glue.o"], cwd=D)
    subprocess.check_call([GCC + "ld", "-T", "link.ld", "glue.o", "tagload.o", "-o", "tagload.elf"], cwd=D)
    for sec in list(CHUNKS) + [".ram", ".ramb"] + ([".ram2"] if DEFER() else []):
        subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", sec, "tagload.elf", "tagload" + sec + ".bin"], cwd=D)
    open(os.path.join(D, "tagload.sym"), "w").write(subprocess.check_output([GCC + "nm", "-n", "tagload.elf"], cwd=D).decode())


def symbols():
    s = {}
    for l in open(os.path.join(D, "tagload.sym")):
        if len(l.split()) == 3:
            a, t, n = l.split(); s[n] = int(a, 16) & 0xFFFFFFFF
    return s


def reloc_table(char):
    r = reloc.get(char)
    assert not r.unknown and not r.unpaired_lo and not r.orphan_hi
    t = [*r.ptr, 0xFFFF, *r.j26, 0xFFFF]
    for l, h in sorted(r.lo_hi.items(), key=lambda x: x[1]):
        t += [h, l]
    t.append(0xFFFF)
    assert all(0 <= x < 0xFFFF for x in r.ptr + r.j26 + r.hi + r.lo)
    return struct.pack(f"<{len(t)}H", *t)


def apply_table(code, table, delta):
    """Python model of load_one()'s relocation loop."""
    W = list(struct.unpack_from(f"<{len(code) // 4}I", code))
    T = struct.unpack(f"<{len(table) // 2}H", table)
    p = 0
    for k in range(3):
        while True:
            t = T[p]; p += 1
            if t == 0xFFFF: break
            v = W[t]
            if k == 0: v = (v + delta) & 0xFFFFFFFF
            elif k == 1: v = (v & 0xFC000000) | ((v + (delta >> 2)) & 0x03FFFFFF)
            else:
                l = T[p]; p += 1
                lv = W[l]
                a = ((v << 16) + ((lv & 0xFFFF) - (0x10000 if lv & 0x8000 else 0)) + delta) & 0xFFFFFFFF
                W[l] = (lv & 0xFFFF0000) | (a & 0xFFFF)
                v = (v & 0xFFFF0000) | (((a + 0x8000) & 0xFFFFFFFF) >> 16)
            W[t] = v
    assert p == len(T)
    return struct.pack(f"<{len(W)}I", *W) + code[len(W) * 4:]


_cf = {}


def code_file(char):
    if char in _cf: return _cf[char]
    r = reloc.get(char)
    tab = reloc_table(char)
    for base in (0x80152000, 0x800c2fa8, 0x801a4568):          # incl. a negative delta
        want = r.relocate(base, 0, exact_noise=False)
        assert apply_table(r.a, tab, (base - LINKBASE) & 0xFFFFFFFF) == want, (char, hex(base))
    _cf[char] = (r.a + b"\0" * (-r.size % 4) + tab, len(tab))
    return _cf[char]


def msf(lba):
    b = lambda x: (x // 10) << 4 | x % 10
    l = lba + 150
    return bytes([b(l // 4500), b(l // 75 % 60), b(l % 75), 0])


def check_tiers(c, base):
    compact = sprite_file(_strongdir(), c)
    # Apocalypse stays native in the G4 directory. Its groups already fit.
    if c == 8 and "--g4" in sys.argv:
        assert compact == base
    else:
        assert len(compact) < len(base), f"compact tier did not shrink {c}"
    assert len(base) <= len(sprite_file(MIDDIR, c)) <= len(sprite_file(FATDIR, c)), f"tier sizes out of order for char {c}"


def sprite_file(d, c):
    return open(os.path.join(BUILD, d, "SP_PL%02X.NSP" % c), "rb").read()


# Game files (file table index) that a battle load reads; copies go into the DMY.DAT extent in read
# order and the game's own file table is repointed to them (the originals stay where they are).
def scr_shift(code, idx):
    """How far above its heap (*0x8003d130) a stage's code reads its VSn.SCR (file idx): the bytes it adds before the jal to
    the game's file reader (stage 8: 0x8000, the others 0)"""
    w = struct.unpack("<%dI" % (len(code) // 4), code[:len(code) // 4 * 4])
    j = [i for i in range(2, len(w) - 1) if w[i] == 0x0C00B78F and 0x34040000 | idx in (w[i - 2], w[i - 1], w[i + 1])]
    assert j, "the read of file %#x" % idx
    back = w[max(0, j[0] - 20):j[0]]
    assert 0x8CA5D130 in back, "file %#x: another heap" % idx
    if 0x00A22821 not in back: return 0
    n = [x & 0xFFFF for x in back if x >> 16 == 0x3402]
    assert len(n) == 1 and not n[0] & 2047
    return n[0]


G_VS0R = 0xb7                                                   # (stage 0 against Apocalypse on the left)


def g_vs(st):
    """The VS screen file a stage reads: stage 0 has VS0L.SCR / VS0R.SCR (VS0.SCR is never read)"""
    return 0xb6 if st == 0 else G_VS + st


G_STAGE, G_VS, G_AKE, G_EFF2, G_EFF0, G_SO, G_EFF1, G_SPR = 0x4f, 0x93, 0xb8, 0x91, 0x85, 0x86, 0x80, 0x5a


def deadcheck(ranges, exe):
    """static proof for another region: nothing in its executable or overlays refers into the
    ranges we overwrite with new code (j/jal, branches from outside, pointer words, lui+offset pairs)"""
    import glob
    n = (len(exe) - EXE_HDR) // 4
    W = struct.unpack_from(f"<{n}I", exe, EXE_HDR)
    # 0x80010420-0x80010508 is not code but libcd's debug message strings (same bytes, same address in
    # every region); they are only handed to the debug print on CD errors.  Used by the US build since tag4.
    ranges = [(lo, hi) for lo, hi in ranges if not (0x80010420 <= lo and hi <= 0x80010508)]
    def inside(a): return any(lo <= a < hi for lo, hi in ranges)
    bad = []
    def scan(W, base, name):
        for i, w in enumerate(W):
            here = base + 4 * i if base else None
            op = w >> 26
            if op in (2, 3):
                t = 0x80000000 | (w & 0x3FFFFFF) << 2
                if inside(t) and not (here and inside(here)): bad.append((name, i * 4, "j/jal", t))
            elif here and op in (1, 4, 5, 6, 7) and not inside(here):
                imm = w & 0xFFFF; imm -= 0x10000 if imm & 0x8000 else 0
                if inside(here + 4 + imm * 4): bad.append((name, i * 4, "branch", here + 4 + imm * 4))
            elif inside(w) and not w & 3 and not (here and inside(here)): bad.append((name, i * 4, "word", w))
            elif op == 15 and 0x8001 <= (w & 0xFFFF) <= 0x800a and not (here and inside(here)):
                rt = (w >> 16) & 31
                for k in range(1, 8):
                    if i + k >= len(W): break
                    w2 = W[i + k]
                    if ((w2 >> 21) & 31) == rt and (w2 >> 26) in (9, 13, 0x23, 0x21, 0x25, 0x20, 0x24, 0x2b, 0x29, 0x28):
                        lo = w2 & 0xFFFF
                        v = ((w & 0xFFFF) << 16) + (lo if (w2 >> 26) == 13 else (lo - 0x10000 if lo & 0x8000 else lo))
                        if inside(v): bad.append((name, i * 4, "lui pair", v))
                        break
    scan(W, EXE_BASE, "EXE")
    for f in glob.glob(os.path.join(region.FILES, "P", "P*", "*.BIN")):
        d = open(f, "rb").read()
        scan(struct.unpack_from(f"<{len(d) // 4}I", d), 0, os.path.basename(f))
    assert not bad, "references into ranges assumed dead: " + ", ".join(f"{n}+{o:x} {k} {t:08x}" for n, o, k, t in bad[:12])
    print(f"dead-range check ({region.REGION}): {len(ranges)} ranges, no reference from the executable or {len(glob.glob(os.path.join(region.FILES, 'P', 'P*', '*.BIN')))} overlays")


def finish_dir(d, code="tagload.ram.bin"):
    """tables -> full directory sector: + code (policy code / boss-path code), magic, checksum"""
    assert len(d) == DIRTABLES
    d += open(os.path.join(D, code), "rb").read()
    n = 2048 * DIRSEC - 8                               # (--dsr1: two sectors, magic + sum at the end of the second)
    if DEFER():                                         # the second sector: defer.c; boss directory: only the pointer
        assert len(d) <= 2048
        d = d.ljust(2048, b"\0") + (second_sector() if code == "tagload.ram.bin" else struct.pack("<I", symbols()["tfload"]))
    assert len(d) <= n, "directory sector overflow"
    d += b"\0" * (n - len(d)) + struct.pack("<I", DIR_MAGIC)
    return d + struct.pack("<I", sum(struct.unpack("<%dI" % (n // 4), d[:n])) & 0xFFFFFFFF)


def second_sector():
    return open(os.path.join(D, "tagload.ram2.bin"), "rb").read()


def head_table(TF, c):
    """--defer: words 1..3 of the header of every sprite file of character c, at the end of his code file (defer.c dspr)"""
    b = b""
    for t in range(7):
        h = struct.unpack_from("<4I", TF.files[c, t]) if TF.files[c, t] else (16, 0, 0, 0)
        assert h[0] == 16
        b += struct.pack("<3I", *h[1:])
    return b


_exe_read_for_rdz = None
VSPRE_JG = None                                       # --vspre: the jingle's SPU copy (main(), before patches())
VSPRE_INFO = {}                                       # --vspre: jingle lba + the reader's table (patches() -> main())
G_PLF = 0x10d                                         # PLFACE.TEX (portraits), the battle load's first file
SELECT8 = None                                       # --vspre with --vsbg: the 8 MB mode's SELECT.BIN copy (tools/mkap8disc.py)
RAW8 = {}                                            # --vspre with --vsbg: {file table index: raw file} (tools/mkap8disc.py FT8)
RDZ_APPEND = []                                       # --rdz: (lba, data, label) of the raw files appended after the image


def patches(dmy_lba=None, info=None, gamefile=None, base_lba=None, ftent=None, app_lba=None):
    """[(addr, bytes)] of the loader.  With dmy_lba: also lays out the DMY.DAT extent (info gets
    (lba, data, label) for every file incl. the directory sector), fills the directory entry and
    repoints the game's file table (MSF only) to the copies.  gamefile(index) -> bytes as on the disc.

    Layout (seek model measured with tools/mktrace.py: a jump below ~1900 sectors costs ~7 frames, a
    longer one ~21-26):
        stages 0-5 (STAGEn.BIN + VSn.SCR) | AKE.PAC, SP_EFF2, SP_EFF0, SP_SO00..0A, directory sector,
        SP_EFF1 (XVM1), SP_EFF1 (stock) | stages 6-A | per character 0..18: code+reloc, base, mid, fat, strong
    """
    s = symbols()
    assert not DEFER() or s["plan"] == 0x801FE26C, "defer.c DFR"
    assert s["plan"] == s["bplan"] == RAMORG == DIRADDR + DIRTABLES and (DIRADDR - FTABLE) % 8 == 0 and s["tl_dbg"] == CHUNKS[".dbg"][0]
    out = []
    dirent = bossdirent = None
    if "--oldlayout" in sys.argv:
        raise SystemExit("--oldlayout (tag14/tag16 disc layout) is not supported any more: the boss path needs the new layout")
    if dmy_lba is not None and "--oldlayout" in sys.argv:       # tag14 layout: only the hack's own files in DMY.DAT
        lba = dmy_lba
        def put(data, label):
            nonlocal lba
            ent = msf(lba) + struct.pack("<I", len(data))
            info.append([lba, data, label]); lba += (len(data) + 2047) // 2048
            return ent
        code = [put(code_file(c)[0], f"code PL{c:02X} (reloc table {code_file(c)[1]})") for c in range(18)]
        code.append(code[11])                                   # char 18 runs PL0B's code (file table index 21)
        d = b"".join(code)
        for dname, lab in ((_strongdir(), "strong"), (FATDIR, "fat"), (MIDDIR, "mid")):      # = tiers 1, 2, 3 of tagload.c
            for c in range(19):
                data = sprite_file(dname, c); base = sprite_file(FASTDIR, c)
                assert len(data) % 4 == 0
                check_tiers(c, base)
                if lab == "mid" and data == base:                       # no duplicate: the in-place file is the mid file
                    d += msf(base_lba[c]) + struct.pack("<I", len(base))
                else:
                    d += put(data, f"{lab} SP_PL{c:02X}")
        d += put(open(EFFSTOCK, "rb").read(), "stock SP_EFF1")
        dirent = put(finish_dir(d), "directory sector (tables + policy code)")
    elif dmy_lba is not None:
        items = []                                              # (key, data, label)
        import sndpatch                                         # 1.2: full sound banks (tools/sndpatch.py; --nosound: as 1.1)
        SND = sndpatch.enabled()
        if SND:
            snd_res, snd_sym, snd_dcode = sndpatch.code(s["flushcache"])
            snd_items, snd_ref = sndpatch.disc_items()
            items += snd_items                                  # read first at a battle load (the bank list)
        def game(idx, label): items.append((("g", idx), gamefile(idx), label))
        import rdzpatch
        VSPRE = rdzpatch.enabled() and SND and "--vspre" in sys.argv     # 2 MB: VS-screen prefetch (tools/jingle/xvjg.c JG_PRE)
        VSRUN = VSPRE and "--vsbank" in sys.argv
        XSLEV = (1, 2, 3, 0)
        snd_data = {k: d for k, d, _ in items}
        def stages(lo, hi):
            for st in range(lo, hi):
                if VSRUN:                               # one command: jingle, PLFACE copy, sound directory, the stage's files
                    items.append((("rjgl", st), VSPRE_JG, f"VS jingle SPU copy (before stage {st:X})"))
                    items.append((("rplf", st), b"", f"PLFACE.TEX (rdz copy, before stage {st:X})"))
                    items.append((("rsnd", st), items[SNDDIR][1], f"sound directory (copy, before stage {st:X})"))
                game(G_STAGE + st, f"STAGE{st:X}.BIN"); game(g_vs(st), f"VS{st:X}.SCR")
                if VSPRE:                               # the effects copies and the directory sector next to every stage
                    for j, nm in enumerate(("AKE.PAC", "SP_EFF2", "SP_EFF0")):
                        items.append((("dup", st, j), b"", f"{nm} (rdz copy, next to stage {st:X})"))
                    items.append((("dupso", st), gamefile(G_SO + st), f"SP_SO{st:02X} (copy, next to stage {st:X})"))
                    items.append((("dupdir", st), bytes(2048 * DIRSEC), f"directory sector (copy, next to stage {st:X})"))
                    for j, nm in ((4, "SP_EFF1 (stock RLE)"), (3, "SP_EFF1 (XVM1)")):
                        items.append((("dup", st, j), b"", f"{nm} (rdz copy, next to stage {st:X})"))
                        if VSRUN and j == 4:            # then the music's samples (the most frequent level first)
                            for l in XSLEV:
                                items.append((("rxs", st, l), snd_data[snd_ref[(l, sndpatch.XSB)][1]], f"sound XS_MAIN level {l} VB (copy, next to stage {st:X})"))
                    if VSRUN and st % 2 == 0:           # and the characters' code between two stages
                        for c in range(19): items.append((("rcode", st, c), b"", f"char {c:2d} code (copy, behind stage {st:X})"))
        if VSPRE:                                       # the reader's first command: jingle, PLFACE copy, sound directory;
            assert VSPRE_JG is not None and items[0][0] == ("snddir",)     # then the stage blocks (a short seek for the
            snd_rest = items[1:]                        #  VS-screen reader), then the sound banks
            del items[1:]
            items.insert(0, (("g", G_PLF), gamefile(G_PLF), "PLFACE.TEX"))
            items.insert(0, (("jgl",), VSPRE_JG, "VS jingle SPU copy (--vspre)"))
            SNDDIR = 2
            assert items[SNDDIR][0] == ("snddir",)
            stages(0, 11)
            code_at = len(items)                        # the 19 code files in one place: the VS-screen reader takes the team's
            items += snd_rest
        else:
            stages(0, 6)
        game(G_VS0R, "VS0R.SCR")
        game(G_AKE, "AKE.PAC"); game(G_EFF2, "SP_EFF2"); game(G_EFF0, "SP_EFF0")
        for st in range(11): game(G_SO + st, f"SP_SO{st:02X}")
        AHEAD = "--nospeed" not in sys.argv and region.REGION == "us" and "--noahead" not in sys.argv   # 1.1: decode-ahead predictor read with the directory (1.4 --noahead: dropped, see work/x14/AUDIT.md)
        items.append((("dir",), bytes(2048 * (3 if AHEAD else DIRSEC)), "directory sector (tables + policy code)" + (" + decode-ahead predictor (2 sectors)" if AHEAD else "")))
        items.append((("bossdir",), bytes(2048 * DIRSEC), "boss directory sector (stock RLE files + boss-path code)"))
        game(G_EFF1, "SP_EFF1 (XVM1, in the game file table)")
        items.append((("eff",), open(EFFSTOCK, "rb").read(), "SP_EFF1 (stock RLE)"))
        if DSR1():
            import xvdsr
            assert not AHEAD and not HOT
            items.append((("dsreff",), xvdsr.tier_file(DSR1(), xvdsr.EFF), "SP_EFF1 (DSR1)"))
        if not VSPRE: stages(6, 11)
        TF = None
        if TAGFRAMES():
            import tagframes
            TF = tagframes.model(TAGFRAMES())
            bad = tagframes.survey(TF, int(os.environ.get("TF_STEP", "1")))
            assert not any(bad), "tag frames: a team does not fit, too many cost more than in 1.5, one costs far more, or lost its stock effects"
        rawcode = {}; codes = []
        for c in range(19):
            code_i = len(items)
            base = sprite_file(FASTDIR, c)
            check_tiers(c, base)
            cf = code_file(11 if c == 18 else c)                # char 18 runs PL0B's code (own copy, next to its sprites)
            if DEFER():
                cf = cf[0] + bytes(-len(cf[0]) % 4) + head_table(TF, c), cf[1]
                rawcode[c] = cf[0]
            codes.append((("code", c), cf[0], f"char {c:2d} code PL{11 if c == 18 else c:02X} (reloc table {cf[1]})"))
            assert gamefile(G_SPR + c) == base, "in-place sprite file is not build/FASTDIR"
            strong = (("strong", c), sprite_file(_strongdir(), c), f"char {c:2d} strong")
            if TF: items.append(strong)                         # (both leave the extent: APPENDED below)
            game(G_SPR + c, f"char {c:2d} base SP_PL{c:02X}")
            if sprite_file(MIDDIR, c) != base:                  # else: the base file is the mid file
                items.append((("mid", c), sprite_file(MIDDIR, c), f"char {c:2d} mid"))
            items.append((("fat", c), sprite_file(FATDIR, c), f"char {c:2d} fat"))
            if TF:                                              # behind mid and fat: one file per frame set
                for t in range(tagframes.F1, tagframes.NTIER):
                    if TF.files[c, t]: items.append((("tf", c, t), TF.files[c, t], f"char {c:2d} arcade frame set {t - tagframes.F1 + 1}"))
            if not TF: items.append(strong)
            if DSR1():                                          # DSR1 file + a copy of the decoder / model block (read after
                dsrf = xvdsr.tier_file(DSR1(), c)               #  the last character: contiguous when that one is on DSR1)
                assert len(dsrf) < len(base) and len(dsrf) % 4 == 0, f"DSR1 file of char {c} is not smaller than its base file"
                items.append((("dsr", c), dsrf, f"char {c:2d} DSR1"))
                items.append((("dsrblk", c), DSRBLK["data"], f"DSR1 decoder + model block (copy behind char {c:2d})"))
            if HOT:
                reg = open(os.path.join(BUILD, HOTDIR, "region", "SP_PL%02X.REG" % c), "rb").read()
                if reg: items.append((("hot", c), reg, f"char {c:2d} hot region"))
            if not VSPRE: items[code_i:code_i] = [codes.pop()]
        if VSPRE: items[code_at:code_at] = codes
        if HOT: items.append((("hdir",), bytes(2048), "hot directory sector (steps + hplan)"))
        for c in range(19):                                     # boss path: the game's original files
            items.append((("rle", c), open(os.path.join(RLEDIR, "SP_PL%02X.NSP" % c), "rb").read(), f"char {c:2d} stock RLE SP_PL{c:02X}"))
        if APODLG():                                            # Apocalypse dialogue: the speaker's English text tiles
            import apodlg
            for c, data in enumerate(apodlg.font_files(apodlg.kanji_from(region.FILES))[0]):
                items.append((("apo", c), data, f"char {c:2d} Apocalypse dialogue tiles"))
        RDZ = rdzpatch.enabled() and SND                        # 2 MB load time: compressed copies (tools/rdzpatch.py)
        rawsize = {key: len(data) for key, data, label in items}
        rz = []                                                 # (key, lzb.pack dict) in marker order: k = index + 1
        if RDZ:
            want = {("g", G_STAGE + st) for st in range(11)} | {("g", g_vs(st)) for st in range(11)} | \
                   {("g", G_VS0R), ("g", G_AKE), ("g", G_EFF2), ("g", G_EFF0), ("g", G_EFF1), ("eff",)} | {("code", c) for c in range(19)} | \
                   ({("g", G_PLF)} if VSPRE else set())
            for i, (key, data, label) in enumerate(items):
                if key not in want: continue
                p = rdzpatch.pack(data + bytes(-len(data) % 2048))
                if p is None or len(p["file"]) >= len(data): continue
                rz.append((key, p))
                items[i] = (key, p["file"], label + " (rdz copy of %d sectors)" % ((len(data) + 2047) // 2048))
            rzk = {key: k + 1 for k, (key, p) in enumerate(rz)}
            if VSPRE:
                pz = dict(rz)
                for i, (key, data, label) in enumerate(items):
                    if key[0] == "rcode": items[i] = (key, pz[("code", key[2])]["file"], label)
                    if key[0] == "rplf": items[i] = (key, pz[("g", G_PLF)]["file"], label)
                    if key[0] == "dup":
                        items[i] = (key, pz[(("g", G_AKE), ("g", G_EFF2), ("g", G_EFF0), ("g", G_EFF1), ("eff",))[key[2]]]["file"], label)
            RDZ_APPEND.clear(); al = app_lba                     # raw copies of our own files (the fallback read)
            for key, data, label in items:
                if key in rzk and key[0] != "g":
                    raw = {("eff",): open(EFFSTOCK, "rb").read()}.get(key) or rawcode.get(key[1]) or code_file(11 if key[1] == 18 else key[1])[0]
                    assert len(raw) == rawsize[key]
                    RDZ_APPEND.append((al, raw, label.split(" (rdz")[0] + " (raw, fallback)")); al += (len(raw) + 2047) // 2048
            apos = {key: lba for (lba, raw, label), key in zip(RDZ_APPEND, [k for k, d, l in items if k in rzk and k[0] != "g"])}
        pos = {}; lba = dmy_lba; apidx = {}
        # --dsr1: the DSR1 files and the block copies take the place of the boss path's stock RLE sprite files in the
        # DMY.DAT extent (it has ~900 free sectors); those 19 files go behind the image, after the rdz fallback files
        APPENDED = {key for key, data, label in items if key[0] == "rle"} if DSR1() else set()
        if TF:                                                  # room for the frame sets: the files (almost) no plan reads
            APPENDED = {("strong", c) for c in range(19)} | {("g", G_SPR + c) for c in range(19) if ("mid", c) in {k for k, _, _ in items}}
        if VSRUN:                                               # the VS-screen reader's files: one place behind the image
            APPENDED |= {k for k, _, _ in items if k[0] in ("rjgl", "rplf", "rsnd", "rxs", "rcode", "dup", "dupso", "dupdir", "code")
                         or k[0] == "g" and (G_STAGE <= k[1] < G_STAGE + 11 or G_VS <= k[1] < G_VS + 11 or k[1] in (g_vs(0), G_VS0R))}
        assert not APPENDED or RDZ, "--dsr1 needs --rdz (the files appended after the image)"
        for key, data, label in items:
            assert len(data) % 4 == 0 or key[0] in ("g", "code")
            if key in APPENDED:
                apidx[key] = len(RDZ_APPEND)
                pos[key] = al; RDZ_APPEND.append((al, data, label + " (appended)")); al += (len(data) + 2047) // 2048
                continue
            pos[key] = lba; lba += (len(data) + 2047) // 2048
        size = {key: len(data) for key, data, label in items}
        if RDZ:                                                 # entries of our files: the raw copy (fallback) + byte 3 = k
            size = rawsize
            ent = lambda key: ((msf(apos[key])[:3] + bytes([rzk[key]])) if key in rzk else msf(pos[key])) + struct.pack("<I", size[key])
        else:
            ent = lambda key: msf(pos[key]) + struct.pack("<I", size[key])
        d = b"".join(ent(("code", c)) for c in range(19))
        for tier in ("strong", "fat", "mid") + (("dsr",) if DSR1() else ()):     # = tiers 1, 2, 3 (4) of tagload.c
            d += b"".join(ent((tier, c)) if (tier, c) in pos else ent(("g", G_SPR + c)) for c in range(19))
        d += ent(("eff",))
        if TF:
            mid = [("mid", c) if ("mid", c) in pos else ("g", G_SPR + c) for c in range(19)]
            d = tagframes.tables(TF, d[:152], [pos[k] for k in mid], [pos[("strong", c)] for c in range(19)], d[608:616])
            for c in range(19):                                 # the loader finds a file behind the ones before it
                for at, keys in ((pos[mid[c]], (mid[c], ("fat", c), *(("tf", c, t) for t in range(tagframes.F1, tagframes.NTIER)))),
                                 (pos[("strong", c)], (("strong", c), ("g", G_SPR + c)) if mid[c][0] == "mid" else (("strong", c),))):
                    for key in keys:
                        if key in pos: assert pos[key] == at, key; at += (len(gamefile(key[1]) if key[0] == "g" else size[key] * b"0") + 2047) // 2048
        if DSR1(): d += ent(("dsreff",)) + b"".join(ent(("dsrblk", c)) for c in range(19))
        if HOT: d += ent(("hdir",))
        d = finish_dir(d)
        if TF:
            o = s["tf_val"] - DIRADDR; v = tagframes.value_bytes(TF); d = bytearray(d)
            assert not any(d[o + 1:o + len(v)]) and s["effplan"] >= s["tf_val"] + len(v)
            d[o:o + len(v)] = v
            struct.pack_into("<I", d, len(d) - 4, sum(struct.unpack_from("<%dI" % (len(d) // 4 - 2), d, 0)) & 0xFFFFFFFF); d = bytes(d)
        frames = next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--solo-frames=")), None)
        if frames:                                          # TAG OFF's directory (tools/tagoff.py)
            import solo
            assert RDZ and "--tagopt" in sys.argv and DEFER() and NEWDSM() == "sprite5"
            if sndpatch.TAGOPT():                           # and its sound banks (tools/snd/snddir.c TAGOFF), next to its other files
                oi = sndpatch.off_items()
                print("TAG OFF: sound banks lossless, %d bytes left with the largest ones" % sndpatch.off_check(oi))
                for idx, data, label in oi:
                    out.append((FTABLE + 8 * idx, msf(al) + struct.pack("<I", len(data))))
                    RDZ_APPEND.append((al, data, label)); al += (len(data) + 2047) // 2048
            solo.prepare(frames, RDZ_APPEND, al, ent, s, lambda c: [(ent(k), size[k] if k[0] != "g" else len(gamefile(k[1]))) for k in (("fat", c), mid[c], ("g", G_SPR + c))], ent(("eff",)))
        # boss directory: code files, var[T_STRONG-1] unused, var[T_FAT-1] = fat files (players on the new
        # loader), var[T_MID-1] = stock RLE files (boss; and the mains on the stock path), eff = stock effects
        bd = (b"".join(ent(("code", c)) for c in range(19)) + bytes(19 * 8) + b"".join(ent(("fat", c)) for c in range(19))
              + b"".join(ent(("rle", c)) for c in range(19)) + (bytes(19 * 8) if DSR1() else b"") + ent(("eff",))
              + (bytes(8) if HOT else b"") + (bytes(20 * 8) if DSR1() else b""))
        bd = finish_dir(bd, "tagload.ramb.bin")
        if APODLG():                                            # apoent[19] in the boss directory's code part
            o = s["apoent"] - DIRADDR
            assert o % 8 == (FTABLE - DIRADDR) % 8 == 0 and bd[o:o + 152] == bytes(152) and s["apoent"] + 152 <= s["ramb_end"]
            bd = bytearray(bd); bd[o:o + 152] = b"".join(ent(("apo", c)) for c in range(19))
            struct.pack_into("<I", bd, 2048 * DIRSEC - 4, sum(struct.unpack_from("<%dI" % (512 * DIRSEC - 2), bd, 0)) & 0xFFFFFFFF); bd = bytes(bd)
        if HOT:
            hd = hot_dir_sector({k[1]: p for k, p in pos.items() if k[0] == "hot"}, json.load(open(os.path.join(BUILD, HOTDIR, "steps.json"))))
        if SND:
            if RDZ:                                             # the decoder's table in the directory's code (rdzx.c rz_dir)
                o = sndpatch.DSYM["rz_dir"] - (sndpatch.DIRBUF + sndpatch.CODEOFF)
                sc = [(rzk[g], [msf(pos[("dup", st, j)]) for st in range(11)])
                      for j, g in enumerate((("g", G_AKE), ("g", G_EFF2), ("g", G_EFF0), ("g", G_EFF1), ("eff",)))] if VSPRE else None
                rzd = rdzpatch.rzdir_bytes([(msf(pos[key]), p) for key, p in rz], sc)
                assert snd_dcode[o:o + 8] == struct.pack("<2I", 0x315a5258, 0) and o + len(rzd) + 4 <= len(snd_dcode)
                snd_dcode = snd_dcode[:o] + rzd + struct.pack("<I", rdzpatch.TAIL_MAGIC) + snd_dcode[o + len(rzd) + 4:]
                out += rdzpatch.exe_patches(_exe_read_for_rdz, s["c_end"], sndpatch.DSYM["rdz"],
                                            sndpatch.DSYM["rz_dir"] + len(rzd), sndpatch.MAGIC)
                print("rdz: %d compressed copies, %d -> %d sectors; %d raw files appended (%d sectors)" % (
                    len(rz), sum((rawsize[k] + 2047) // 2048 for k, p in rz), sum(len(p["file"]) // 2048 for k, p in rz),
                    len(RDZ_APPEND), sum((len(d) + 2047) // 2048 for l, d, lb in RDZ_APPEND)))
            snd_dir = sndpatch.dir_data(pos, size, snd_ref, snd_dcode)
            sde = msf(pos[("snddir",)])
            if VSPRE:                                           # k = 0xff: rdzx.c skips the read when the VS screen fetched it
                sde = sde[:3] + b"\xff"
                pz = dict(rz); nb = lambda key: len(pz[key]["file"]) if key in pz else 0
                if VSRUN:                                   # (xvjg.c pre_start counts back from the stage's first file)
                    for st in range(11):
                        n = len(VSPRE_JG) // 2048 + nb(("g", G_PLF)) // 2048 + (len(snd_dir) + 2047) // 2048
                        assert ("g", G_STAGE + st) in rzk and pos[("rjgl", st)] + n == pos[("g", G_STAGE + st)]
                VSPRE_INFO.clear()
                if VSRUN:
                    near = lambda st: st - st % 2                       # (the code copy next to it)
                    cs = [pos[("rcode", near(st), 0)] - pos[("code", 0)] for st in range(11)]
                    assert all(pos[("rcode", near(st), c)] - pos[("code", c)] == cs[st] and abs(cs[st]) < 32768 for st in range(11) for c in range(19))
                    xs0 = [pos[("dup", st, 4)] + nb(("eff",)) // 2048 for st in range(11)]
                    xs = [[pos[("rxs", st, l)] - xs0[st] for l in range(4)] for st in range(11)]
                    assert all(x == xs[0] for x in xs)
                    VSPRE_INFO.update(xs=xs[0], cshift=cs)
                VSPRE_INFO.update(scr=[((rawsize[("g", g_vs(st))] + 2047) // 2048 + scr_shift(gamefile(G_STAGE + st, True), g_vs(st)) // 2048,
                                        nb(("g", g_vs(st))) // 2048) for st in range(11)])
                VSPRE_INFO.update(jg_lba=pos[("jgl",)], table=__import__("xvjg").pre_table(
                    (rzk[("g", G_PLF)], pos[("g", G_PLF)] + 150, nb(("g", G_PLF))),
                    (0xff, pos[("snddir",)] + 150, len(snd_dir)),
                    [[(rzk[("g", G_STAGE + st)], pos[("g", G_STAGE + st)] + 150, nb(("g", G_STAGE + st))) if ("g", G_STAGE + st) in rzk else None,
                      (rzk[("g", g_vs(st))], pos[("g", g_vs(st))] + 150, nb(("g", g_vs(st)))) if ("g", g_vs(st)) in rzk else None]
                     + [(rzk[("g", g)], pos[("dup", st, j)] + 150, nb(("g", g))) for j, g in enumerate((G_AKE, G_EFF2, G_EFF0))]
                     + [(0xfd, pos[("dupso", st)] + 150, (rawsize[("g", G_SO + st)] + 2047) & ~2047, msf(pos[("g", G_SO + st)])),
                        (0xfe, pos[("dupdir", st)] + 150, 2048 * DIRSEC, msf(pos[("dir",)]))]
                     + [(rzk[("eff",)], pos[("dup", st, 4)] + 150, nb(("eff",)))]      # (the XVM1 one, hardly ever used, is read by the load)
                     for st in range(11)],
                    [(rzk[("code", c)], pos[("code", c)] + 150, nb(("code", c))) if ("code", c) in rzk else None for c in range(19)]))
            out += sndpatch.exe_patches(snd_res, snd_sym, sde + struct.pack("<I", len(snd_dir)))
        for key, data, label in items:
            if key in APPENDED:
                if key[0] in ("rsnd", "dupdir"):                # (their contents are known only now)
                    a, x, lab = RDZ_APPEND[apidx[key]]
                    x2 = snd_dir if key[0] == "rsnd" else d
                    assert len(x2) == len(x)
                    RDZ_APPEND[apidx[key]] = (a, x2, lab)
                if key[0] == "g" and key in rzk: out.append((FTABLE + 8 * key[1], ftent(key[1])[:3] + bytes([rzk[key]])))
                elif key[0] == "g": out.append((FTABLE + 8 * key[1], msf(pos[key])))
                continue
            if key == ("snddir",): data = snd_dir
            info.append((pos[key], (d + ahead_area() if AHEAD else d) if key in (("dir",),) or key[0] == "dupdir" else bd if key == ("bossdir",) else hd if key == ("hdir",) else data, label))
            if key[0] == "g" and RDZ and key in rzk:           # --rdz: the game's own file (fallback), byte 3 = copy k
                out.append((FTABLE + 8 * key[1], ftent(key[1])[:3] + bytes([rzk[key]])))
            elif key[0] == "g" and VSPRE and G_SO <= key[1] < G_SO + 11:   # --vspre: k = 0xfd (rdzx.c: the VS screen's copy)
                out.append((FTABLE + 8 * key[1], msf(pos[key])[:3] + b"\xfd"))
            elif key[0] == "g":
                out.append((FTABLE + 8 * key[1], msf(pos[key])))    # file table: MSF only, the size stays
        dirent = msf(pos[("dir",)]) + struct.pack("<I", 2048 * (3 if AHEAD else DIRSEC))   # the loader reads all of it to 0x801fe004
        if VSPRE:                                               # k = 0xfe: rdzx.c copies it when the VS screen fetched it
            assert not AHEAD
            dirent = dirent[:3] + b"\xfe" + dirent[4:]
        bossdirent = msf(pos[("bossdir",)]) + struct.pack("<I", 2048 * DIRSEC)
        if DSR1():
            print("dsr1: variant %s, block %08x-%08x (decoder %d B + model %d B, %d sectors), DSR1 files %d B (base %d B), effects %d B (XVM1 %d B)" % (
                DSR1(), DSRBLK["at"], DSRBLK["at"] + DSRBLK["size"], DSRBLK["used"], len(DSRBLK["model"]), DSRBLK["size"] // 2048,
                sum(size[("dsr", c)] for c in range(19)), sum(len(sprite_file(FASTDIR, c)) for c in range(19)), size[("dsreff",)], len(gamefile(G_EFF1))))
    for sec, (addr, end) in CHUNKS.items():
        b = open(os.path.join(D, "tagload" + sec + ".bin"), "rb").read()
        assert addr + len(b) <= end, f"{sec} too big: {len(b)} > {end - addr}"
        for sym in ("dirent", "bossdirent"):
            assert (s[sym] - FTABLE) % 8 == 0, f"{sym} at {s[sym]:08x} is not reachable as a fake file index"
        for sym, val in (("dirent", dirent), ("bossdirent", bossdirent)):
            if val is not None and addr <= s[sym] < addr + len(b):
                o = s[sym] - addr
                assert b[o:o + 8] == bytes(8)
                b = b[:o] + val + b[o + 8:]
        out.append((addr, b))
    if DEFER() and _exe_read_for_rdz:                    # the functions defer.c hooks at run time start as its copies say
        sec = second_sector()
        for k in range(3):
            w = struct.unpack_from("<6I", sec, 4 + 24 * k)
            assert region.stock_code(w[5], 8, _exe_read_for_rdz) == struct.pack("<2I", *w[:2]) and w[2] == 0x08000000 | ((w[5] + 8) >> 2 & 0x3FFFFFF), hex(w[5])
    jal = lambda t: struct.pack("<I", 0x0C000000 | ((t >> 2) & 0x03FFFFFF))
    out.append((HOOK_AT, jal(s["glue"])))
    out.append((EFFHOOK_AT, jal(s["effglue"])))
    out.append((BOSSHOOK_AT, jal(s["bossfin"])))
    return out


def ovlfile(c, slot):
    """region.ovl's arguments for a character's code overlay: (bytes, file, link address)"""
    p = reloc.path(c, slot)
    return open(p, "rb").read(), "P/P%d/%s" % (2 * slot, os.path.basename(p)), (0x800d1000, 0x80152000)[slot]


def main():
    configure()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    name = args[0] if args else region.DISC
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common", "mtap"))
    import cvc                                          # --cvc: CPU-vs-CPU TEST build (TEAM VERSUS, AI on all objects; *_cvc)
    assert not cvc.from_argv(sys.argv, name) or "--teamvs" in sys.argv, "--cvc needs --teamvs"
    if "--build" in sys.argv or FORCETIER() or (APODLG() and not PREBUILT) or not os.path.exists(os.path.join(D, "tagload.sym")):
        build()
    if APODLG():                                        # patched Apocalypse code (both links) for the relocation tables
        import apodlg
        apodlg.APO_PTR = symbols()["apo_ptr"]          # 0x8001735c (.dbg tail); 8 MB disc: .chunkf_data (XV_APO8)
        assert apodlg.APO_PTR == 0x8001735c or os.environ.get("XV_APO8"), "apodlg: apo_ptr moved"
        _apotab = apodlg.font_files(apodlg.kanji_from(region.FILES))[1]
        for slot, L in ((0, apodlg.P0_BASE), (1, apodlg.P2_BASE)):
            reloc.OVERRIDE[(8, slot)] = region.ovl(lambda b: apodlg.patch_code(b, L, _apotab), *ovlfile(8, slot))
        reloc._cache.pop(8, None); _cf.pop(8, None)
    if "--bisonfx" in sys.argv:                         # 1.5 #24: Bison's afterimages as partner (tools/x15patch.py)
        import x15patch
        for slot in (0, 1):
            reloc.OVERRIDE[(x15patch.BISON, slot)] = region.ovl(x15patch.bison_code, *ovlfile(x15patch.BISON, slot))
        reloc._cache.pop(x15patch.BISON, None); _cf.pop(x15patch.BISON, None)
    optic = "--satpal" in sys.argv and "--nosmeter" in sys.argv
    if optic:
        import satpal
        for slot in (0, 1):
            reloc.OVERRIDE[(1, slot)] = region.ovl(satpal.optic_code, *ovlfile(1, slot))
        reloc._cache.pop(1, None); _cf.pop(1, None)
    if NEWDSM():
        sys.path.insert(0, os.path.join(HERE, "speed"))
        import decode as _decode
        _decode.DSM3, _decode.DSM5 = "--dsm3" in sys.argv, "--dsm5" in sys.argv
    if DSR1():                                          # the tile decoder's dispatch with the 'XVR1' route (nsppatch.patches())
        sys.path.insert(0, os.path.join(HERE, "speed")); import decode as _decode
        _decode.DSR = DSRBLK["at"]
    import mknspdisc
    argv = sys.argv
    sys.argv = [argv[0], name, "--dir=" + FASTDIR, "--tag", "--eff1=" + EFFDEFAULT]
    if region.REGION != "us":                         # the EXE patches are applied below, re-targeted; here only the files
        sys.argv = [argv[0], name, "--dir=" + FASTDIR, "--noexe", "--eff1=" + EFFDEFAULT]
    sys.argv += [a for a in argv if a in ("--nospeed", "--nosound")]   # nsppatch / tagpatch (inside mknspdisc) must see them too
    mknspdisc.main()
    sys.argv = argv
    out = os.path.join(BUILD, name + ".bin")
    lmap = json.load(open(region.LMAP))
    exe_lba, exe_size = lmap[region.EXE]
    dmy_lba, dmy_size = lmap["DMY.DAT"]
    orig = open(region.EXEPATH, "rb").read()
    assert msf(lmap["P/P0/PL00_10.BIN"][0]) == orig[FTABLE + 8 * 3 - EXE_BASE + EXE_HDR:][:4], "file table MSF format"
    touched = set()
    with open(out, "r+b") as f:
        def wr_data(sec, within, data):
            f.seek(sec * 2352 + 24 + within); f.write(data); touched.add(sec)

        def exe_write(addr, data):
            off = addr - EXE_BASE + EXE_HDR
            assert 0 <= off and off + len(data) <= exe_size
            i = 0
            while i < len(data):
                o = off + i; k = 2048 - o % 2048
                wr_data(exe_lba + o // 2048, o % 2048, data[i:i + k]); i += k

        def exe_read(addr, n):
            b = bytearray(); o = addr - EXE_BASE + EXE_HDR; end = o + n
            while o < end:
                k = min(end - o, 2048 - o % 2048)
                f.seek((exe_lba + o // 2048) * 2352 + 24 + o % 2048); b += f.read(k); o += k
            return bytes(b)

        for sec, (addr, end) in CHUNKS.items():           # still the original (dead) code on the nsp+tag disc
            assert exe_read(addr, end - addr) == orig[addr - EXE_BASE + EXE_HDR:end - EXE_BASE + EXE_HDR], sec
        if "--breakfill" in sys.argv:
            for sec, (addr, end) in CHUNKS.items():
                exe_write(addr, struct.pack("<I", 0x0000000D) * ((end - addr) // 4))
                print(f"break-fill {addr:08x}-{end:08x}")
        else:
            import speedpatch                                                   # 1.1 engine speed-ups (stage overlays first:
            def iso_write(path, off, data):                                     #  the battle layout copies the stage files)
                lba, size = lmap[path]; assert off + len(data) <= size
                i = 0
                while i < len(data):
                    k = 2048 - (off + i) % 2048
                    wr_data(lba + (off + i) // 2048, (off + i) % 2048, data[i:i + k]); i += k
            n_ovl = speedpatch.apply_overlays(None, iso_write)
            if n_ovl: print(f"speed: {n_ovl} stage overlay patches")
            if "--st7ko" in sys.argv:                       # 1.4 final: chemical plant (stage 7) explodes on the first KO
                ST7 = "P/P4/STAGE7.BIN"                     #  like the arcade (games/mvc/docs/STAGE_TRANSITION.md): its
                lba7, size7 = lmap[ST7]                     #  handler reads round 0x80042349 in PS1 mode -> read the arcade
                for off in (0x960, 0xb18, 0xf84):           #  KO flag 0x80042372 instead (one-round tag battles)
                    f.seek((lba7 + off // 2048) * 2352 + 24 + off % 2048); old = f.read(4)
                    assert old == struct.pack("<I", 0x80422349), f"st7ko: unexpected word at STAGE7+{off:#x}: {old.hex()}"
                    iso_write(ST7, off, struct.pack("<I", 0x80422372))
                print("st7ko: STAGE7.BIN 3 words (round -> KO trigger)")
            if APODLG():                                    # stock-slot path reads the disc's own PL08 files: same patch
                for slot, pth in ((0, "P/P0/PL08_10.BIN"), (1, "P/P2/PL08_20.BIN")):
                    new = reloc.OVERRIDE[(8, slot)]; old = open(reloc.path(8, slot), "rb").read()
                    lba8, size8 = lmap[pth]; assert size8 == len(new) == len(old)
                    cur = b"".join((f.seek((lba8 + i) * 2352 + 24), f.read(2048))[1] for i in range((size8 + 2047) // 2048))[:size8]
                    assert cur == old, f"apodlg: {pth} on the image is not the disc file"
                    for o in range(0, size8, 4):
                        if new[o:o + 4] != old[o:o + 4]: iso_write(pth, o, new[o:o + 4])
                print("apodlg: PL08_10 / PL08_20 intro calls + text routine + English text table")
            if "--voldef" in sys.argv:                      # issue #5: power-on BGM 3 / SE 5 (the master block 0x800421aa/ab + apply calls)
                VD = [(0x800f00a0, 0xa03021aa, 0x34040003),   # sb s0,0x21aa(at)  -> ori a0,zero,3
                      (0x800f00a8, 0x34040004, 0xa02421aa),   # (jal delay) ori a0,zero,4 -> sb a0,0x21aa(at)  (BGM master = arg = 3)
                      (0x800f00b0, 0xa03021ab, 0x34040005),   # sb s0,0x21ab(at)  -> ori a0,zero,5
                      (0x800f00b8, 0x34040004, 0xa02421ab)]   # (jal delay) ori a0,zero,4 -> sb a0,0x21ab(at)  (SE master = arg = 5)
                for a, old_w, new_w in VD:
                    assert exe_read(a, 4) == struct.pack("<I", old_w), "voldef: unexpected word at %08x" % a
                    exe_write(a, struct.pack("<I", new_w))
                print("voldef: power-on BGM VOLUME 3 / S.E. VOLUME 5 (boot init 0x800f00a0-b8)")
            if "--perfect" in sys.argv:                     # arcade PERFECT rule: always the team branch (main + partner life)
                assert exe_read(0x8003b780, 4) == struct.pack("<I", 0x14400011), "perfect: unexpected word at 0x8003b780"
                exe_write(0x8003b780, bytes(4))
                print("perfect: 0x8003b780 bnez -> nop (PERFECT = whole team undamaged)")
            import x15patch                                 # 1.5 fixes: --txtcap (#11), --glowfix (#10) (tools/x15patch.py)
            for a, old_w, new_w in x15patch.exe_patches(sys.argv):
                assert exe_read(a, 4) == struct.pack("<I", old_w), "x15patch: unexpected word at %08x" % a
                exe_write(a, struct.pack("<I", new_w))
                print("x15patch: %08x %08x -> %08x" % (a, old_w, new_w))
            info = []
            at_lba = {l: n for n, (l, s) in lmap.items()}
            def gamefile(idx, raw=False):                   # raw: a region tree's US code as it is on the image
                ent = exe_read(FTABLE + 8 * idx, 8)
                bcd = lambda x: (x >> 4) * 10 + (x & 15)
                l = (bcd(ent[0]) * 60 + bcd(ent[1])) * 75 + bcd(ent[2]) - 150
                n = struct.unpack_from("<I", ent, 4)[0]; b = bytearray()
                for i in range((n + 2047) // 2048):
                    f.seek((l + i) * 2352 + 24); b += f.read(2048)
                return bytes(b[:n]) if raw else region.finish(at_lba.get(l, ""), bytes(b[:n]))
            global _exe_read_for_rdz, VSPRE_JG, SELECT8
            for i in RAW8: RAW8[i] = gamefile(i)            # (before the entries go to this build's copies)
            _exe_read_for_rdz = exe_read
            if "--vspre" in sys.argv:                   # (2 MB) the jingle's SPU copy goes with the reader's first files
                sys.path.insert(0, os.path.join(HERE, "jingle")); import xvjg
                VSPRE_JG = xvjg.data(f, lmap)
            f.seek(0, 2); img_end = f.tell() // 2352
            pl = patches(dmy_lba, info, gamefile, [lmap["A/A0/SP_PL%02X.NSP" % c][0] for c in range(19)],
                         ftent=lambda i: exe_read(FTABLE + 8 * i, 8), app_lba=img_end)
            import nsppatch, tagpatch, palpatch
            pal = [] if "--nopal" in sys.argv else list(palpatch.patches())     # CLUT fix after a tag
            import aipatch, hudpatch                                            # CPU tag AI, partner life bars
            pal += ([] if "--noai" in sys.argv else list(aipatch.patches())) + ([] if "--nohud" in sys.argv else list(hudpatch.patches()))
            import roundpatch, bgmpatch                                         # single-round matches, arcade-style BGM
            pal += ([] if "--norounds" in sys.argv else list(roundpatch.patches())) + ([] if "--nobgm" in sys.argv else list(bgmpatch.patches()))
            if "--teamvs" in sys.argv and "--nobgm" not in sys.argv:   # TEAM VERSUS: the KO theme switch on stage 0 too
                if region.REGION == "us":                               # (common/bossbgm.py; its words cover bgmpatch's two)
                    sys.path.insert(0, os.path.join(ROOT, "common")); import bossbgm
                    bb = bossbgm.patches("xvsf", exe_read)
                    inb = lambda a: any(b <= a < b + len(d) for b, d in bb)
                    pal = [(a, d) for a, d in pal if not inb(a)] + bb
                else:
                    print(f"bossbgm: region {region.REGION}: TEAM VERSUS stage-0 KO music not patched (US addresses)")
            import padpatch                                                     # default button layout (HP=R1 HK=R2 3P=L1 3K=L2)
            pal += [] if "--nopad" in sys.argv else list(padpatch.patches())
            import diffpatch, balpatch                                          # arcade parity: CPU rank ticker (port bug), round timer 110
            pal += [] if "--norank" in sys.argv else list(diffpatch.rank_patches())   # (CPU tag-rule tuning in diffpatch is NOT applied: not approved)
            pal += [] if "--nobal" in sys.argv else list(balpatch.patches())
            pal += speedpatch.exe_patches()                                     # 1.1 engine speed-ups (upload, quad, frame)
            if DEFER():                                                         # the music's start does not wait for the drive
                import xaplay
                assert xaplay.stock(exe_read), "xaplay: the driver's command 5 is not the original"
                pal += xaplay.patches()
                sys.path.insert(0, os.path.join(ROOT, "common")); import cdlimit    # a lost answer of the drive: two seconds at most
                cdlimit.check_stock("xvsf", orig)
                pal += cdlimit.patches("xvsf")
            other = [(a, a + len(d)) for a, d in list(nsppatch.patches()) + list(tagpatch.patches()) + pal] + RESERVED
            _sp = sorted((a, a + len(d)) for a, d in list(nsppatch.patches()) + list(tagpatch.patches()) + pal)
            for (_a0, _b0), (_a1, _b1) in zip(_sp, _sp[1:]):                    # no two EXE patches may share a byte
                assert _b0 <= _a1, f"EXE patches overlap: {_a0:08x}-{_b0:08x} and {_a1:08x}-{_b1:08x}"
            if region.REGION != "us":
                # every module's assembled US patch, re-targeted to this executable (tools/retarget.py); nsppatch and
                # tagpatch are included here because mknspdisc ran with --noexe
                import retarget
                rt = retarget.Retarget(region.REGION, list(nsppatch.patches()) + list(tagpatch.patches()) + pal)
                pal = rt.run()
                open(os.path.join(BUILD, name + "_retarget.txt"), "w").write("\n".join(rt.report) + "\n")
                other = [(a, a + len(d)) for a, d in pal] + [(region.C(a), region.C(a) + (b - a)) for a, b in RESERVED]
                deadcheck([(a, a + len(d)) for a, d in pal if len(d) >= 32] + list(CHUNKS.values()), orig)
            for addr, data in pal:
                exe_write(addr, data)
                print(f"exe patch (palpatch) {addr:08x}-{addr + len(data):08x} {len(data)} bytes")
            for addr, data in pl:
                for lo, hi in other:
                    assert addr + len(data) <= lo or hi <= addr, f"patch {addr:08x} collides with {lo:08x}-{hi:08x}"
            assert struct.unpack("<I", exe_read(HOOK_AT, 4))[0] == HOOK_ORIG
            assert struct.unpack("<I", exe_read(EFFHOOK_AT, 4))[0] == EFFHOOK_ORIG
            assert struct.unpack("<I", exe_read(BOSSHOOK_AT, 4))[0] == BOSSHOOK_ORIG
            import sndpatch
            if sndpatch.enabled():                              # the words the sound patch replaces are still the game's
                for a, (n, w) in sndpatch.STOCK_WORDS.items():
                    b = exe_read(a, n); assert (b == w) if isinstance(w, bytes) else (hashlib.sha1(b).hexdigest() == w), "sound hook %08x" % a
            for addr, data in pl:
                exe_write(addr, data)
                print(f"exe patch {addr:08x}-{addr + len(data):08x} {len(data)} bytes")
            if "--tagpatch14" in sys.argv:                  # baseline: the tag-hook bytes exactly as on build/xvsf_tag14
                with open(os.path.join(BUILD, "xvsf_tag14.bin"), "rb") as t14:
                    for lo, hi in ((0x80016290, 0x800163b8), (0x8007cc9c, 0x8007cca4), (0x8007ceec, 0x8007cef8)):
                        b14 = bytearray()
                        for i in range(hi - lo):
                            o = lo - EXE_BASE + EXE_HDR + i
                            t14.seek((exe_lba + o // 2048) * 2352 + 24 + o % 2048); b14 += t14.read(1)
                        exe_write(lo, bytes(b14))
                        print(f"tagpatch as on tag14: {lo:08x}-{hi:08x}")
            for c, (lba, data, label) in enumerate(info):
                nsec = (len(data) + 2047) // 2048
                assert dmy_lba <= lba and lba + nsec <= dmy_lba + dmy_size // 2048
                pad = data + b"\0" * (nsec * 2048 - len(data))
                for i in range(nsec):
                    f.seek((lba + i) * 2352); raw = f.read(2352)
                    assert raw[15] == 2 and not raw[18] & 0x20 and not any(raw[24:2072]), "DMY.DAT sector not empty mode 2 form 1"
                    wr_data(lba + i, 0, pad[i * 2048:(i + 1) * 2048])
                print(f"{label}: {len(data)} bytes at lba {lba}, {nsec} sectors")
            print(f"DMY.DAT sectors used: {info[-1][0] + (len(info[-1][1]) + 2047) // 2048 - dmy_lba} of {dmy_size // 2048}")
            if RDZ_APPEND:                                  # --rdz: raw files after the image (+ 150 empty sectors, as MvC)
                f.seek((img_end - 1) * 2352); tmpl = f.read(2352)
                assert tmpl[15] == 2 and not tmpl[18] & 0x20, "rdz: the image's last sector is not mode 2 form 1"
                bcd = lambda x: (x // 10) << 4 | x % 10
                end = RDZ_APPEND[-1][0] + (len(RDZ_APPEND[-1][1]) + 2047) // 2048 + 150
                for l in range(img_end, end):
                    a = l + 150
                    f.seek(l * 2352); f.write(tmpl[:12] + bytes([bcd(a // 4500), bcd(a // 75 % 60), bcd(a % 75), 2]) + tmpl[16:24] + bytes(2328))
                    touched.add(l)
                for lba, data, label in RDZ_APPEND:
                    pad = data + bytes(-len(data) % 2048)
                    for i in range(len(pad) // 2048):
                        wr_data(lba + i, 0, pad[i * 2048:(i + 1) * 2048])
                    print(f"{label}: {len(data)} bytes at lba {lba}, {len(pad) // 2048} sectors (appended)")
                print(f"rdz: image {img_end} -> {end} sectors")
        title = [a for a in sys.argv if a == "--title" or a.startswith("--title=")]
        if title:                                           # optional version line on the main menu (NOT in the default build)
            import titlepatch
            titlepatch.apply(f, lmap, exe_read, exe_write, orig, touched, title[0][8:])
        if "--logo" in sys.argv:                            # "PEPA SOFT HOUSE" boot card (NOT in the default build yet)
            import logopatch
            logopatch.apply(exe_read, exe_write, orig)
            if "--nospeed" not in sys.argv and region.REGION == "us":     # 1.1: second card (fan-patch notice, tools/card2patch.py);
                import card2patch                                           # --nospeed keeps the 1.0.x image
                card2patch.apply(exe_read, exe_write, orig, region.US_FILES)
        EXOPT = "--ex" in sys.argv                          # 1.4: EX OPTIONS + in-battle options (tools/expatch.py)
        TEAMVS = "--teamvs" in sys.argv                     # 1.5: TEAM VERSUS row (common/mtap/mtteam.c; docs/TEAM_VERSUS.md): replaces --vsmenu
        assert not (TEAMVS and "--vsmenu" in sys.argv), "--teamvs replaces --vsmenu"
        VSMENU = "--vsmenu" in sys.argv or TEAMVS           # 1.4 final: VERSUS CPU main-menu row (tools/mtap/mtmenu.h, common/mtap)
        RANDOM = "--random" in sys.argv                     # 1.5: RANDOM stage + hold-START roulette (tools/rndsel.py; docs/RANDOM_SELECT.md)
        assert not RANDOM or VSMENU, "--random needs --vsmenu / --teamvs (its code is in the SELECT.BIN copy)"
        SATPAL = "--satpal" in sys.argv                     # Saturn extra colours (tools/satpal.py; docs/SATPAL.md)
        assert not SATPAL or VSMENU, "--satpal needs --vsmenu / --teamvs (its select code is in the SELECT.BIN copy)"
        assert not VSMENU or (EXOPT and "--mtap" not in sys.argv and "--vscpu" not in sys.argv), "--vsmenu / --teamvs need --ex, replace --mtap / --vscpu"
        if EXOPT:
            assert "--noahead" in sys.argv and "--noskip" not in sys.argv and "--noarcbal" not in sys.argv and not R12() and region.REGION == "us",                 "--ex needs --noahead and the START skip / ARCADE BALANCE module"
            import expatch, skippatch
            expatch.NOFS = "--nofskip" in sys.argv          # 1.4 final: FRAME SKIP row removed, forced OFF (xvex.c EX_NOFS)
            expatch.NOSM = "--nosmeter" in sys.argv         # 1.4 final: SPEED METER row removed (dev/test builds keep it)
            expatch.TRSYNC = "--trsync" in sys.argv or expatch.TRSYNC     # 1.4: attract -> title transition waits for the GPU (stock bug)
            expatch.RDFIX = "--rdfix" in sys.argv or expatch.RDFIX  # #33: non-battle bank loads bypass snddir.c
            expatch.CARD = "--excard" in sys.argv           # (2026-11-24) EX OPTIONS rows in the game's option save (card image +9)
            if expatch.CARD and expatch.TLTITLE is None and os.environ.get("XV_EXCARD8"):   # (set by tools/mkap8disc.py: 8 MB disc)
                expatch.TLTITLE = symbols()["tl_dbg"] + 13
            if VSMENU:
                sys.path.insert(0, os.path.join(HERE, "mtap")); import xvmtap
                expatch.VSMENU = xvmtap.MENU_J
            sys.path.insert(0, os.path.join(HERE, "speed")); import frame as _frame
            _bal = skippatch.build_c(arcbal=True)[1]["arcbal"]
            ex_sym = expatch.apply(exe_read, exe_write, _bal, symbols()["flushcache"], _frame.symbols()["EBV"])
            if "--tagopt" in sys.argv:
                import sndpatch
                assert ex_sym["ex_opt"] == sndpatch.EXOPT, "sound: the TAG option moved"
            if TAGFRAMES():
                import tagframes
                assert ex_sym["ex_opt"] + 2 == tagframes.AFOPT, "tag frames: the ARCADE FRAMES option moved"
            skippatch.GAME_FN = ex_sym["ex_logic"]          # FRAME SKIP MAX runs per logic frame (via the skip module's hook)
            assert skippatch.build_c(arcbal=True)[1]["arcbal"] == _bal
        if "--ach" in sys.argv:                             # built-in achievements (tools/ach, docs/ACHIEVEMENTS.md); last: chains pc0
            sys.path.insert(0, os.path.join(HERE, "ach"))
            if "--achfix" in sys.argv:                      # 1.5: "Last One Standing" = win after losing the 1st pick
                os.environ["XVSF_ACHFIX"] = "1"             # (tools/ach/xvsf/set.py; ach audit 2026-11-21)
            import xvach
            if EXOPT: xvach.EX = ex_sym
            xvach.VSMENU = VSMENU
            xvach.INFMETER = "--infmeter" in sys.argv       # 1.4 final: EX OPTIONS row INFINITE SUPER METER (tools/ach/xvsf/port.c)
            assert not xvach.INFMETER or EXOPT, "--infmeter needs --ex --ach"
            achc = xvach.apply(f, lmap, exe_read, exe_write, orig, touched)
        if "--noskip" not in sys.argv and not R12() and region.REGION == "us":     # 1.3: START skips the end of a match
            import skippatch                                                        # (tools/skippatch.py; chains pc0)
            bal = "--noarcbal" not in sys.argv              # 1.3: ARCADE BALANCE option (tools/arcbalpatch.py, docs/BALANCE.md)
            sk = skippatch.apply(exe_read, exe_write, arcbal=bal)
            if bal:
                import arcbalpatch
                arcbalpatch.apply(f, lmap, touched, sk["bal"], optscreen=not EXOPT, card=ex_sym if EXOPT and "--excard" in sys.argv else None)
            assert "--excard" not in sys.argv or (EXOPT and bal), "--excard needs --ex and ARCADE BALANCE"
        if VSMENU:                                          # VERSUS CPU row: vs CPU core (no multitap) in the EXE string block
            sys.path.insert(0, os.path.join(HERE, "mtap")); import xvmtap
            if TEAMVS:                                      # (the same row, string block + select module + interrupt-stack copy)
                mtc = xvmtap.apply_t(exe_read, exe_write, ex_sym, symbols()["flushcache"])
            else:
                mtc = xvmtap.apply_m(exe_read, exe_write, ex_sym, symbols()["flushcache"])
        if "--mtap" in sys.argv:                            # 1.4: multitap 2-4 players (tools/mtap/xvmtap.py, common/mtap; EXE
            sys.path.insert(0, os.path.join(HERE, "mtap"))  # debug-string block only, checks every word it replaces is stock)
            import xvmtap
            if "--vscpu" not in sys.argv:
                xvmtap.apply(exe_read, exe_write)
            else:                                           # (vs cpu lead) VERSUS vs CPU seats: + a longer SELECT.BIN copy with
                mtc = xvmtap.apply_v(exe_read, exe_write)   # the select module, in the free tail of DMY.DAT; entry 1 -> it
        if VSMENU or ("--mtap" in sys.argv and "--vscpu" in sys.argv):
                sys.path.insert(0, os.path.join(HERE, "mtap")); import xvmtap
                ent = exe_read(xvmtap.FTAB_SELECT, 8)
                bcd = lambda b: (b >> 4) * 10 + (b & 15)
                lba_s = (bcd(ent[0]) * 60 + bcd(ent[1])) * 75 + bcd(ent[2]) - 150
                size_s = struct.unpack_from("<I", ent, 4)[0]
                assert size_s == xvmtap.SEL_SIZE, "vscpu: SELECT.BIN size %d" % size_s
                sel = b"".join((f.seek((lba_s + i) * 2352 + 24), f.read(2048))[1] for i in range((size_s + 2047) // 2048))[:size_s]
                cp = xvmtap.select_copy_m(sel, mtc) if VSMENU else xvmtap.select_copy(sel, mtc)
                if "--tagopt" in sys.argv:
                    import solo
                    cp = solo.apply(cp, ex_sym, exe_read, exe_write)
                    if "--g4" in sys.argv:
                        import xvg4
                        xvg4.install(ex_sym, exe_read, exe_write)
                if RANDOM:                                  # 1.5: RANDOM stage + hold-START roulette (tools/rndsel.py): code in the copy's tail
                    import rndsel
                    n0 = len(cp)
                    cp, rnd_l = rndsel.extend_select(cp, sel)
                    for a, d in rndsel.exe_patches(exe_read, rnd_l):
                        exe_write(a, d)
                    lba_d, size_d = lmap[rndsel.DEB]
                    deb = b"".join((f.seek((lba_d + i) * 2352 + 24), f.read(2048))[1] for i in range((size_d + 2047) // 2048))[:size_d]
                    dp = rndsel.deb_patches(deb)
                    for off, d in dp:
                        for i in range(len(d)):
                            wr_data(lba_d + (off + i) // 2048, (off + i) % 2048, d[i:i + 1])
                    print(f"random: {len(cp) - n0} B at {xvmtap.SEL_BASE + n0:08x} (SELECT.BIN copy tail), rres {rnd_l['rres']:08x}, "
                          f"rroul {rnd_l['rroul']:08x}, EXE {len(rndsel.EXE_WORDS) + 2} patches, DEB.SCR {len(dp)} patches"
                          f"{' RNDTRAP (name slot poison)' if os.environ.get('RNDTRAP') == '1' else ''}")
                if SATPAL:                                  # Saturn extra colours (tools/satpal.py): select code + colours in the
                    import satpal                           # copy's tail, the upload hook in EXE 0x8002de80 + RAM 0x80021bc0..
                    n0 = len(cp)
                    cp, sp_l = satpal.extend_select(cp, sel, symbols()["flushcache"])
                    satpal.check_ram(mtc.get("kcram", []))
                    if optic:
                        flash = satpal.optic_flash(sel)
                        assert ex_sym["ex_end"] <= satpal.OPTIC and satpal.OPTIC + len(flash) <= expatch.RDF_FIX
                        exe_write(satpal.OPTIC, flash)
                    for a, d in satpal.exe_patches(exe_read):
                        exe_write(a, d)
                    print(f"satpal: {len(cp) - n0} B at {xvmtap.SEL_BASE + n0:08x} (SELECT.BIN copy tail), satc {sp_l['satc']:08x}, "
                          f"resident {satpal.RES:08x}-{satpal.RES_END:08x}, EXE {satpal.UPLOAD:08x}")
                jg_n = 0
                if "--vspre" in sys.argv:                   # 2 MB VS-screen prefetch: the jingle copy is a DMY.DAT item (patches())
                    assert "--vscut" not in sys.argv and VSPRE_INFO
                    sys.path.insert(0, os.path.join(HERE, "jingle")); import xvjg, sndpatch
                    if "--vsbg" in sys.argv:                # an 8 MB image: the same copy with the 8 MB mode's VS code
                        SELECT8 = xvjg.extend_select(cp, VSPRE_INFO["jg_lba"], lmap, xvmtap.SEL_BASE, bg=symbols()["tl_dbg"])[0]
                    cp, _jg = xvjg.extend_select(cp, VSPRE_INFO["jg_lba"], lmap, xvmtap.SEL_BASE,
                                                 pre=dict(table=VSPRE_INFO["table"], scr=VSPRE_INFO["scr"], xs=VSPRE_INFO.get("xs"), cshift=VSPRE_INFO.get("cshift"), dir=sndpatch.DIRBUF, dirhi=sndpatch.DIRBUF + sndpatch.DIRSIZE,
                                                          flushcache=symbols()["flushcache"]))
                elif "--vscut" in sys.argv or "--vsbg" in sys.argv:   # VS jingle from SPU RAM (tools/jingle/xvjg.py, docs/JINGLE.md):
                    sys.path.insert(0, os.path.join(HERE, "jingle")); import xvjg       # --vscut: the loader at the jingle start;
                    jg_d = xvjg.data(f, lmap); jg_n = (len(jg_d) + 2047) // 2048          # --vsbg (8 MB recipe): stock VS sequence, the
                    jg_lba = dmy_lba + dmy_size // 2048 - jg_n                          # 8 MB module reads the battle's files meanwhile
                    cp, _jg = xvjg.extend_select(cp, jg_lba, lmap, xvmtap.SEL_BASE,     # (a 2 MB machine: the stock XA jingle).
                                                 bg=symbols()["tl_dbg"] if "--vsbg" in sys.argv else None)
                    jg_pad = jg_d + bytes(jg_n * 2048 - len(jg_d))
                    for i in range(jg_n):
                        f.seek((jg_lba + i) * 2352); raw = f.read(2352)
                        assert raw[15] == 2 and not raw[18] & 0x20 and not any(raw[24:2072]), "vscut: DMY.DAT sector not empty"
                        wr_data(jg_lba + i, 0, jg_pad[i * 2048:(i + 1) * 2048])
                nsec = (len(cp) + 2047) // 2048
                lba_c = dmy_lba + dmy_size // 2048 - nsec - jg_n  # the tail of DMY.DAT (the hack's items fill it from the front)
                assert info and info[-1][0] + (len(info[-1][1]) + 2047) // 2048 <= lba_c, "vscpu: DMY.DAT tail not free"
                pad = cp + bytes(nsec * 2048 - len(cp))
                for i in range(nsec):
                    f.seek((lba_c + i) * 2352); raw = f.read(2352)
                    assert raw[15] == 2 and not raw[18] & 0x20 and not any(raw[24:2072]), "vscpu: DMY.DAT sector not empty"
                    wr_data(lba_c + i, 0, pad[i * 2048:(i + 1) * 2048])
                exe_write(xvmtap.FTAB_SELECT, msf(lba_c) + struct.pack("<I", len(cp)))
                print(f"vscpu: SELECT.BIN copy {len(cp)} B (module {len(mtc['ovl'][1])} B at {xvmtap.SEL_END:08x}) at lba {lba_c}, {nsec} sectors")
                if VSMENU and "--ach" in sys.argv:              # the achievement sync code's module, over the old SELECT.BIN's start
                    xvach.sync_module(f, lmap, exe_read, exe_write, touched, achc, os.path.splitext(out)[0])
        if "--meter" in sys.argv:                           # TEST BUILDS ONLY: on-screen speed meter (tools/meterpatch.py)
            import meterpatch
            meterpatch.apply(exe_read, exe_write)
        if "--dq" in sys.argv:                              # 1.5 speed engine stage 1 (tools/speed15/s15.py): last, on the finished EXE
            assert EXOPT, "--dq needs --ex (it chains EX OPTIONS' idle callback EBV+12)"
            sys.path.insert(0, os.path.join(HERE, "speed15")); import s15
            dq_out, dq_sym = s15.patches(exe_read, (["--pops-force"] if os.environ.get("POPS_FORCE") else []) + (["--dsr"] if DSR1() else []) + (["--dsm5"] if "--dsm5" in sys.argv else []))
            for a, d in dq_out:
                exe_write(a, d)
            print(f"dq: {len(dq_out)} patches, draw range used {dq_sym['used']} bytes, dq_idle {dq_sym['dq_idle']:08x}, DQDATA {s15.DQDATA:08x}{' POPS_FORCE' if os.environ.get('POPS_FORCE') else ''}")
        if "--sprkick" in sys.argv:                         # sprites drawn while the CPU builds the rest; --dq frees a part of its space
            sys.path.insert(0, os.path.join(HERE, "speed")); import sprkick
            print("sprkick: %d patches" % len(sprkick.install(exe_read, exe_write)))
        clear = [0x801FD004] if NEWDSM() and any(x.startswith("--solo-frames=") for x in sys.argv) else []
        if "--rdz" in sys.argv:                              # the sound directory of another build would pass its own check
            import sndpatch; clear.append(sndpatch.DIRBUF)
        if clear:                                           # words in upper RAM that may survive until the game starts
            sys.path.insert(0, os.path.join(HERE, "..", "common")); import bootclear, solo
            old = bootclear.apply(exe_read, exe_write, EXE_BASE - EXE_HDR, solo.BOOTCLEAR, clear)
            assert solo.CACHE + 4 == 0x801FD004
            print(f"bootclear: {[hex(a) for a in clear]}, pc0 {solo.BOOTCLEAR:08x} (was {old:08x})")
        for sec in sorted(touched):
            f.seek(sec * 2352); raw = bytearray(f.read(2352))
            fix_sector(raw)
            f.seek(sec * 2352); f.write(raw)
    if DSR1() == "dlu":
        import xvfit
        room = xvfit.require_fast_capacity(xvfit.read_dir(out))
        print(f"DSR1: all-DSR1 fallback fits every stage with at least {room} bytes free")
    print(f"touched {len(touched)} more sectors -> {out}")
    if "--chd" in sys.argv:
        subprocess.check_call([CHDMAN, "createcd", "-i", os.path.join(BUILD, name + ".cue"), "-o", os.path.join(BUILD, name + ".chd"), "-f"], stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    import hackver; hackver.check(sys.argv)                             # (tools/mkap8disc.py draws the line itself)
    main()
