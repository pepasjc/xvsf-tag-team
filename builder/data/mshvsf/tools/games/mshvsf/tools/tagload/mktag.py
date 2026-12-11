"""Build the MSHvSF tag-hack disc (SLUS-00793).

    python mktag.py [name] [--chd] [--nospeed] [--noahead] [--meter] [--meteron] [--stockmeter] [--title=TEXT] [--ach] [--noskip]      -> games/mshvsf/build/<name>.bin/.cue (+ .chd)
    --ach: built-in achievements (games/mshvsf/tools/ach, docs/ACHIEVEMENTS.md); without it the output is unchanged
    --noskip: no START skip of the end of a match (games/mshvsf/tools/skip/mshskip.py; default on since 1.0)
    --cyswap: post-boss scene fix (P1 partner on point at the final KO; games/mshvsf/tools/gameplay/cyswap.py)
    --exopt [--frameskip] [--stageanim] [--achpop] [--fpsmeter]: 1.1 options (EX OPTIONS menu item, pause-menu rows;
             games/mshvsf/tools/gameplay/exopt.py; needs --meter, --achpop needs --ach); without them the output is unchanged
    --mcfix: tag battles kill the arena copy of the meter magic after installing it (battle-init MCOPY skips them)
    --cyberfix: (1.0 bug) bench P1's partner before the post-Cyber-Akuma load (tools/skip/mshskip.py cyfix_patch)
    --arcbal: (with --exopt) EX OPTIONS row ARCADE BALANCE OFF / ON, default OFF: arcade meter / block meter / counter-hit /
             per-character defence (tools/gameplay/arcbal.py, work/arcbal/MSH_REPORT.md); without it the output is unchanged
    --exsc: (1.2, with --arcbal) the stock PS1 EX super cancel (super -> super chaining, its background colour and damage
             scaling) in tag battles while ARCADE BALANCE is OFF (tools/gameplay/exsc.py, docs/BALANCE.md, GitHub #26)
    --infmeter: (with --exopt) EX OPTIONS row INFINITE SUPER METER OFF / ON, default OFF: ON = the stock hidden EX OPTION
             HYPER COMBO GAUGE FULL (supers spend the meter, it refills while not in a super); achievements never unlock while ON (tools/gameplay/exopt.py im_d, tools/ach/port.c PORT_INFBYTE)
    --nori: (1.1) Norimaro selectable: grid links + SHORT CUT bound + grid icon built from his portrait on the user's disc
             (tools/gameplay/norimaro.py, docs/NORIMARO.md); without it the output is unchanged
    --norijp [--noriarc=SET.zip|PARENT.zip]: (1.2) Norimaro's QCF+KK hyper (21 hits, bath tub, end text) and taunt balloon
             as in the Japanese game (tools/gameplay/norijp.py, docs/RESTORE12.md); with the user's arcade set the
             balloon / hyper text are the arcade's English ones (new SP_PL11 frames), else the disc's Japanese ones
    --endjp: (1.2) the Mech-Zangief / Dark Sakura / Shadow endings as in the Japanese game with English text (END.ARC:
             region loads of the ending code, SP_END1 partly re-encoded DSM1, text + scenes in the freed tail;
             tools/gameplay/endjp.py, docs/RESTORE12.md); without it the output is unchanged
    --dsm2:  (1.3 TEST images, branch dsm2) the DSM2 sprite codec in the place of DSM1: tiers 6-9 are the DSM2 files
             (`common/dsp/dsm2tier.py tiers mshvsf`), the DSM2 decoder takes the EXE ranges of the DSM1 one (common/dsp/
             dsm2patch.py), SP_END1 (--endjp) is coded DSM2 too.  The loader, its planner, the tier costs' rate and the
             sound budget are the 1.2 ones.  Without the flag the output is unchanged
    --sndverify: every SPU upload of the sound module read back + repeated until it matches (tools/snd/snd.c SNDVFY)

Copies disc/mshvsf.bin and changes it in place (same file positions, same sizes):
  * DMY.DAT (37 MB of padding, never read) gets the new data: the loader blob, then per character
    PLxx_10.A0 + its relocation table, and the DSM1 sprite file (games/mshvsf/work/dsp/dsm/).
  * SLUS_007.93: loader glue + hook (tools/tagload), gameplay switch + version line (tools/gameplay),
    DSM1 decoder (common/dsp/dsmpatch.py), speed modules a0mem + parse (tools/speed).
  * OPDEMO.BIN: the version-line hook word.
EDC/ECC of every changed sector is recomputed.

    python mktag.py --ram     print the EXE patches only (for the emulator harness: apply_ram)
"""
import os, sys, struct, shutil, subprocess, json, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT = os.path.abspath(os.path.join(GAME, "..", ".."))
sys.path[:0] = [HERE, os.path.join(GAME, "tools"), os.path.join(GAME, "tools", "gameplay"),
                os.path.join(GAME, "tools", "speed"), os.path.join(ROOT, "tools"), os.path.join(ROOT, "common", "dsp")]
import importlib.util
def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m); return m
reloc = _load("msh_reloc", os.path.join(GAME, "tools", "reloc.py"))      # (XvSF has its own tools/reloc.py)
import toolenv
from mkdisc import fix_sector                    # XvSF tools/mkdisc.py (EDC/ECC)
import allpatches, a0mem, parse as parsemod
from pepa.engines.capcom_dsp import dsmpatch
import ahead as aheadmod                          # decode-ahead (tools/speed/ahead.py), default on, --noahead
import meter as metermod                          # on-screen speed meter (tools/speed/meter.py), --meter
sys.path.insert(0, os.path.join(GAME, "tools", "snd"))
import sndbank, sndbuild                 # full sound banks for every character (tools/snd, v10)
sys.path.insert(0, os.path.join(GAME, "tools", "logo"))
import mshcards                                   # boot cards: PEPA SOFT HOUSE + fan-patch notice (tools/logo, v10), --nologo
# (--nodsh used to load common/dsp/dsmpatch.py + dsmdec.S from git HEAD, frozen against work in progress of the
# DSH1 port; the decoder now comes from the pinned pepa package, which cannot drift)

GCC = toolenv.mips_prefix()
CF = ["-mips1", "-G0", "-mno-abicalls", "-fno-pic"]
SRC_BIN = os.path.join(GAME, "disc", "mshvsf.bin")
LBA = json.load(open(os.path.join(GAME, "work", "lba_map.json")))
FILES = os.path.join(GAME, "work", "loader", "files")
DSM = os.path.join(GAME, "work", "dsp", "dsm")
DSH = os.path.join(GAME, "work", "dsp", "dsh")                  # strong tier (common/dsp DSH1), optional
DSHFAST = "--dshfast" in sys.argv        # (research, branch c13dec) H8 model layout (tools/speed/dshfast/dsh2.py conv dsh dsh2
if DSHFAST:                              # for every DSH tier) + its decoder dsh7dec.S (dsh2.py bin); the meter moves behind it
    DSH = os.path.join(GAME, "work", "dsp", "dsh2")
TIERDIRS = [DSH + "_cut", DSH] + [DSH + "_hot%d" % n for n in (4, 8, 16, 32)] + [DSM] + [os.path.join(GAME, "work", "dsp", f"dsm_hot{n}") for n in (16, 32, 64)]
NCOST = (len(TIERDIRS) + 2) & ~1                                 # u16 costs per record (NT, padded to even: tagload.c)
assert NCOST == len(TIERDIRS) + 2, "the cost array's pad entry holds the A0 copy mask (tagload.c A0COPY)"
DSMT = 6                                                         # index of the plain DSM1 tier (always present)
DSHDEC = os.path.join(DSH, "dshdec.bin")                         # its decoder, linked at 0x801fe200
USE_DSH = "--nodsh" not in sys.argv
DSM2 = "--dsm2" in sys.argv                # (1.3 test) DSM2 files + decoder in the place of DSM1 (common/dsp/dsm2tier.py)
if DSM2:
    import dsm2patch
    _d2 = os.path.join(GAME, "work", "dsp", "dsm2")
    assert os.path.exists(os.path.join(_d2, "stats.json")), "no DSM2 tier files: uv run python common/dsp/dsm2tier.py tiers mshvsf"
    TIERDIRS[DSMT:] = [_d2] + [_d2 + "_hot%d" % n for n in (16, 32, 64)]
L2G = "--l2g" in sys.argv                    # (mshvsf 1.1, mshspeed) packed sec1 (G2) + g2get, games/mshvsf/tools/l2/l2.py
if L2G:
    sys.path.insert(0, os.path.join(GAME, "tools", "l2"))
    import l2 as l2mod
    L2IMG = l2mod.image()                    # (G2AT, image bytes, RAM block size)
BUILD = os.path.join(GAME, "build")
EXE_BASE, EXE_HDR = 0x80010000, 0x800
ARENA = 0x80087e10
HOOK = 0x8002af50
HOOK_ORIG = (4, "4df62781b2eb668d00b9d35c760e2407d171c746")       # stock words at HOOK (count, SHA-1: the source carries no game code)
NCHAR = 0x17
NORI_ARGV = None                         # main() sets its argv here (mkap8 / the builder call main() with their own lists)
_nori = {}


