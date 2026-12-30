"""Finish a region build (tools/regiontree.py): the image in the tree has the US executable and US code overlays with all
changes; here the other region's files get them (tools/regionport.py).

    python tools/regionfinish.py TREE NAME        TREE/build/NAME.bin -> build/NAME.bin; report work/jp/NAME_port.txt (in XV_PORT_OUT)

During the build tools/region.py finish() / select_ap8() call overlay() / select_ap8() here for overlays that are packed."""
import functools, json, os, re, shutil, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
if HERE not in sys.path: sys.path.insert(0, HERE)
import regioncc, regiongame, regionmap, regionport, regionus

REGION, MVC, MSH, CODE = os.environ.get("XV_PORT", "jp"), regiongame.GAME == "mvc", regiongame.GAME == "mshvsf", regiongame.CODE
FILES = {"jp": (regiongame.files("jp"), regiongame.exe("jp"))}
US, EXE_US, BASE, SELECT = regiongame.US, regiongame.EXE_US, 0x80098000, "P/P4/SELECT.BIN"
SS, HDR = 2352, 0x800
FTABLE, FTABLE_N = regiongame.FTABLE, regiongame.FTABLE_N
OUT = os.environ.get("XV_PORT_OUT") or ROOT                     # the finished image and its report (another drive)
rd = lambda *p: open(os.path.join(*p), "rb").read()


def other(name): return rd(FILES[REGION][0], *name.split("/"))


def other_exe(a, n):
    o = a - regionmap.BASE + HDR
    return other(FILES[REGION][1])[o:o + n]


@functools.lru_cache(None)
def ovlmap(name, tail=None):
    if name in CODE:
        base, *tail = CODE[name]
        return regionport.OvlMap(REGION, rd(US, *name.split("/")), other(name), base, *tail, places=regiongame.PLACES.get(name, {}))
    return regionport.OvlMap(REGION, rd(US, *name.split("/")), other(name), BASE, tail)


@functools.lru_cache(None)
def file_map(name):
    """offsets in a file of code that is not an overlay with a fixed place (a character)"""
    if regionus.recorded("places"): return regionus.Places(name)       # (without the US disc)
    return regionport.OvlMap(REGION, rd(US, *name.split("/")), other(name), 0)


SUM = {"ach.elf": 0x1c, "core.elf": 0x1c}                       # the achievement runtime's entry: the sum of its words (tools/ach/achbuild.py, corebuild.py)


def filled(e, d, diff):
    """offsets of the words the build put into a compiled piece; the runtime's sum is a number, whatever it looks like"""
    k = SUM.get(e["elf"])
    return [x for x in diff if x != k or d[k:k + 4] != bytes(4)]


def fixed_in(new, base, lo, hi, copies=None, shift=0):
    """the compiled pieces (regioncc.pieces) that are in `new`: [(us, size, other)]; the build may fill in a few words of theirs.
    From `copies` on also pieces that are moved to their address later (they are found by their bytes; `shift`: how much further
    back that part is in the other file)"""
    out = {}
    for e in regioncc.entries("piece"):
        d = bytes.fromhex(e["data"]); a, n = e["us"], len(d) & ~3; o = a - base
        if not (lo <= a and a + n <= hi) or not n: continue
        got = new[o:o + n]; same = sum(got[k:k + 4] == d[k:k + 4] for k in range(0, n, 4)); r = same / (n / 4)
        if r > 0.8 and (a not in out or r > out[a][3]): out[a] = (a, n, e["to"], r, filled(e, d, [k for k in range(0, n, 4) if got[k:k + 4] != d[k:k + 4]]), e["elf"])
    if copies is not None:
        z = new[copies - base:]
        for e in regioncc.entries("piece"):
            d = bytes.fromhex(e["data"]); n = len(d) & ~3; best = None
            for k in range(0, n - 15, 16):
                c = d[k:k + 16]
                if n < 32 or sum(x != 0 for x in c) < 10: continue
                p = z.find(c)
                if p < 0: continue
                if p - k >= 0 and not p - k & 3: best = p - k
                break
            if best is None: continue
            got = z[best:best + n]; dif = [q for q in range(0, n, 4) if got[q:q + 4] != d[q:q + 4]]; a = copies + best; q = 1 - len(dif) / (n / 4)
            if q > 0.8 and (a not in out or (n, q) > (out[a][1], out[a][3])): out[a] = (a, n, a + shift, q, filled(e, d, dif), e["elf"])      # (of several links the one that is really there)
    r, end = [], 0
    for a in sorted(out):
        if a < end: raise regionport.Refused("compiled pieces overlap at %08x" % a)
        r.append(out[a]); end = a + out[a][1]
    return r