def nori_cfg():
    """(1.2, --norijp) -> (on, Ext or None): Norimaro's Japanese hyper / taunt (tools/gameplay/norijp.py); Ext = the
    English frames from --noriarc=SET.zip|PARENT.zip.  Installs the patched PL11_10/_20.A0 as reloc's input once."""
    argv = NORI_ARGV if NORI_ARGV is not None else sys.argv
    key = tuple(a for a in argv if a == "--norijp" or a.startswith("--noriarc="))
    if key in _nori: return _nori[key]
    on = "--norijp" in argv
    arc = next((a.split("=", 1)[1].split("|") for a in argv if a.startswith("--noriarc=")), None)
    assert not arc or on, "--noriarc needs --norijp"
    ext = None
    if on:
        import norijp
        if arc: ext = norijp.english(arc, open(os.path.join(GAME, "work", "dsp", "files", "SP_PL11.DSP"), "rb").read())
        a10, a20 = (norijp.a0_patch(open(reloc.path(norijp.NORI, s), "rb").read(), ext) for s in ("10", "20"))
        reloc._cache[norijp.NORI] = reloc.Reloc(norijp.NORI, a10, a20)
    else:
        reloc._cache.pop(0x11, None)
    _nori.clear(); _nori[key] = (on, ext)
    return on, ext


def stock_dsp(c):
    """the sprite file the loader reads as the stock tier (game file table): SP_PL11 + the --noriarc frames"""
    d = open(os.path.join(GAME, "work", "dsp", "files", f"SP_PL{c:02X}.DSP"), "rb").read()
    on, ext = nori_cfg()
    return ext.apply(d) if ext and c == 0x11 else d


def build_blob():
    shrink = next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--testshrink=")), 0)
    xdef = " -DMCFIX" if "--mcfix" in sys.argv else ""         # (mshvsf 1.1) MCOPY stale-arena fix, tagload.c
    xdef += " -DMRAM_AT=0x%xu" % metermod.MRAM if DSHFAST else ""  # (research) the meter's RAM part behind the H8 decoder
    xdef += "" if "--noa0copy" in sys.argv else " -DA0COPY"      # (1.2 load time) A0 + sprites in one read (layout())
    xdef += " -DPSTALL=1" if "--pstall" in sys.argv else ""   # (mshvsf 1.1, mshspeed) partners' kind-6 in SPU always (RAM -> tiers)
    xdef += " -DHERO" if "--hero" in sys.argv else ""         # (mshvsf 1.2) HERO BATTLE (mode 5) loads full partners too
    xdef += " -DPLANOPT -DFDEDUP" if DSM2 else ""                     # (1.3 test) the cheapest plan that fits, tagload.c
    l2def = ""
    if L2G:                                                      # (mshvsf 1.1, mshspeed) packed frame groups, tools/l2
        l2def = " -DL2G -DG2AT=0x%x" % L2IMG[0]
        xdef += " -DL2G -DG2AT=0x%xu -DL2WORDS=%d" % (L2IMG[0], len(L2IMG[1]) // 4)
        if os.environ.get("POPS_FORCE"): xdef += " -DPOPS_FORCE"   # TEST builds: the loader acts as on PS2 POPS (no L2)
    for c in ("gcc -Os -ffreestanding -msoft-float -Wall -DREGION_SHRINK=%d%s -c tagload.c -o tagload.o" % (shrink, xdef),
              "gcc -c%s glue.S -o glue.o" % (l2def if L2G else "")):
        p = c.split(); subprocess.check_call([GCC + p[0]] + CF + p[1:], cwd=HERE)
    rdz_object(GCC, CF, HERE)
    sndbuild.objects(GCC, CF, HERE)
    subprocess.check_call([GCC + "ld", "-T", "link.ld", "glue.o", "tagload.o", "snd.o", "rdz.o", "-o", "tagload.elf"], cwd=HERE)
    for sec in (".glue", ".heapcap", ".blob", ".rdloop", ".rdent"):
        subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", sec, "tagload.elf", "tagload" + sec + ".bin"], cwd=HERE)
    sym = {}
    for l in subprocess.check_output([GCC + "nm", "-n", "tagload.elf"], cwd=HERE).decode().splitlines():
        p = l.split()
        if len(p) == 3: sym[p[2]] = int(p[0], 16) & 0xFFFFFFFF
    glue = open(os.path.join(HERE, "tagload.glue.bin"), "rb").read()
    heapcap = open(os.path.join(HERE, "tagload.heapcap.bin"), "rb").read()
    assert sym["heapcap"] == 0x80010df8 and sym["heapcap_end"] <= 0x80010e90
    blob = open(os.path.join(HERE, "tagload.blob.bin"), "rb").read()
    assert sym["glue"] == 0x80013580 and sym["glue_end"] <= 0x800136e0, "glue outside its range"
    assert blob[:4] == struct.pack("<I", 0x08000000 | ((sym["tl_main"] >> 2) & 0x3FFFFFF))
    assert ARENA + len(blob) < 0x80091e00
    build_blob.rd = rd_sections(sym, lambda sec: open(os.path.join(HERE, "tagload" + sec + ".bin"), "rb").read())
    return glue + b"", blob, sym, heapcap


# ---- (1.2 load time, docs/LOADTIME12.md) compressed stock files: RD rewritten in place (glue.S .rdloop / .rdent), the
# blob's rdz.c decodes the copies (lzb.py) in place.  --norz: no copies (the RD rewrite stays: same reads as stock).
RD_AT, RD_N = 0x80024444, 0x150          # the stock read loop 0x80024444-0x80024504, 0x80024504-0x80024554 (kept), RD
RD_ORIG = "ae1de1f5ef410c4355fdd5ea5e016ae9dfb8efb5"   # SHA-1 of the stock bytes 0x80024444-0x80024594
RZ_NAMES = ["FACE.TEX"] + ["BG%s.ARC" % x for x in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "A", "B", "0_R", "0_L", "0_G")]
FTAB_AT = 0x800247dc


def rdz_object(GCC, CF, cwd):
    """tools/tagload/rdz.c -> rdz.o in cwd (both blobs link it; -O2: the decoder runs for every stage)"""
    subprocess.check_call([GCC + "gcc"] + CF + ["-O2", "-ffreestanding", "-msoft-float", "-Wall", "-c",
                          os.path.join(HERE, "rdz.c"), "-o", "rdz.o"], cwd=cwd)


def rd_sections(sym, sec):
    """the RD rewrite (glue.S): [(address, bytes)], checked against its range"""
    lo, ent = sec(".rdloop"), sec(".rdent")
    assert sym["rdloop_end"] <= 0x80024504 and sym["rdent_end"] <= 0x80024594, "RD rewrite outside the stock RD"
    return [(0x80024444, lo), (0x80024554, ent)]


def rz_files(exe):
    """[(ftab index, name, lzb.pack dict)] for RZ_NAMES (cached by content in work/rzcache, the encoder takes ~1 s a file)"""
    import lzb
    cache = os.path.join(ROOT, "work", "rzcache"); os.makedirs(cache, exist_ok=True)
    o = FTAB_AT - EXE_BASE + EXE_HDR
    inv = {}
    for i in range(0x120):
        m = exe[o + 8 * i:o + 8 * i + 4]
        if m[3] or not m[0] | m[1] | m[2]: continue
        u = lambda b: (b >> 4) * 10 + (b & 15)
        inv.setdefault(u(m[0]) * 4500 + u(m[1]) * 75 + u(m[2]) - 150, i)
    out = []
    src = open(SRC_BIN, "rb")
    for nm in RZ_NAMES:
        l, n = LBA[nm]
        idx = inv[l]
        assert struct.unpack_from("<I", exe, o + 8 * idx + 4)[0] == n, nm
        raw = b""
        for k in range((n + 2047) // 2048):              # the bytes the stock read writes: whole sectors
            src.seek((l + k) * 2352 + 24); raw += src.read(2048)
        key = os.path.join(cache, hashlib.sha1(raw).hexdigest() + ".lzb")
        if os.path.exists(key):
            b = open(key, "rb").read(); soff, dlen = struct.unpack_from("<2I", b); p = dict(file=b[8:], soff=soff, dlen=dlen)
            p["guard"] = lzb.guard(p["file"][soff:len(p["file"]) - (len(raw) - dlen)])
        else:
            p = lzb.pack(raw)
            assert p, "%s: not decodable in place" % nm
            open(key + ".tmp", "wb").write(struct.pack("<2I", p["soff"], p["dlen"]) + p["file"]); os.replace(key + ".tmp", key)
        f = p["file"]
        assert len(f) % 2048 == 0 and len(f) <= len(raw) and lzb.decompress_n(f[p["soff"]:len(f) - (len(raw) - p["dlen"])], p["dlen"]) + f[len(f) - (len(raw) - p["dlen"]):] == raw
        assert p["guard"] < 0x10000, nm
        out.append((idx, nm, p))
    return out


def msf(lba):
    b = lambda x: (x // 10) << 4 | x % 10
    l = lba + 150
    return bytes([b(l // 4500), b(l // 75 % 60), b(l % 75), 0])


def a0_file(c):
    if c == 0x11: nori_cfg()                     # (1.2 --norijp) reloc's input = the patched PL11_10/_20.A0
    r = reloc.get(c)
    tab = r.table()
    a = r.a + bytes(-len(r.a) % 4)
    for base in (0x800bc000 + 0x123450, 0x800bc000 + 0x8c008, 0x800bc000 + 0x3a0):     # check the C model on this char
        f = base - 0x1c
        if r.safe(f):
            assert reloc.apply_table(r.a, tab, f) == r.relocate(f), (c, hex(base))
    iv = r.forbidden()
    assert len(iv) <= 1 and all(lo < hi for lo, hi in iv), (c, iv)
    a = sndbank.patch_a0(c, r.a) + a[len(r.a):]       # section 3 = the reordered level-0 sound bank (same size)
    return a + tab, len(r.a), (iv[0] if iv else (0, 0))


def codefp(a0):
    """DSP offset from the file start: (main, partner).  Main = stock 0x8002a564 rounding with the kind-6 bytes that
    stay in RAM after 0x8008006c stashes the pixels in SPU (set size - pixel section); partner = whole set in RAM."""
    n, = struct.unpack_from("<I", a0); assert n == 3
    s1 = struct.unpack_from("<I", a0, 8)[0]; o2, s2 = struct.unpack_from("<2I", a0, 12)
    kind, off0, off1 = struct.unpack_from("<3I", a0, o2); assert kind == 6
    kept = s2 - (off1 - off0)
    r = lambda x: 0x1c + (((x >> 3) + 1) << 3)
    return r(s1 + kept), r(s1 + s2)


HEAPHOOK = 0x8002aa38
HEAPHOOK_ORIG = (2, "34dbc3b7cef77557b4c7b862716ccfda346fab65")   # move a0,s1 ; jal 0x80020fe4 (count, SHA-1)


def dsm2_ahead(ap):
    """decode-ahead takes its cycles-per-byte rate from the codec magic of the pixel section (ahead.S: DSH1 96, DSM1 36,
    else RLE 14): in a DSM2 image the compare is with 'DSM2' (same rate)"""
    old = struct.pack("<2I", 0x3c0b314d, 0x356b5344)       # li $t3, 'DSM1'
    new = struct.pack("<2I", 0x3c0b324d, 0x356b5344)       # li $t3, 'DSM2'
    assert sum(d.count(old) for a, d in ap) == 1, "ahead: the DSM1 rate compare moved"
    return [(a, d.replace(old, new)) for a, d in ap]


def exe_patches(sym, glue, blob_ent, title, speed, heapcap, mparts=None, stockmeter=False):
    """mparts = tools/speed/meter.py parts() when the meter is built in.  stockmeter: the stock game + the loader glue
    (its blob declines every battle) + the battle-init tail + the meter only (A/B gauge disc)"""
    jal = lambda t: 0x0C000000 | ((t >> 2) & 0x03FFFFFF)
    o = sym["blobent"] - 0x80013580
    glue = glue[:o] + blob_ent + glue[o + 8:]
    bnez = 0x14400000 | ((0x8002afe0 - (HOOK + 8 + 4)) >> 2) & 0xFFFF      # bnez v0 at HOOK+8 -> 0x8002afe0
    out = [(HOOK, struct.pack("<4I", jal(sym["glue"]), 0x27a40018, bnez, 0)), (0x80013580, glue)]
    if L2G and not stockmeter:                   # gate + the sec1 reader sites (stock words checked on the stock EXE)
        sx = open(os.path.join(GAME, "disc", "SLUS_007.93"), "rb").read()
        l2p, l2gsym = l2mod.exe_patches(L2IMG[0], lambda a, n: sx[a - EXE_BASE + EXE_HDR:a - EXE_BASE + EXE_HDR + n])
    msyms = mparts[2] if mparts else None
    if mparts:
        out += mparts[0]
    if stockmeter:
        import tagmode
        out += tagmode.patches(tail=msyms["mcopy"])
    else:
        out += [(HEAPHOOK, struct.pack("<2I", jal(sym["heapcap"]), 0)), (0x80010df8, heapcap)]
        out += build_blob.rd
        out += allpatches.patches(title, msyms)
        out += dsm2patch.patches("mshvsf") if DSM2 else dsmpatch.patches("mshvsf")
        if speed:
            out += a0mem.patches() + parsemod.patches()
            if "--noahead" not in sys.argv:
                ap = aheadmod.patches()
                if DSM2: ap = dsm2_ahead(ap)
                if L2G: ap = l2mod.ahead_patch(ap, l2gsym)
                out += ap
        if L2G:
            out += l2p
    # no two patches may overlap
    iv = sorted((a, a + len(d)) for a, d in out)
    for (a, b), (c, d) in zip(iv, iv[1:]):
        assert b <= c, f"patch overlap {a:08x}-{b:08x} / {c:08x}-{d:08x}"
    return out


class Img:
    def __init__(self, path):
        self.f = open(path, "r+b"); self.touched = set()

    def rsec(self, l):
        self.f.seek(l * 2352 + 24); return self.f.read(2048)

    def wbytes(self, lba, off, data):
        for i in range(len(data)):
            o = off + i
            self.f.seek((lba + o // 2048) * 2352 + 24 + o % 2048); self.f.write(data[i:i + 1])
            self.touched.add(lba + o // 2048)

    def rbytes(self, lba, off, n):
        out = bytearray()
        for i in range(n):
            o = off + i
            self.f.seek((lba + o // 2048) * 2352 + 24 + o % 2048); out += self.f.read(1)
        return bytes(out)

    def wsectors(self, lba, data):
        data = data + bytes(-len(data) % 2048)
        for i in range(len(data) // 2048):
            self.f.seek((lba + i) * 2352)
            raw = bytearray(self.f.read(2352))
            assert raw[18] & 0x20 == 0, "not a form-1 sector"
            raw[24:24 + 2048] = data[i * 2048:(i + 1) * 2048]
            self.f.seek((lba + i) * 2352); self.f.write(raw); self.touched.add(lba + i)

    def extend(self, start, n):
        self.f.seek((start - 1) * 2352); tmpl = bytearray(self.f.read(2352))
        assert tmpl[15] == 2 and not tmpl[18] & 0x20, "last sector is not mode 2 form 1"
        b = lambda x: (x // 10) << 4 | x % 10
        for i in range(n):
            l = start + i + 150
            sec = bytearray(tmpl[:12] + bytes([b(l // 4500), b(l // 75 % 60), b(l % 75), 2]) + tmpl[16:24] + bytes(2048 + 280))
            self.f.seek((start + i) * 2352); self.f.write(sec); self.touched.add(start + i)

    def fix(self):
        for l in sorted(self.touched):
            self.f.seek(l * 2352); raw = bytearray(self.f.read(2352))
            fix_sector(raw); self.f.seek(l * 2352); self.f.write(raw)
        self.f.close()


COPYSEC = {}


def a0copy_tiers(c):
    """tiers of file character c with an A0 copy in front (a0copy.json: the ones the planner picks in >= 1 % of loads)"""
    p = os.path.join(HERE, "a0copy.json")
    if not os.path.exists(p): return set(range(len(TIERDIRS)))
    return set(json.load(open(p)).get("%02x" % c, []))


def NORI_ARGV_OR_SYS():
    return NORI_ARGV if NORI_ARGV is not None else sys.argv


def layout():
    """[(key, bytes)] for DMY.DAT, plus the directory entries"""
    items = []
    chars = {}
    nori_on, nori_ext = nori_cfg()
    for c in range(NCHAR):
        a0, a0size, iv = a0_file(c)
        tiers = []
        for t, d in enumerate(TIERDIRS):
            p = os.path.join(d, f"SP_PL{c:02X}.DSP")
            tiers.append(open(p, "rb").read() if os.path.exists(p) and (t >= DSMT or USE_DSH) else None)
        if nori_ext and c == 0x11:               # (1.2 --noriarc) the English frames in every tier file (norijp.Ext)
            tiers = [nori_ext.apply(x) if x else None for x in tiers]
            items.append((("nori_sp",), stock_dsp(c)))      # the stock tier: the game's file table entry -> this copy
        if L2G:                                  # sec1 packed in every tier file (the stock RLE tier stays stock)
            stock = stock_dsp(c)
            utiers = tiers                       # (1.2) PS2 POPS: tagload.c l2unpack rebuilds these (l2.pops_info)
            tiers = [l2mod.pack_tier(x, stock) if x else None for x in tiers]
        assert tiers[DSMT], f"no DSM1 file for {c:02X}"
        chars[c] = dict(a0=a0, a0size=a0size, iv=iv, tiers=tiers, codefp=codefp(a0))
        if L2G: chars[c]["pops"] = [l2mod.pops_info(x, u) if x else None for x, u in zip(tiers, utiers)]
        cp = a0 + bytes(-len(a0) % 2048) if "--noa0copy" not in NORI_ARGV_OR_SYS() else b""
        assert len(cp) > max(codefp(a0)) or not cp       # the sprites move DOWN to their place (tagload.c A0COPY)
        chars[c]["a0copy"] = {t for t, x in enumerate(tiers) if x and cp and t in a0copy_tiers(c)}
        COPYSEC[c] = len(cp) // 2048
        items += [(("a0", c), a0)] + sndbuild.items([c]) + [(("ta", c, t), (cp if t in chars[c]["a0copy"] else b"") + x)
                                                            for t, x in enumerate(tiers) if x]
        # (sound bank level files between the A0 and the sprite files: read only by battles that need them)
    return items, chars


def main(argv):
    global NORI_ARGV
    NORI_ARGV = list(argv)
    name = next((a for a in argv[1:] if not a.startswith("--")), "mshvsf_tag")
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "common", "mtap"))
    import cvc                            # --cvc: CPU-vs-CPU TEST build (TEAM VERSUS, AI on all objects; *_cvc)
    assert not cvc.from_argv(argv, name) or "--teamvs" in argv, "--cvc needs --teamvs"
    title = next((a.split("=", 1)[1] for a in argv if a.startswith("--title=")), allpatches.menuversion.DEFAULT)
    speed = "--nospeed" not in argv
    stockmeter = "--stockmeter" in argv
    if "--hero" in argv:         # (1.2) tag rules in HERO BATTLE (tools/gameplay/tagmode.py build_hero + tagload.c HERO)
        assert "--meter" in argv, "--hero: the tagmode stub falls through into the meter's MCOPY (needs --meter)"
        allpatches.tagmode.HERO = True
    if "--vscut" in argv or "--vsbg" in argv or "--vspre" in argv:   # VS jingle from SPU RAM (tools/jingle/mshjg.py, docs/JINGLE.md):
        sys.path.insert(0, os.path.join(GAME, "tools", "jingle")); import mshjg      # the loader's uploads wait for it
        for d_ in mshjg.defines():
            if d_ not in CF: CF.append(d_)
    if "--vspre" in argv:                            # (2 MB) the VS screen fetches FACE.TEX / the stage's copy: rdz.c VSPRE
        for d_ in ("-DVSPRE", "-DVSPADDR=0x%xu" % mshjg.PRE_VSP, "-I" + os.path.join(ROOT, "tools", "ap8")):
            if d_ not in CF: CF.append(d_)
    glue, blob, sym, heapcap = build_blob()
    mparts = metermod.parts(sym, on="--meteron" in argv or stockmeter) if "--meter" in argv or stockmeter else None
    items, chars = layout()
    RZ = [] if "--norz" in argv or stockmeter else rz_files(open(os.path.join(GAME, "disc", "SLUS_007.93"), "rb").read())
    items = [(("rz", idx), p["file"]) for idx, nm, p in RZ] + items     # next to the blob: read right after it
    if "--vscut" in argv or "--vsbg" in argv or "--vspre" in argv:   # the jingle's SPU copy (from the user's disc), streamed by the select at the confirm
        def rawfile(n):
            lba_, size_ = LBA[n]
            with open(SRC_BIN, "rb") as f_:
                f_.seek(lba_ * 2352); return f_.read((size_ + 2047) // 2048 * 2352)
        items = [(("jingle",), mshjg.data(rawfile))] + items      # first in DMY.DAT: the shortest seek from the select music
    ACHSPLIT = "--achsplit" in argv      # (1.2) achievements: resident core + menu module after a copy of OPE.ARC (mshach.py MOD_*)
    if ACHSPLIT:                 # the copy is a disc item after every other one (their positions stay as they were); filled at the end
        assert "--ach" in argv, "--achsplit needs --ach"
        sys.path.insert(0, os.path.join(GAME, "tools", "ach"))
        import mshach as _msha
        items.append((("ach_ope",), bytes(_msha.ope_size())))
    assert "--vscpu" not in argv or "--mtap" in argv, "--vscpu needs --mtap"
    VSMENU = "--vsmenu" in argv           # (1.1 final) VERSUS CPU main-menu row (tools/mtap/mtmenu.h, common/mtap; no multitap)
    assert not VSMENU or ("--exopt" in argv and "--mtap" not in argv and "--vscpu" not in argv), "--vsmenu needs --exopt, replaces --mtap / --vscpu"
    TEAMVS = "--teamvs" in argv           # (1.2) TEAM VERSUS row (common/mtap/mtteam.c, tools/mtap/mtteam.h; docs/TEAM_VERSUS.md): replaces --vsmenu
    assert not TEAMVS or ("--exopt" in argv and not VSMENU and "--mtap" not in argv and "--vscpu" not in argv), "--teamvs needs --exopt, replaces --vsmenu"
    VSROW = VSMENU or TEAMVS              # (the row: fixed EXE slots of tools/mtap/mtmenu.h, mt_vsmode)
    dmy_lba, dmy_size = LBA["DMY.DAT"]
    lba = dmy_lba
    nblob = (len(blob) + 2048 + 4 + 2047) // 2048        # + the strong payload (<= 2048 bytes) appended later
    lba += nblob
    pos = {}; dmy_end = dmy_lba + dmy_size // 2048
    img_end = os.path.getsize(SRC_BIN) // 2352
    ext = img_end                                    # files that do not fit in DMY.DAT go after the end of the image
    for key, data in items:
        n = (len(data) + 2047) // 2048
        if lba + n <= dmy_end: pos[key] = lba; lba += n
        else: pos[key] = ext; ext += n
    appended = ext - img_end
    for key in list(pos):                            # the tier file itself: after the A0 copy in front of it (if any)
        if key[0] == "ta":
            pos[("t",) + key[1:]] = pos[key] + (COPYSEC[key[1]] if key[2] in chars[key[1]]["a0copy"] else 0)
    # directory into the blob
    import tiercost
    if DSM2: tiercost.TIERDIRS[DSMT:] = [os.path.basename(x) for x in TIERDIRS[DSMT:]]
    assert tiercost.TIERDIRS == [os.path.basename(x) for x in TIERDIRS]
    cost = tiercost.table()
    for c in cost: cost[c][0] = 0xfffe                     # the cut tier: last resort, the greedy step leaves it first
    d = sym["tl_dir"] - ARENA
    assert blob[d:d + 4] == b"TAGL"
    ent = lambda key, n: msf(pos[key]) + struct.pack("<I", n) if key in pos else bytes(8)
    tab = b"".join(ent(("a0", c), len(chars[c]["a0"])) + struct.pack("<3I2H", chars[c]["a0size"], *chars[c]["codefp"], *chars[c]["iv"]) +
                   b"".join(ent(("t", c, t), len(x or b"")) for t, x in enumerate(chars[c]["tiers"])) +
                   struct.pack("<%dH" % NCOST, *([cost[c][t] if t == len(TIERDIRS) or chars[c]["tiers"][t] else 0xffff
                                                   for t in range(len(TIERDIRS) + 1)] +
                                                  [sum(1 << t for t in chars[c]["a0copy"])])) for c in range(NCHAR))   # pad entry: A0 copy mask
    assert len(tab) == NCHAR * (24 + 8 * len(TIERDIRS) + 2 * NCOST)     # = sizeof(struct chr)
    strong = open(DSHDEC, "rb").read() if any(chars[c]["tiers"][0] for c in chars) else b""
    if mparts:
        strong = metermod.strong(strong, mparts[1])
    assert len(strong) <= 2048 and len(strong) % 4 == 0
    blob = blob[:d + 4] + struct.pack("<I", len(strong)) + tab + blob[d + 8 + len(tab):]
    if stockmeter:
        blob = blob[:d] + b"NONE" + blob[d + 4:]                # tl_main declines every battle (0xfd): stock loader
    o = sym["rz_dir"] - ARENA                                    # compressed copies (rdz.c struct rzdir)
    assert blob[o:o + 8] == struct.pack("<2I", 0x315a4452, 0) and len(RZ) <= 15
    rzd = struct.pack("<2I", 0x315a4452, len(RZ)) + b"".join(msf(pos[("rz", idx)]) + struct.pack("<4I", len(p["file"]), p["soff"], p["dlen"], p["guard"])
                                                               for idx, nm, p in RZ)
    blob = blob[:o] + rzd + blob[o + len(rzd):]
    ds = sym["snd_dir"] - ARENA                                  # sound directory (tools/snd/snd.c struct sdir)
    sdir = sndbuild.directory(pos, msf, sndbuild.hook(GCC, CF, os.path.join(GAME, "build")))
    assert blob[ds:ds + 4] == sndbuild.MAGIC and ds + len(sdir) <= sym["tl_dir"] - ARENA
    if stockmeter: sdir = b"NONE" + sdir[4:]
    blob = blob[:ds] + sdir + blob[ds + len(sdir):]
    if L2G:                                      # the g2get image into tl_l2img
        o = sym["tl_l2img"] - ARENA
        assert blob[o:o + 4] == struct.pack("<I", 1)
        blob = blob[:o] + L2IMG[1] + blob[o + len(L2IMG[1]):]
        o = sym["tl_l2o1"] - ARENA                 # sec1 offset of every packed tier file (after-match overlay rule)
        assert blob[o:o + 4] == struct.pack("<I", 1)
        o1 = b"".join(struct.pack("<I", struct.unpack_from("<I", chars[c]["tiers"][t], 8)[0] if t < len(TIERDIRS) and chars[c]["tiers"][t] else 0)
                      for c in range(NCHAR) for t in range(len(TIERDIRS) + 1))
        blob = blob[:o] + o1 + blob[o + len(o1):]
        o = sym["tl_l2pu"] - ARENA                 # (1.2) PS2 POPS: unpacked sizes / margins per tier file (tagload.c l2unpack)
        assert blob[o:o + 4] == struct.pack("<I", 1)
        pu = b""
        for c in range(NCHAR):
            for t in range(len(TIERDIRS) + 1):
                pi = chars[c]["pops"][t] if t < len(TIERDIRS) else None
                if not pi: pu += bytes(8); continue
                usize, o1u, D, need = pi
                o1d = ((o1u + 3) & ~3) - o1u
                assert D < 0x10000 and need - usize < 0x4000 and 0 <= o1d < 4
                pu += struct.pack("<2I", usize, D | (need - usize) << 16 | o1d << 30)
        assert len(pu) == NCHAR * (len(TIERDIRS) + 1) * 8
        blob = blob[:o] + pu + blob[o + len(pu):]
        o = sym["tl_l2rs"] - ARENA                 # (1.2) PS2 POPS: stock words of every L2 EXE site (+ ahead chunk B)
        assert blob[o:o + 4] == struct.pack("<I", 1)
        rs = l2mod.restore_words(ahead=speed and "--noahead" not in argv and not stockmeter)
        assert len(rs) <= 32
        rb = struct.pack("<I", len(rs)) + b"".join(struct.pack("<2I", a, w) for a, w in rs)
        blob = blob[:o] + rb + blob[o + len(rb):]
    assert len(blob) == sym["blob_end"] - ARENA and sym["tl_strong"] == sym["blob_end"]
    blob += strong
    blob += bytes(-len(blob) % 4)
    blob += struct.pack("<I", -sum(struct.unpack(f"<{len(blob) // 4}I", blob)) & 0xFFFFFFFF)
    blob_ent = msf(dmy_lba) + struct.pack("<I", len(blob))
    patches = exe_patches(sym, glue, blob_ent, title, speed, heapcap, mparts, stockmeter)
    sx = open(os.path.join(GAME, "disc", "SLUS_007.93"), "rb").read()
    if not stockmeter:
        assert hashlib.sha1(sx[RD_AT - EXE_BASE + EXE_HDR:RD_AT - EXE_BASE + EXE_HDR + RD_N]).hexdigest() == RD_ORIG, "RD not stock"
    for k, (idx, nm, p) in enumerate(RZ):                        # byte 3 of the file-table entry: copy k + 1 (stock 0)
        a = FTAB_AT + 8 * idx + 3
        assert sx[a - EXE_BASE + EXE_HDR] == 0
        patches.append((a, bytes([k + 1])))
    if RZ:
        print("rdz: %d compressed copies, %d -> %d sectors" % (len(RZ), sum(-(-LBA[nm][1] // 2048) for i, nm, p in RZ),
                                                              sum(len(p["file"]) // 2048 for i, nm, p in RZ)))
    if "--ram" in argv:
        return patches, blob, sym
    os.makedirs(BUILD, exist_ok=True)
    out = os.path.join(BUILD, name + ".bin")
    shutil.copyfile(SRC_BIN, out)
    img = Img(out)
    exe_lba, exe_size = LBA["SLUS_007.93"]
    for at, orig in ((HOOK, HOOK_ORIG),) + (() if stockmeter else ((HEAPHOOK, HEAPHOOK_ORIG),)):
        assert hashlib.sha1(img.rbytes(exe_lba, at - EXE_BASE + EXE_HDR, 4 * orig[0])).hexdigest() == orig[1], "hook site not stock"
    for a, data in patches:
        img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
    if "--nologo" not in argv and not stockmeter:       # the two boot cards (file offsets in the EXE; never poked into RAM)
        exe = mshcards.disc_file("SLUS_007.93", SRC_BIN)              # stock executable: zero where the cards go
        for lo, hi in mshcards.ram_ranges():
            for a, data in patches:
                assert a + len(data) <= lo or a >= hi, f"EXE patch {a:08x} inside the boot-card area"
        for off, data in mshcards.disc_patches(exe, lambda n: mshcards.disc_file(n, SRC_BIN)):
            img.wbytes(exe_lba, off, data)
    for f, off, data in ([] if stockmeter else allpatches.overlay_patches(title, mparts[2] if mparts else None)):
        l, n = LBA[f]; img.wbytes(l, off, data)
        if f == "OPDEMO.BIN":       # the game loads the menu overlay from OPE.ARC (entry 0 at +0x34 = OPDEMO.BIN)
            la, na = LBA["OPE.ARC"]
            assert struct.unpack_from("<2I", img.rbytes(la, 4, 8)) == (0x34, n), "OPE.ARC entry 0 is not OPDEMO.BIN"
            img.wbytes(la, 0x34 + off, data)
    if "--cyswap" in argv:       # post-boss scene with the partner on point (mshfeat; tools/gameplay/cyswap.py): 2 MB and 8 MB
        import cyswap
        cw = lambda a: struct.unpack("<I", img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, 4))[0]
        cp = cyswap.patches(cw)
        for a, data in cp:
            for b, d in patches:
                assert a + len(data) <= b or a >= b + len(d), "cyswap patch %08x overlaps %08x" % (a, b)
        for a, data in cp:
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        patches = patches + cp
    exo = None
    assert "--infmeter" not in argv or "--exopt" in argv, "--infmeter needs --exopt (EX OPTIONS row)"
    assert "--arcbal" not in argv or "--exopt" in argv, "--arcbal needs --exopt (the EX OPTIONS row swaps its words)"
    if "--exopt" in argv:        # 1.1 options (mshfeat): EX OPTIONS, FRAME SKIP, STAGE ANIM, pause rows (tools/gameplay/exopt.py)
        import exopt
        exo_w = lambda a: struct.unpack("<I", img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, 4))[0]
        optb = mparts[2]["mflag"]
        xp, xsyms, xplan = exopt.exe_patches(optb, exo_w, argv)
        for a, data in xp:       # (allowed: the pre-decode call word, re-pointed; the option bytes after the meter's flag)
            if a in (exopt.PRE_AT, optb + 1): continue
            for b, d in patches:
                assert a + len(data) <= b or a >= b + len(d), "exopt patch %08x overlaps %08x" % (a, b)
        for a, data in xp:
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        scr, ssyms = exopt.screen(optb, xsyms, argv)
        la, na = LBA[exopt.ARC]
        assert na == exopt.ARC_SIZE and img.rbytes(la, na, len(scr)) == bytes(len(scr)), "OPE.ARC slack"
        img.wbytes(la, na, scr)
        if "--excard" in argv:   # EX OPTIONS rows in the game's card save (exopt.py / excard.S): the two OPDEMO call sites
            for a, old, new in exopt.card_hooks(xsyms):
                for fn, base in ((exopt.ARC, exopt.ARC_BASE), ("OPDEMO.BIN", exopt.OPD_BASE)):
                    fl, fsz = LBA[fn]
                    assert img.rbytes(fl, a - base, 4) == old, "--excard: %s word %08x not stock" % (fn, a)
                    img.wbytes(fl, a - base, new)
        patches = patches + xp
        exo = dict(optb=optb, sym={k: v for k, v in xsyms.items() if k.islower()}, exst=exopt.EXST, plan=xplan,
                   menutab=ssyms.get("MENUTAB"), rows=[r[0] for r in exopt.rows(argv)])
        print("exopt: option bytes %08x, EXE %s, screen %d bytes at %08x" % (optb, xplan, len(scr), exopt.SLACK))
    if "--exsc" in argv:         # (1.2) EX super cancel in tag battles with ARCADE BALANCE OFF (tools/gameplay/exsc.py, #26)
        import exsc
        assert exo and "--arcbal" in argv, "--exsc needs --exopt --arcbal (ARCADE BALANCE ON keeps it off)"
        assert not ("--infmeter" in argv and "--frameskip" in argv), "--exsc: its helper lives in IM2 (--infmeter --frameskip)"
        ew = lambda a: struct.unpack("<I", img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, 4))[0]
        sys.path.insert(0, os.path.join(GAME, "tools", "logo"))
        import mshcards as _mshc
        a_, b_ = exsc.EXSC_AT - EXE_BASE + EXE_HDR, exsc.EXSC_END - EXE_BASE + EXE_HDR
        assert img.rbytes(exe_lba, a_, b_ - a_) == _mshc.disc_file("SLUS_007.93", SRC_BIN)[a_:b_], \
            "--exsc: EXE %08x-%08x already written" % (exsc.EXSC_AT, exsc.EXSC_END)
        sp_ = exsc.patches(ew, exo["optb"])
        for a, data in sp_:
            for b, d in patches:
                assert a + len(data) <= b or a >= b + len(d), "exsc patch %08x overlaps %08x" % (a, b)
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        patches = patches + sp_
        print("exsc: helper %08x, EXE words %s" % (exsc.EXSC_AT, [hex(a) for a, d in sp_]))
    ach = None
    if "--ach" in argv:          # built-in achievements (games/mshvsf/tools/ach, docs/ACHIEVEMENTS.md)
        sys.path.insert(0, os.path.join(GAME, "tools", "ach"))
        import mshach
        if exo:                  # 1.1: EX OPTIONS as the 8th menu item; ACHIEVEMENT POPUP byte
            mshach.EXOPT, mshach.MENUTAB = exopt.EXST, exo["menutab"]
            if VSROW:            # the 9-line table in the EXE block + mt_vsmode (VERSUS CPU / TEAM VERSUS never counts)
                sys.path.insert(0, os.path.join(GAME, "tools", "mtap")); import mtap4 as _mt4m
                mshach.MENUTAB, mshach.VSMENU = _mt4m.VT9, _mt4m.VSMODE
            if "--achpop" in argv: mshach.POPBYTE = exo["optb"] + 3
            if "--infmeter" in argv: mshach.INFBYTE = exo["optb"] + exopt.IMO
        if "--achhero" in argv:  # (1.2) + the HERO BATTLE achievements (set.py HERO; needs runtime room, docs/ACHIEVEMENTS.md)
            mshach.HERO = True
            mshach.TESTROOM = "--achroomtest" in argv    # TEST images only: the 17 combo achievements left out for the room
        mshach.SPLIT = "--achsplit" in argv       # (1.2) resident core + menu module (loaded with the menu: ACHSPLIT above)
        ol, on = LBA["OPDEMO.BIN"]
        stock = open(SRC_BIN, "rb")
        def stock_ovl(a, n, _f=stock):
            out = bytearray()
            for i in range(n):
                o = a - mshach.OVL + i; _f.seek((ol + o // 2048) * 2352 + 24 + o % 2048); out += _f.read(1)
            return bytes(out)
        ach = mshach.parts(lambda a, n: img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, n), lambda o, n: img.rbytes(exe_lba, o, n), stock_ovl,
                           lambda a, n: img.rbytes(ol, a - mshach.OVL, n))      # the overlay as written (other patches applied)
        for a, data in ach["exe"]:
            for b, d in patches:
                assert a + len(data) <= b or a >= b + len(d), "achievements patch %08x overlaps %08x" % (a, b)
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        img.wbytes(exe_lba, 0x10, struct.pack("<I", ach["pc0"]))
        la, na = LBA["OPE.ARC"]
        for a, data in ach["ovl"]:
            img.wbytes(ol, a - mshach.OVL, data); img.wbytes(la, 0x34 + a - mshach.OVL, data)
        print("achievements: runtime %d bytes in %s (free %d), boot copy %08x" % (ach["info"]["image"], ach["info"]["segments"], ach["info"]["free"], mshach.COPY_AT))
        if mshach.SPLIT: print("achievements: menu module %s" % {k: v for k, v in ach["info"]["module"].items() if k != "sym"})
    skip = None
    if "--noskip" not in argv:   # START skips the end of a match (games/mshvsf/tools/skip/mshskip.py, docs/ENGINE_NOTES.md); chains pc0
        sys.path.insert(0, os.path.join(GAME, "tools", "skip"))
        import mshskip
        assert struct.unpack("<I", img.rbytes(exe_lba, mshskip.HOOK_AT - EXE_BASE + EXE_HDR, 4))[0] == mshskip.HOOK_ORIG, "START skip hook word"
        prev_pc0 = struct.unpack("<I", img.rbytes(exe_lba, 0x10, 4))[0]
        skip = mshskip.link(mshskip.code(), prev_pc0)
        at, cp = skip["copy"]
        assert img.rbytes(exe_lba, at - EXE_BASE + EXE_HDR, len(cp)) == bytes(len(cp)), "START skip: copy area not zero"
        if "--cyberfix" in argv:                       # (1.1 / 1.0.1) final-boss bench check (2 MB builds; 0x800222cc)
            skip["cyfix"] = mshskip.cyfix_patch()
        for a, data in [skip["copy"], skip["hook"]] + skip.get("cyfix", []):
            for b, d in patches:
                assert a + len(data) <= b or a >= b + len(d), "START skip patch %08x overlaps %08x" % (a, b)
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        img.wbytes(exe_lba, 0x10, struct.pack("<I", at))
        print("START skip: code %08x, copy %08x (%d bytes), hook %08x, pc0 -> %08x (was %08x)" % (mshskip.BASE, at, len(cp), skip["hook"][0], at, prev_pc0))
    mtap = mtap4 = None
    if "--mtap" in argv:         # multitap 2-4 players, mtap04 (common/mtap/mtcore.c, tools/mtap/mtap4.py, docs/MULTITAP.md):
        sys.path.insert(0, os.path.join(GAME, "tools", "mtap"))    # EXE only (Psy-Q debug strings), with --ach / --exopt / --l2g
        import mtap4 as _mt4
        assert "--mtap03" not in argv
        mp, mtap4 = (_mt4.patches_v if "--vscpu" in argv else _mt4.patches)(lambda a, n: img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, n))
        others = patches + (ach["exe"] if ach else []) + ([skip["hook"]] if skip else [])
        for a, data in mp:
            for b, d in others:
                assert a + len(data) <= b or a >= b + len(d), "mtap patch %08x overlaps %08x" % (a, b)
        for a, data in mp:
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        mtap4["patches"] = mp
        print("mtap04: %d bytes at %08x (%d free), mt_tick %08x" % (mtap4["used"], mp[0][0], mtap4["free"], mtap4["sym"]["mt_tick"]))
        if "--vscpu" in argv:    # (vs cpu lead) the SEL.ARC copy + module; file table entry -> it; kernel vars clear of --ach
            aram_ = [(a, len(bytes.fromhex(d)) if isinstance(d, str) else len(d)) for a, d in (ach["ram"] if ach else [])]
            for ka_, kn_ in mtap4["kernel"]:
                for b, n_ in aram_:
                    assert ka_ + kn_ <= b or ka_ >= b + n_, "vscpu kernel %08x overlaps the achievements' %08x" % (ka_, b)
            sl_ = LBA["SEL.ARC"]
            sp_ = _mt4.sel_patches(mtap4)
            assert img.rbytes(sl_[0], sp_[1][0], 4) == struct.pack("<I", _mt4.SEL_JAL_ORIG), "vscpu: SEL.ARC per-frame jal not stock"
            for o_, d_ in sp_:   # in place: same size, same file table entry
                img.wbytes(sl_[0], o_, d_)
            print("vscpu: module %d B in SEL.ARC at %08x (in place); fight code %s; kernel %s" % (len(mtap4["ovl"][1]), _mt4.MOD_AT,
                  [(hex(a), n) for a, n in mtap4.get("kcram", [])], [(hex(a), n) for a, n in mtap4["kernel"]]))
    if VSMENU:                   # VERSUS CPU row: vs CPU core (no multitap) in the EXE block, select module in SEL.ARC in place
        sys.path.insert(0, os.path.join(GAME, "tools", "mtap"))
        import mtap4 as _mt4
        mp, mtap4 = _mt4.patches_m(lambda a, n: img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, n))
        others = patches + (ach["exe"] if ach else []) + ([skip["hook"]] if skip else [])
        for a, data in mp:
            for b, d in others:
                assert a + len(data) <= b or a >= b + len(d), "vsmenu patch %08x overlaps %08x" % (a, b)
        for a, data in mp:
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        mtap4["patches"] = mp
        aram_ = [(a, len(bytes.fromhex(d)) if isinstance(d, str) else len(d)) for a, d in (ach["ram"] if ach else [])]
        for ka_, kn_ in mtap4["kernel"]:
            for b, n_ in aram_:
                assert ka_ + kn_ <= b or ka_ >= b + n_, "vsmenu kernel %08x overlaps the achievements' %08x" % (ka_, b)
        sl_ = LBA["SEL.ARC"]
        for o_, d_ in _mt4.sel_patches_m(mtap4):
            img.wbytes(sl_[0], o_, d_)
        print("vsmenu: %d bytes (%d free) %s, mt_tick %08x, module %d B in SEL.ARC at %08x, kernel %s" % (mtap4["used"], mtap4["free"],
              [(hex(a), len(d)) for a, d in mtap4["segs"]], mtap4["sym"]["mt_tick"], len(mtap4["ovl"][1]), _mt4.MOD_AT,
              [(hex(a), n) for a, n in mtap4["kernel"]]))
    if TEAMVS:                   # TEAM VERSUS row: mtteam.c in the EXE block + dead EXE spans (mtap4.TSPANS), no SEL.ARC module, no kernel RAM
        sys.path.insert(0, os.path.join(GAME, "tools", "mtap"))
        import mtap4 as _mt4
        mp, mtap4 = _mt4.patches_t(lambda a, n: img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, n))
        others = patches + (ach["exe"] if ach else []) + ([skip["hook"]] if skip else [])
        for a, data in mp:
            for b, d in others:
                assert a + len(data) <= b or a >= b + len(d), "teamvs patch %08x overlaps %08x" % (a, b)
        for a, data in mp:
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        mtap4["patches"] = mp
        sys.path.insert(0, os.path.join(GAME, "..", "..", "common")); import bossbgm   # KO theme switch on stage 0 too
        bb = bossbgm.patches("mshvsf", lambda a, n: img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, n))
        for a, data in bb:
            for b, d in others + mp:
                assert a + len(data) <= b or a >= b + len(d), "bossbgm patch %08x overlaps %08x" % (a, b)
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        print("bossbgm: TEAM VERSUS KO theme on stage 0 too %s" % [(hex(a), len(d)) for a, d in bb])
        sl_ = LBA["SEL.ARC"]; src_ = open(SRC_BIN, "rb")
        for o_, d_ in _mt4.sel_patches_t(mtap4, None):      # module + fight-code copy source, in place (bytes must be stock)
            st_ = b"".join((src_.seek((sl_[0] + (o_ + k) // 2048) * 2352 + 24 + (o_ + k) % 2048), src_.read(1))[1] for k in range(len(d_)))
            assert img.rbytes(sl_[0], o_, len(d_)) == st_, "teamvs: SEL.ARC +%x not stock" % o_
            img.wbytes(sl_[0], o_, d_)
        print("teamvs: EXE %d B, module %d B in SEL.ARC at %08x, per-frame copy %s (interrupt stack bottom; PS2 POPS: only differing words written), mt_tick %08x%s" % (mtap4["sizes"]["exe"],
              len(mtap4["ovl"][1]), mtap4["ovl"][0], [(hex(a), n) for a, n in mtap4["kcram"]],
              mtap4["sym"]["mt_tick"], " POPS_FORCE=1" if os.environ.get("POPS_FORCE") else ""))
    if "--mtap03" in argv:       # old prototype mtap03 (kernel span shared with --ach; assignment screen, diagnostics)
        assert "--ach" not in argv, "--mtap03 uses the achievements' kernel span 0x8000F040: not with --ach"
        sys.path.insert(0, os.path.join(GAME, "tools", "mtap"))
        import mtap as _mtap
        assert struct.unpack("<I", img.rbytes(exe_lba, _mtap.HOOK_AT - EXE_BASE + EXE_HDR, 4))[0] == _mtap.HOOK_ORIG, "mtap hook word"
        assert struct.unpack("<I", img.rbytes(exe_lba, _mtap.HOOK2_AT - EXE_BASE + EXE_HDR, 4))[0] == _mtap.HOOK2_ORIG, "mtap hook2 word"
        assert img.rbytes(exe_lba, _mtap.HOOK3_AT - EXE_BASE + EXE_HDR, 8) == _mtap.HOOK3_ORIG, "mtap hook3 words"
        prev_pc0 = struct.unpack("<I", img.rbytes(exe_lba, 0x10, 4))[0]
        mtap = _mtap.link(_mtap.code(), prev_pc0)
        at, cp = mtap["copy"]
        assert img.rbytes(exe_lba, at - EXE_BASE + EXE_HDR, len(cp)) == bytes(len(cp)), "mtap: copy area not zero"
        for a, data in [mtap["copy"], mtap["hook"], mtap["hook2"], mtap["hook3"]]:
            for b, d in patches:
                assert a + len(data) <= b or a >= b + len(d), "mtap patch %08x overlaps %08x" % (a, b)
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        img.wbytes(exe_lba, 0x10, struct.pack("<I", at))
        print("mtap: code %08x (%d bytes), copy %08x, hook %08x, pc0 -> %08x (was %08x)" % (_mtap.BASE, mtap["size"], at, mtap["hook"][0], at, prev_pc0))
    nori = None
    if "--nori" in argv:         # (1.1) Norimaro on the select grid + SHORT CUT + grid icon from his own portrait (tools/gameplay/norimaro.py)
        sys.path.insert(0, os.path.join(GAME, "tools", "logo")); sys.path.insert(0, os.path.join(GAME, "tools", "gameplay"))
        import norimaro, mshcards as _mshc
        rd_ = lambda n: _mshc.disc_file(n, SRC_BIN)
        norimaro.check_exe(lambda a: struct.unpack("<I", rd_("SLUS_007.93")[a - EXE_BASE + EXE_HDR:a - EXE_BASE + EXE_HDR + 4])[0])
        np_ = norimaro.patches()
        others = patches + (ach["exe"] if ach else []) + ([skip["hook"]] if skip else []) + (mtap4["patches"] if mtap4 else [])
        for a, data in np_:
            for b, d in others:
                assert a + len(data) <= b or a >= b + len(d), "nori patch %08x overlaps %08x" % (a, b)
            assert img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, len(data)) == rd_("SLUS_007.93")[a - EXE_BASE + EXE_HDR:a - EXE_BASE + EXE_HDR + len(data)], "nori: EXE word already patched"
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        op_ = norimaro.overlay_patches(rd_)
        stock_ = {}
        for f, off, data in op_:      # every byte we replace must still be stock (no other patch module wrote it)
            if f not in stock_: stock_[f] = rd_(f)
            l_, n_ = LBA[f]
            assert img.rbytes(l_, off, len(data)) == stock_[f][off:off + len(data)], "nori: %s +%x not stock" % (f, off)
        for f, off, data in op_:
            img.wbytes(LBA[f][0], off, data)
        patches = patches + np_
        nori = op_
        print("nori: EXE %s, %d overlay writes (%s)" % ([hex(a) for a, d in np_], len(op_), sorted({f for f, o, d in op_})))
    nori_on, nori_ext = nori_cfg()
    if nori_on:                  # (1.2) Norimaro's Japanese hyper / taunt; English frames with --noriarc (tools/gameplay/norijp.py)
        import norijp
        assert not stockmeter, "--norijp: not with --stockmeter"
        sys.path.insert(0, os.path.join(GAME, "tools", "logo")); import mshcards as _mshc
        rdn = lambda n: _mshc.disc_file(n, SRC_BIN)
        for f, off, data in norijp.a0_patches(rdn, nori_ext):          # the disc copies too (same bytes as the loader's A0)
            assert img.rbytes(LBA[f][0], off, len(data)) == rdn(f)[off:off + len(data)], "norijp: %s +%x not stock" % (f, off)
            img.wbytes(LBA[f][0], off, data)
        if nori_ext:
            fa = norijp.FTAB + 8 * norijp.FTAB_IDX
            lba_, n_ = LBA["SP_PL11.DSP"]
            assert img.rbytes(exe_lba, fa - EXE_BASE + EXE_HDR, 8) == msf(lba_) + struct.pack("<I", n_), "norijp: FTAB entry of SP_PL11.DSP"
            sp = dict(items)[("nori_sp",)]
            fp = (fa, msf(pos[("nori_sp",)]) + struct.pack("<I", len(sp)))
            for b, d in patches:
                assert fa + 8 <= b or fa >= b + len(d), "norijp FTAB patch overlaps %08x" % b
            img.wbytes(exe_lba, fa - EXE_BASE + EXE_HDR, fp[1])
            patches = patches + [fp]
        print("norijp: %s, SP_PL11 %s" % ([hex(o) for o, w, t in norijp.SITES],
                                          "+ %d English frames (%d -> %d B)" % (len(norijp.MAP), n_, len(sp)) if nori_ext else "stock (Japanese text)"))
    if "--heronori" in argv:     # (1.2) HERO BATTLE: its NORIMARO team selectable (tools/gameplay/hero.py; tag rules: --hero)
        sys.path.insert(0, os.path.join(GAME, "tools", "logo")); sys.path.insert(0, os.path.join(GAME, "tools", "gameplay"))
        import hero, mshcards as _mshc
        rdh = lambda n: _mshc.disc_file(n, SRC_BIN)
        hp_ = hero.overlay_patches(rdh)
        for f, off, data in hp_:  # every byte we replace must still be stock
            assert img.rbytes(LBA[f][0], off, len(data)) == rdh(f)[off:off + len(data)], "hero: %s +%x not stock" % (f, off)
        for f, off, data in hp_:
            img.wbytes(LBA[f][0], off, data)
        print("heronori: HERO BATTLE NORIMARO line: %d overlay writes" % len(hp_))
    if "--endjp" in argv:        # (1.2) secret-character endings as in the Japanese game (tools/gameplay/endjp.py)
        sys.path.insert(0, os.path.join(GAME, "tools", "logo")); sys.path.insert(0, os.path.join(GAME, "tools", "gameplay"))
        import endjp, mshcards as _mshc
        rde = lambda n: _mshc.disc_file(n, SRC_BIN)
        endjp.DSM2 = DSM2
        ep_, einfo = endjp.arc_patches(rde)
        st_ = rde("END.ARC")
        for f, off, data in ep_:  # every byte we replace must still be stock (--nori writes other END.ARC bytes)
            assert img.rbytes(LBA[f][0], off, len(data)) == st_[off:off + len(data)], "endjp: %s +%x not stock" % (f, off)
        for f, off, data in ep_:
            img.wbytes(LBA[f][0], off, data)
        print(("endjp: %d END.ARC writes, SP_END1 %d -> %d B (" + ("DSM2" if DSM2 else "DSM1") + ", %d streams), text + scenes %08x-%08x (free to %08x)") % (
            len(ep_), endjp.SP_LEN, einfo["sp_new"], endjp.NSTREAM, einfo["tail"][0], einfo["tail"][1], einfo["free_end"]))
    if "--random" in argv:       # (1.2) RANDOM stage entry + hold-START character roulette (tools/gameplay/rndsel.py,
        sys.path.insert(0, os.path.join(GAME, "tools", "logo")); sys.path.insert(0, os.path.join(GAME, "tools", "gameplay"))
        import rndsel, mshcards as _mshc                 # docs/RANDOM_SELECT.md)
        assert TEAMVS, "--random: the EXE stub lives in the TEAM VERSUS block's free tail (needs --teamvs)"
        rdr = lambda n: _mshc.disc_file(n, SRC_BIN)
        st_exe = rdr("SLUS_007.93")
        a_, b_ = rndsel.EXE_AT - EXE_BASE + EXE_HDR, rndsel.EXE_END - EXE_BASE + EXE_HDR
        assert img.rbytes(exe_lba, a_, b_ - a_) == st_exe[a_:b_], "--random: EXE %08x-%08x already written" % (rndsel.EXE_AT, rndsel.EXE_END)
        rp_ = rndsel.exe_patches(lambda a: struct.unpack("<I", img.rbytes(exe_lba, a - EXE_BASE + EXE_HDR, 4))[0])
        others = patches + (ach["exe"] if ach else []) + ([skip["hook"]] if skip else []) + (mtap4["patches"] if mtap4 else [])
        for a, data in rp_:
            for b, d in others:
                assert a + len(data) <= b or a >= b + len(d), "random patch %08x overlaps %08x" % (a, b)
            img.wbytes(exe_lba, a - EXE_BASE + EXE_HDR, data)
        patches = patches + rp_
        la_, na_ = LBA[rndsel.ARC]; ls_, ns_ = LBA[rndsel.SP0]
        arc_ = img.rbytes(la_, 0, na_); sp0_ = img.rbytes(ls_, 0, ns_)
        assert rndsel.zone_ok(rdr(rndsel.ARC), arc_), "--random: SEL.ARC %08x-%08x already written" % (rndsel.ZONE, rndsel.ZONE_END)
        op_ = rndsel.overlay_patches(arc_, sp0_, nori="--nori" in argv)
        for f, off, data in op_:
            img.wbytes(LBA[f][0], off, data)
        print("random: EXE %s, %d SEL.ARC / SEL.SCR writes%s" % ([hex(a) for a, d in rp_], len(op_),
              " (RNDTRAP: spans break-filled, no hooks)" if os.environ.get("RNDTRAP") == "1" else ""))
    if "--vscut" in argv or "--vsbg" in argv or "--vspre" in argv:
        la_, na_ = LBA[mshjg.ARC]
        pre_ = None
        if "--vspre" in argv:
            rzk_ = {idx: k + 1 for k, (idx, nm, p) in enumerate(RZ)}
            ent_ = lambda nm: next(((rzk_[idx], pos[("rz", idx)] + 150, len(p["file"])) for idx, n_, p in RZ if n_ == nm), None)
            inpl_ = lambda nm: (lambda e: e and e + (mshjg.BGDST + ((LBA[nm][1] + 2047) & ~2047) - e[2],))(ent_(nm))
            pre_ = mshjg.pre_table(ent_("FACE.TEX"), {s_: inpl_("BG%X.ARC" % s_) for s_ in range(1, 12)})
        jp_ = mshjg.overlay_patches(img.rbytes(la_, 0, na_), pos[("jingle",)], bg="--vsbg" in argv, pre=pre_)
        for off, data in jp_:
            img.wbytes(la_, off, data)
        for a, w0, w1 in mshjg.EXE_WORDS:              # the bank upload's silence wait: the game's voices only (0..15)
            o_ = a - EXE_BASE + EXE_HDR
            assert struct.unpack("<I", img.rbytes(exe_lba, o_, 4))[0] == w0, "vscut: EXE %08x not stock" % a
            img.wbytes(exe_lba, o_, struct.pack("<I", w1))
            patches = patches + [(a, struct.pack("<I", w1))]
    if ACHSPLIT:                 # OPE.ARC as written (every patch applied) + the menu module; the game's file table entry -> the copy
        la_, na_ = LBA[_msha.ARC]
        assert na_ == _msha.ARC_FILE_SIZE, "OPE.ARC size"
        ope_ = b"".join(img.rsec(la_ + i) for i in range(_msha.ARC_SECTORS))
        mod_ = _msha.MODULE if _msha.MODULE is not None else _msha.module_fill()
        assert len(mod_) == _msha.MOD_SECTORS * 2048, len(mod_)
        items = [(k, ope_ + mod_ if k == ("ach_ope",) else d) for k, d in items]
        fa_ = _msha.FTAB_OPE
        assert img.rbytes(exe_lba, fa_ - EXE_BASE + EXE_HDR, 8) == msf(la_) + struct.pack("<I", na_), "--achsplit: file table entry of OPE.ARC"
        fp_ = (fa_, msf(pos[("ach_ope",)]) + struct.pack("<I", _msha.ope_size()))
        for b, d in patches:
            assert fa_ + 8 <= b or fa_ >= b + len(d), "--achsplit file table patch overlaps %08x" % b
        img.wbytes(exe_lba, fa_ - EXE_BASE + EXE_HDR, fp_[1])
        patches = patches + [fp_]
        print("achsplit: OPE.ARC copy + module (%d sectors) at LBA %d, file table %08x" % (_msha.MOD_SECTORS, pos[("ach_ope",)], fa_))
    if appended:                                     # form-1 data sectors after the last one (+150 empty: read-ahead)
        img.extend(img_end, appended + 150)
    img.wsectors(dmy_lba, blob)
    for key, data in items:
        img.wsectors(pos[key], data)
    img.fix()
    jd = dict(patches=[(a, d.hex()) for a, d in patches], sym=sym)
    if DSM2:     # tests: the decoder's units, the tier directories
        jd["dsm2"] = dict(units=[(a_, len(d_)) for a_, d_ in dsm2patch.patches("mshvsf")], tiers=[os.path.basename(x) for x in TIERDIRS[DSMT:]], planopt=True, fdedup=True, dshfast=DSHFAST,
                          blob=len(blob))
    if ach:      # tests poke the images first (ach_ram), then the hooks; the boot copy stub is never poked
        jd["ach_ram"] = [(a, d.hex()) for a, d in ach["ram"]]
        jd["patches"] += [(a, struct.pack("<I", w).hex()) for a, w in ach["hooks"]]      # (the boot copy writes them at boot)
        jd["ach_sym"] = {k: v for k, v in ach["info"]["sym"].items() if k.startswith(("ach_", "port_"))}
        if "module" in ach["info"]:          # (--achsplit) the menu module: where, how big, the page's selection (tests)
            jd["ach_mod"] = ach["info"]["module"]
    if skip:     # tests: the code (kernel RAM) and the hook, poked like the other patches
        jd["patches"] += [(a, d.hex()) for a, d in (skip["ram"], skip["hook"]) + tuple(skip.get("cyfix", []))]
    if mtap:
        jd["patches"] += [(a, d.hex()) for a, d in (mtap["ram"], mtap["ram2"], mtap["hook"], mtap["hook2"], mtap["hook3"])]
        jd["mtap_sym"] = mtap["sym"]
    if mtap4:
        jd["patches"] += [(a, d.hex()) for a, d in mtap4["patches"]]
        jd["teamvs_sym" if TEAMVS else "vsmenu_sym" if VSMENU else "mtap4_sym"] = {k: v for k, v in mtap4["sym"].items() if k.startswith(("mt_", "V", "vm_", "kc_", "vs_"))}
        if TEAMVS:               # where the per-frame copy lives (tests: work/teamvs/tvt.py home check)
            jd["teamvs_kc"] = dict(intr=mtap4["kcram"][0], pops=None, module=mtap4["ovl"][0],
                                   pops_force=bool(os.environ.get("POPS_FORCE")), pops_diag=0)
        if VSROW: jd["vsmenu"] = True         # (gates: the VERSUS CPU / TEAM VERSUS row shifts the menu items after VERSUS by one)
    if exo:
        jd["exopt"] = exo
    json.dump(jd, open(os.path.join(BUILD, name + ".patches.json"), "w"))
    open(os.path.join(BUILD, name + ".cue"), "w").write(
        f'FILE "{name}.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    print(f"blob {len(blob)} bytes, data {lba - dmy_lba} sectors of DMY.DAT + {appended} appended, {len(patches)} EXE patches -> {out}")
    if "--chd" in argv:
        chd = os.path.join(BUILD, name + ".chd")
        subprocess.check_call([toolenv.chdman(), "createcd", "-i", os.path.join(BUILD, name + ".cue"), "-o", chd, "-f"],
                              stdout=subprocess.DEVNULL)
        print("chd:", chd)
    return patches, blob, sym


if __name__ == "__main__":
    main(sys.argv)