PICTURES = [(a, n, a) for a, n in ((0x800c0000, 153600),)]     # the second boot card (tools/card2patch.py IMG_AT)
# tools/x15patch.py TXTCAP: the Japanese text buffer has 80 sprites (0x8002d370), 70 of them per-frame slots and 72.. direct ones
WORDS = {"jp": {0x8002cf18: (0x28820044, 0x28820048), 0x8002d094: (0x28a20044, 0x28a20048), 0x8002cf54: (0x24420880, 0x24420900)}}
DEAD = {0x800188a8, 0x8001b5b4}                                 # luis in delay slots whose register is written again before any use
BRANCHES = {0x80016cc0, 0x80016cd8, 0x80019294, 0x800192a4, 0x800192b4, 0x800192c4}     # tools/speed15: file read stub, memcpy and its kind
TABLES = [(0x800576ec, 124),                                   # tools/satpal.py OPTIC: colours
          (0x800a087c, 4)]                                      # the achievement module's build id
# lower halves whose lui is in another file, or before a call that keeps $at
HALVES = {0x80018710: 0x800187ec, 0x8001898c: 0x80022628, 0x80018990: 0x8002262c, 0x800189a0: 0x80022604, 0x800189bc: 0x8002252c, 0x800189d0: 0x80022530}
if MVC: PICTURES, WORDS, DEAD, BRANCHES, TABLES = [(0x80110000, 0x25800, 0x80110000)], {"jp": {}}, {0x801bdc54, 0x8018eda0}, {0x8003d8e4, 0x8003d8ec, 0x8003d888, 0x8019bd1c, 0x8019bd24, 0x8019bd38}, [(0x8006d300, 64)]       # (rndsel.py: v0 for the caller, whose offset is mapped; typesel.py cpu(): t9 for the called routine, which reads option bytes, the same address on both discs; ps23.py: guard and tick -> compact; rndsel.py: the roulette)
if MVC: HALVES = {0x80010b18: 0x8007b8ac, 0x80010b1c: 0x8007b8b0, 0x80010b20: 0x8007c73e, 0x80010b28: 0x8007cb46}      # selscreen.py CARD: t0 from the select overlay
if MSH: PICTURES, WORDS, DEAD, BRANCHES, TABLES = [(0x80110000, 153600, 0x80110000)], {"jp": {0x8004f9a4: (0x24120011, None)}}, {0x800dd26c}, set(), []       # (the second boot card: tools/logo/mshcards.py IMG_AT; the SHORT CUT list has Norimaro already; rndsel.py rres2: v0 for the caller's `sb $v1, 0xaa1($v0)`, 0x1071 there)
if MSH: HALVES = {}
REPORT, PIECES = [], {}


def carry(name, stock, new, oth, base, m, lo, hi, data=(), words={}, copies=None, shift=0):
    fx = fixed_in(new, base, lo, hi, copies, shift)
    REPORT.append("== %s" % name); PIECES[name] = [x[:3] for x in fx if x[0] < regionport.HI]
    for a, n, b, r, diff, elf in fx: REPORT.append("piece %08x +%d -> %08x %s%s" % (a, n, b, elf, ", filled in: " + " ".join("+%x=%08x" % (k, struct.unpack_from("<I", new, a - base + k)[0]) for k in diff[:40]) if diff else ""))
    try: d, rep = regionport.port(stock, new, oth, base, m, [(*x[:3], set(x[4])) for x in fx], data, words, DEAD, BRANCHES | {a for e in regioncc.entries("code") for a in range(e["us"], e["us"] + e["size"], 4)}, {e["us"]: e["to"] for e in regioncc.entries("derived")}, regioncc.offsets(), halves=HALVES if name == FILES[REGION][1] else {})
    except regionport.Refused as e:
        REPORT.extend(e.report); REPORT.extend("REFUSED " + b for b in e.bad)
        return struct.pack("<%dI" % len(e.new), *e.new) + oth[len(e.new) * 4:], len(e.bad)
    REPORT.extend(rep)
    return d, 0


def gap(d, n):
    """an archive of code and a picture with n bytes in front of the pixels (games/mvc/tools/gameplay/selscreen.py reserve_hooks)"""
    art, size = struct.unpack_from("<2I", d, 12); pixels, = struct.unpack_from("<I", d, art + 24); at = art + pixels
    assert art + size == len(d); d = bytearray(d[:at] + bytes(n) + d[at:])
    struct.pack_into("<I", d, 16, size + n); struct.pack_into("<I", d, art + 24, pixels + n)
    return bytes(d)


def exe_words(words):
    """[(US address, stock word, new word)] of a change to the executable that a disc item makes at run time -> the other region's"""
    class Own(Exe):
        def addr(self, a, kind):
            if any(e["us"] <= a < e["us"] + e["size"] for e in regioncc.entries("piece")): return regioncc.at(a), "own code"
            try: return super().addr(a, kind)
            except regionport.Unmapped: return self.place(a & ~3) + (a & 3), "own data"      # (where port() puts what the build wrote there)
    us, o = rd(US, EXE_US)[HDR:], other(FILES[REGION][1])[HDR:]; new = bytearray(us)
    for a, s, w in words:
        if struct.unpack_from("<I", us, a - regionmap.BASE)[0] != s: raise regionport.Refused("%08x: %08x is not the stock word" % (a, s))
        struct.pack_into("<I", new, a - regionmap.BASE, w)
    d = regionport.port(us, bytes(new), o, regionmap.BASE, Own(REGION), fill=False)[0]; n = min(len(o), len(d)) // 4; A, B = (struct.unpack("<%dI" % n, x[:4 * n]) for x in (o, d))
    return [(regionmap.BASE + 4 * i, x, y) for i, (x, y) in enumerate(zip(A, B)) if x != y]


class Exe(regionport.ExeMap):
    """the executable's map for its new code, which also uses the menu and select overlays"""
    def addr(self, a, kind):
        try: return super().addr(a, kind)
        except regionport.Unmapped:
            for name in CODE:
                m = ovlmap(name)
                if m.base <= a < m.end: b, how = m.addr(a, kind); return b, name + " " + how
                if m.end <= a < m.end + 0x4000: return a, name + ", the build's code behind it"
            raise


def quotes(d, o, data, us, m):
    """SEL.ARC: the build's code lies in the font of the win quotes; the Japanese quotes need letters from all over it"""
    sys.path.insert(0, os.path.join(ROOT, regiongame.FOLDER, "tools", "gameplay"))
    try: import jpquote
    finally: sys.path.pop(0)
    for a, b in jpquote.FREE:                                   # nothing of the build there
        k = a - m.shift - m.base; assert data[k:k + b - a] == us[k:k + b - a], "SEL.ARC: %08x-%08x is in use" % (a - m.shift, b - m.shift)
    return jpquote.patch(d[:len(o)], o) + d[len(o):]


def _overlay(name, data):
    us, o = rd(US, *name.split("/")), other(name); n = len(o); tail = None
    if name == "DAT/SEL01.ARC":
        k = struct.unpack_from("<I", data, 16)[0] - struct.unpack_from("<I", us, 16)[0]
        if k: us, o = gap(us, k), gap(o, k)
    if name in CODE:                                            # the build's own code goes behind the end of the file, in its last sector
        n = max(len(data), len(o) + 2047 & ~2047); data = data + bytes(n - len(data)); b, tail, *more = CODE[name]; m = ovlmap(name)
        raw = [(a, k, m.place(a)) for a, k in regiongame.RAW.get(name, [])] + [(e["us"], e["size"], m.place(e["us"])) for e in regioncc.entries("raw") if e["file"] == name]
        d, bad = carry(name, us + bytes(n - len(us)), data, o + bytes(n - len(o)), b, m, b, b + n, raw, copies=tail if len(more) > 1 else None, shift=more[0])
        if MSH and name == "DAT/SEL.ARC" and data[:len(us)] != us: d = quotes(d, o, data, us, m)
        return d, bad
    stock = us[:n] + bytes(n - len(us[:n]))
    if len(data) > n + 7:                                       # SELECT.BIN with the appended modules
        end = n + 7 & ~7; tail = BASE + end; stock = stock + bytes(len(data) - n); o = o + bytes(len(data) - n)
    return carry(name, stock, data, o, BASE, ovlmap(name, tail), BASE, BASE + len(data), copies=tail)     # (TEAM VERSUS goes from there to its place in the executable)


def overlay(name, data):
    d, bad = _overlay(name, data)
    with open(regioncc.logs()[-1] + ".txt", "a") as f: f.write("\n".join(REPORT) + "\n")
    REPORT.clear()
    if bad: regioncc.log(k="refused", us=0, why="%d places of the copy (%s)" % (bad, os.path.basename(regioncc.logs()[-1]) + ".txt"), where=name); print("region: %s: %d places refused" % (name, bad))
    return d


# the patch files of the select screen and of the effects name the US file they were made for: 16 bytes of its SHA-1
DIGEST = {SELECT: "f307faecd168c26dd108f0f146cf0544", "SLUS_006.27": "2cbb0122b2e78a637c6ddd419356b81e"}


def select_ap8(d):
    m = ovlmap(SELECT); n, = struct.unpack_from("<I", d, 8); out = bytearray(d); out[12:28] = bytes.fromhex(DIGEST[SELECT])
    for i in range(n):
        o, = struct.unpack_from("<I", d, 28 + 8 * i)
        struct.pack_into("<I", out, 28 + 8 * i, m.addr(BASE + o, "d")[0] - BASE)
    return bytes(out)


def select2_ap8(d):
    """tools/ap/sel2build.py: frame ids, ranges (from the animations' base on: the same), call sites, the routine they are led to"""
    m = ovlmap(SELECT); out = bytearray(d); out[8:24] = bytes.fromhex(DIGEST[SELECT]); n, r, s, size = struct.unpack_from("<4I", d, 28); us = rd(US, *SELECT.split("/")); own = other(SELECT)
    word = lambda b, o: struct.unpack_from("<I", b, o)[0]; at = lambda o: m.addr(BASE + o, "d")[0] - BASE; code = 44 + 8 * n + 4 * r + 4 * s
    for k in [44 + 8 * i for i in range(n)] + [code - 4 * s + 4 * i for i in range(s)]: struct.pack_into("<I", out, k, at(word(d, k)))
    jal = lambda a: 0x0C000000 | a >> 2 & 0x3FFFFFF; play = 0x80030DD4; play_own = m.exe.addr(play, "j")[0]
    for k in range(code - 4 * s, code, 4):
        if word(us, word(d, k)) != jal(play) or word(own, word(out, k)) != jal(play_own): raise regionport.Refused("SELECT2.AP8: +%x is not a call of %08x" % (word(d, k), play))
    lui, ori = word(d, code + 4), word(d, code + 8); base = (lui & 0xFFFF) << 16 | ori & 0xFFFF; new = m.addr(base, "d")[0]
    if (lui >> 16, ori >> 16, word(d, code + size - 8)) != (0x3C09, 0x3529, jal(play) ^ 0x04000000): raise regionport.Refused("SELECT2.AP8: another routine")
    if n and {at(word(d, 44 + 8 * i)) - word(d, 44 + 8 * i) for i in range(n)} != {new - base}: raise regionport.Refused("SELECT2.AP8: the animations are not in one piece")
    struct.pack_into("<2I", out, code + 4, 0x3C090000 | new >> 16, 0x35290000 | new & 0xFFFF); struct.pack_into("<I", out, code + size - 8, jal(play_own) ^ 0x04000000)
    return bytes(out)


def eff_ae8(d):
    m = regionport.ExeMap(REGION); out = bytearray(d); n, = struct.unpack_from("<I", d, 12); out[16:32] = bytes.fromhex(DIGEST[EXE_US])
    for i in range(n):
        a, old = struct.unpack_from("<2I", d, 32 + 12 * i); b = m.addr(a, "d")[0]
        if struct.unpack("<I", other_exe(b, 4))[0] != old: raise regionport.Refused("EFF1.AE8: %08x is another word at %08x" % (a, b))
        struct.pack_into("<I", out, 32 + 12 * i, b)
    return bytes(out)


def unused(us, new, m):
    """what the build fills in the executable must be dead on this disc too"""
    import regionused
    at = [regionmap.BASE + k for k in range(0, min(len(us), len(new)), 4) if us[k:k + 4] != new[k:k + 4]]
    at += [a for x in regioncc.entries("piece") if regionport.LO <= x["us"] < regionport.HI for a in range(x["us"] & ~3, x["us"] + x["size"], 4)]; places = {}
    for a in at:
        if any(x <= a < y for x, y in regiongame.SAME): continue
        try: places[a] = m.place(a)
        except regionport.Unmapped: pass                        # (port() has it)
    r = regionused.used(places, REGION)
    REPORT.extend("REFUSED %08x: filled, but this disc uses it (%08x): %s +%x" % x for x in r)
    return len(r)


def behind_menu(own, us, menu, size):
    """SELECT.BIN's own place on the disc: OPDEMO.BIN may grow over its first sectors once the game loads the copy
    (tools/ach/xvach.py sync_module).  own: the file in the tree, us: the US one, menu: OPDEMO.BIN's length, size: the one in the
    file table -> (the file without those sectors, how many they are).  They are compiled code with the other region's
    addresses already, no change of the select's; tools/regionscan.py looks at them"""
    k = (size + 2047) // 2048 - (menu + 2047) // 2048; us = us[:len(own)].ljust(len(own), b"\0")
    if k < 0 or k * 2048 > len(own) or any(own[2048 * i:][:2048] == us[2048 * i:][:2048] for i in range(k)):
        raise regionport.Refused("SELECT.BIN: OPDEMO.BIN does not have the %d sectors in front" % k)
    return us[:k * 2048] + own[k * 2048:], k


def main(tree, name):
    from mkdisc import fix_sector
    G = regiongame.FOLDER
    lmap = json.load(open(os.path.join(tree, G, "work", "lba_map_disc.json" if G else "lba_map.json"))); ex = FILES[REGION][1]; bad = 0
    src, out = os.path.join(tree, G, "build", name + ".bin"), os.path.join(OUT, G, "build", name + ".bin")
    f = open(src, "rb")
    def read(lba, n):
        f.seek(lba * SS); b = f.read((n + 2047) // 2048 * SS)
        return b"".join(b[k + 24:k + 2072] for k in range(0, len(b), SS))[:n]
    write = {}
    e = read(*lmap[ex]); us, oth = rd(US, EXE_US), other(ex)
    m = (Exe if CODE else regionport.ExeMap)(REGION); ft = m.addr(FTABLE, "d")[0]
    d, b = carry(ex, us[HDR:], e[HDR:], oth[HDR:], regionmap.BASE, m, regionport.LO, regionport.HI, [(FTABLE, 8 * FTABLE_N, ft), *PICTURES, *((a, n, m.place(a)) for a, n in TABLES)], WORDS[REGION], regionport.HI); bad += b
    h = bytearray(oth[:HDR])                                    # start address etc.: our values, the rest stays (region text)
    for i in range(0, HDR, 4):
        if e[i:i + 4] == us[i:i + 4]: continue
        assert us[i:i + 4] == oth[i:i + 4], "header word %x differs" % i
        h[i:i + 4] = e[i:i + 4]; print("header +%x: %s -> %s" % (i, us[i:i + 4][::-1].hex(), e[i:i + 4][::-1].hex()))
    write[lmap[ex][0]] = bytes(h) + d
    if MSH: bad += unused(us[HDR:], e[HDR:], m)
    o = FTABLE - regionmap.BASE + HDR + 8; bcd = lambda x: (x >> 4) * 10 + (x & 15)
    at = (bcd(e[o]) * 60 + bcd(e[o + 1])) * 75 + bcd(e[o + 2]) - 150; n, = struct.unpack_from("<I", e, o + 4)
    for p in sorted(lmap):
        if p == SELECT and not G and at != lmap[p][0]:
            d, k = behind_menu(read(*lmap[p]), rd(US, *p.split("/")), lmap["P/P4/OPDEMO.BIN"][1], struct.unpack_from("<I", e, o + 12)[0])
            d, b = _overlay(p, d); bad += b; write[lmap[p][0] + k] = d[k * 2048:]
        elif p.startswith("P/P4/"):
            d, b = _overlay(p, read(*lmap[p])); bad += b; write[lmap[p][0]] = d
        elif p in CODE:
            d, b = _overlay(p, read(lmap[p][0], lmap[p][1] + 2047 & ~2047)); bad += b; write[lmap[p][0]] = d
    if not G and at != lmap[SELECT][0]: d, b = _overlay(SELECT, read(at, n)); bad += b; write[at] = d
    f.close()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out): os.remove(out)
    if os.environ.get("XV_PORT_KEEP"): shutil.copyfile(src, out)          # (to run this step again)
    else: shutil.move(src, out)
    with open(out, "r+b") as f:
        for lba, d in write.items():
            for k in range((len(d) + 2047) // 2048):
                f.seek((lba + k) * SS); s = bytearray(f.read(SS)); new = d[2048 * k:2048 * k + 2048].ljust(2048, b"\0")
                if s[24:2072] == new: continue
                s[24:2072] = new; fix_sector(s); f.seek((lba + k) * SS); f.write(s)
    import region, regionscan
    for l, w in regionscan.every(out):
        for i, lo, hi in regionscan.ram_tests(w): bad += 1; print("8 MB test that a 2 MB console passes: %08x and %08x in sector %d" % (lo, hi, l + i // 512))
    words = regionscan.differ(us[HDR:], other(ex)[HDR:], lambda a: regionmap.get(REGION).code(a)[0])
    for l, w in regionscan.every(out):
        for i, x, a in regionscan.us_words(w, words): bad += 1; print("word of the US executable left: %08x (at %08x) in sector %d +%x" % (x, a, l + i // 512, 4 * (i % 512)))
    if not MVC:                                                 # (MvC: tools/regioncheck.py)
        for l, o, kind, a in regionscan.left(out, os.environ["XV_PORT_DISC"] if MSH else region.CONF[REGION]["bin"], REGION, {l + k for l, d in write.items() for k in range((len(d) + 2047) // 2048)},
                                             [bytes.fromhex(x["data"]) for k in ("piece", "loose") for x in regioncc.entries(k)]):
            bad += 1; print("US address left: %08x (%s) in sector %d +%x" % (a, kind, l, o))
    open(out[:-4] + ".cue", "w").write('FILE "%s.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n' % name)
    sites = "\n".join(REPORT).split("== %s\n" % ex, 1)[1].split("\n== ", 1)[0] if MSH else ""     # changed words of the executable: a test asks for a switch among them
    sites = [[int(a, 16), int(n), int(b, 16)] for a, n, b in re.findall(r"^site  (\w+) \+(\d+) -> (\w+)", sites, re.M)]
    json.dump(dict(region=REGION, pieces=PIECES[ex] + sites), open(out[:-4] + ".region.json", "w"))      # tools/region.py use()
    for x in (".patches.json", ".sync.json"):
        if os.path.exists(src[:-4] + x): shutil.copyfile(src[:-4] + x, out[:-4] + x)       # (US addresses; tools/region.py ram())
    r = os.path.join(OUT, "work", REGION, name + "_port.txt"); os.makedirs(os.path.dirname(r), exist_ok=True); open(r, "w").write("\n".join(REPORT) + "\n")
    lits = regioncc.entries("refused")
    for x in lits: print("literal refused: %08x in %s: %s" % (x["us"], x["where"], x["why"]))
    for x in sorted({(x["us"], x["where"]) for x in regioncc.entries("high")}): print("literal above the executable, kept: %08x in %s" % x)
    print("%s: %d places refused, %d literals refused (%s)" % (out, bad, len(lits), r))
    return 1 if bad or lits else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
