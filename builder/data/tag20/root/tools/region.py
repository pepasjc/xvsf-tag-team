"""Region configuration for the X-Men vs. Street Fighter tag hack tools.

    XV_REGION=us (default)   SLUS-00627, disc/xvsf.bin               - every address is a US address
    XV_REGION=jp             SLPS-01284, disc/jap/...(Japan).bin     - addresses are mapped from the US
                                                                      ones by tools/regionmap.py

The patch modules and the loader keep US addresses in their source.  For another region
    A(addr)        maps a data address / table / variable          (regionmap.data)
    F(addr)        maps a function entry or jump target            (regionmap.entry)
    C(addr)        maps a position inside code (hook site)         (regionmap.code)
and tools/retarget.py converts the assembled patch lists.  For "us" all three are the identity
and none of that code runs, so the US build cannot change.
"""
import os
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REGION = os.environ.get("XV_REGION", "us").lower()
assert REGION in ("us", "jp"), REGION

CONF = {
    "us": dict(bin=os.path.join(ROOT, "disc", "xvsf.bin"), cue=os.path.join(ROOT, "disc", "xvsf.cue"),
               files=os.path.join(ROOT, "disc", "files"), lmap=os.path.join(ROOT, "work", "lba_map.json"),
               exe="SLUS_006.27", serial="SLUS-00627", disc="xvsf_tag23", tagdir="tagload"),
    "jp": dict(bin=os.path.join(ROOT, "disc", "jap", "X-Men vs. Street Fighter - EX Edition (Japan).bin"),
               cue=os.path.join(ROOT, "disc", "jap", "X-Men vs. Street Fighter - EX Edition (Japan).cue"),
               files=os.path.join(ROOT, "work", "jap", "files"), lmap=os.path.join(ROOT, "work", "jap", "lba_map.json"),
               exe="SLPS_012.84", serial="SLPS-01284", disc="xvsfj_tag23", tagdir=os.path.join("tagload", "jp")),
}
PORT = os.environ.get("XV_PORT")                 # a build in a region tree (tools/regiontree.py): US addresses, the other region's data
BOOT_ITER = {"us": 23, "jp": 15}[REGION]      # harness: 150-frame steps (start tapped on odd ones) until the title screen waits
BIN, CUE, FILES, LMAP, EXE, SERIAL, DISC, TAGDIR = (CONF[REGION][k] for k in ("bin", "cue", "files", "lmap", "exe", "serial", "disc", "tagdir"))
EXEPATH = os.path.join(FILES, EXE)


def _rm():
    import regionmap
    return regionmap.get(REGION)


def A(addr):
    return addr if REGION == "us" else _rm().data(addr)[0]


def F(addr):
    return addr if REGION == "us" else _rm().entry(addr)[0]


def C(addr):
    return addr if REGION == "us" else _rm().code(addr)[0]


def room(ranges):
    """{name: (US address, end)} dead places for the hack's code -> those of this build: where the other region's game uses one or
    does not have it, another dead place (regiongame.py `moved`; checked at the end, tools/regionused.py)"""
    if not PORT: return ranges
    moved = _finish().regiongame.MOVED
    return {k: (moved[r], moved[r] + r[1] - r[0]) if r in moved else r for k, r in ranges.items()}


def free(places):
    """((US address, end), ..) free places a packer fills with units of code -> those of this build (regiongame.py `free`)"""
    return _finish().regiongame.FREE.get(tuple(places), places) if PORT else places


def code_in_exe(chunks):
    """[(US address, bytes)] of the executable are code from end to end: a branch from one to another gets its new distance at
    the end of a region build"""
    if PORT:
        _finish(); import regioncc
        for a, d in chunks: regioncc.log(k="code", us=a, size=len(d))
    return chunks


def ovl(change, data, name, base):
    """change(bytes) -> bytes of a code overlay file.  In a region tree `data` is the other region's file: the change is made to
    the US file and carried over (tools/regionport.py)"""
    if not PORT: return change(data)
    import sys
    sys.path.insert(0, os.path.join(os.environ["XV_PORT_ROOT"], "tools"))
    try: import regionport
    finally: sys.path.pop(0)
    us = open(os.path.join(os.environ["XV_PORT_ROOT"], "disc", "files", *name.split("/")), "rb").read()
    return regionport.overlay(PORT, us, change(us), data, base)[0]


def us_file(name, data):
    """the US disc's file in a region tree (patch data that names places in it), else `data`"""
    return open(os.path.join(os.environ["XV_PORT_ROOT"], "disc", "files", *name.split("/")), "rb").read() if PORT else data


US_FILES = os.path.join(os.environ["XV_PORT_ROOT"], "disc", "files") if PORT else FILES     # the US disc's files, for tools that know places in them


def stock_code(a, n, read):
    """n bytes of the executable at an address the compiled code uses (region tree: the other region's address and file)"""
    if not PORT: return read(a, n)
    return _finish().other_exe(a, n)


def at(a):
    """a US address of the executable or of the hack's own code, as the finished image has it: for words in disc items, which
    the end of a region build does not carry over"""
    if not PORT: return a
    _finish(); import regioncc
    return regioncc.at(a)


def code(data, base=0x80000000):
    """code put together in Python (tools/mipsasm.py, lists of words) for a disc item or for RAM: the executable's addresses in
    it -> the other region's.  Not for patches of the executable or of a code overlay (the end of the build does those)"""
    if not PORT: return data
    _finish(); import regioncc, regionport
    d = regionport.loose(PORT, data, base); regioncc.log(k="loose", data=d.hex(), at=base)      # (proven: tools/regionscan.py)
    return d


def returns(data):
    """a routine that travels with a data file and ends with a jump into the executable (lui, ori, jr) -> the other region's"""
    if not PORT: return data
    _finish(); import numpy, regionscan; b = bytearray(data)
    for k, a in regionscan.jumps(numpy.frombuffer(data[:len(data) & ~3], "<u4")): b[4 * k - 4:4 * k + 8] = code(bytes(b[4 * k - 4:4 * k + 8]), 0x80100000)
    return bytes(b)


def file_at(name, offset, need=4):
    """where the code at `offset` of a US file is in the other region's file"""
    if not PORT: return offset
    return _finish().file_map(name).place(offset, need)


def set_at(name, offset):
    """file_at() for an offset that a set of restored frames holds.  The sets of a region recipe are made of the user's disc, those
    of a region tree (tools/regiontree.py) of the US one"""
    if PORT:
        _finish(); import regionus
        if regionus.recorded("places"): return offset
    return file_at(name, offset)


def ovl_words(name, words):
    """[(US address, word before, word after)] a run-time patch of a code overlay checks and writes -> the other region's"""
    if not PORT: return words
    f = _finish(); import regionport, struct
    m, us, o = f.ovlmap(name), f.rd(f.US, *name.split("/")), f.other(name); r = []
    for k in (1, 2):
        d = bytearray(us)
        for x in words: struct.pack_into("<I", d, x[0] - m.base, x[k])
        r.append(regionport.port(us, bytes(d), o, m.base, m, fill=False)[0])
    n = len(o) // 4 * 4; a, b = (struct.unpack("<%dI" % (n // 4), x[:n]) for x in r)
    return [(m.base + 4 * i, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y]


def ovl_words_at(name, data, places):
    """the words of a patched code overlay (US file `data`) at US addresses, as the finished image has them"""
    import struct
    if not PORT: base = {"DAT/OPDEMO.BIN": 0x80094800}[name]; return [struct.unpack_from("<I", data, a - base)[0] for a in places]
    m = _finish().ovlmap(name); d = finish(name, data)
    return [struct.unpack_from("<I", d, m.addr(a, "d")[0] - m.base)[0] for a in places]


def _finish():
    import sys
    sys.path.insert(0, os.path.join(os.environ["XV_PORT_ROOT"], "tools"))
    try: import regionfinish
    finally: sys.path.pop(0)
    return regionfinish


def raw(name, a, n):
    """n bytes at the US address `a` of a code overlay file are data without addresses (the end of a region build copies them)"""
    if PORT: _finish(); import regioncc; regioncc.raw(name, a, n)


def exe_words(words):
    """[(US address, stock word, new word)] a disc item writes into the executable at run time -> the other region's"""
    return _finish().exe_words(words) if PORT else words


def stock_words(words):
    """[(US address, stock word)] of the executable -> the other region's"""
    if not PORT: return words
    import struct
    f = _finish(); us = f.rd(f.US, f.EXE_US); r = []
    for a, w in words:
        assert struct.unpack_from("<I", us, a - 0x80010000 + 0x800)[0] == w, "%08x: %08x is not the stock word" % (a, w)
        r.append((at(a), struct.unpack("<I", f.other_exe(at(a), 4))[0]))
    return r


def finish(name, data):
    """a patched code overlay on its way to a packed or second copy: in a region tree the US one with its changes -> the other
    region's (the copies in place are done at the end, tools/regionfinish.py)"""
    return _finish().overlay(name, data) if PORT and name.startswith(("P/P4/", "DAT/")) else data


def select_ap8(d):
    """SELECT.AP8 (tools/mkap8disc.py): the places in SELECT.BIN its patches go to"""
    return _finish().select_ap8(d) if PORT else d


def select2_ap8(d):
    """SELECT2.AP8: the same for the second set of the select screen, with its call sites and its routine"""
    return _finish().select2_ap8(d) if PORT else d


def is_stock(name, data, sha1):
    """a whole file of the US disc by its SHA-1.  A region build has US code files without the words its disc lacks
    (tools/regionus.py): the file as the build started with it"""
    import hashlib
    if hashlib.sha1(data).hexdigest() == sha1: return True
    if not PORT: return False
    f = _finish(); us = next((n for n in f.CODE or [name] if name in (n, n.split("/")[-1])), None)
    return us is not None and f.rd(f.US, *us.split("/")) == data


def same_code(at, data, sha1):
    """`data` = code of the US executable at `at`, by its SHA-1.  Without a US disc (is_stock) the executable has zeros for the words
    that the user's disc lacks: then it is the code as the build started with it"""
    import hashlib
    if hashlib.sha1(data).hexdigest() == sha1: return True
    if not PORT: return False
    f = _finish(); import regionmap
    o = at - regionmap.BASE + regionmap.HDR
    return bool(lacking(at, len(data))) and f.rd(f.US, f.EXE_US)[o:o + len(data)] == data


def lacking(at, n):
    """{index of a word} in the n bytes of the US executable at `at` that the user's disc lacks, zeros in the build"""
    if not PORT: return set()
    f = _finish(); import regionmap, regionus
    lost = regionus.recorded("missing"); o = at - regionmap.BASE + regionmap.HDR
    return {i - o // 4 for i in regionus.unpack(lost[f.EXE_US]) if o <= 4 * i < o + n} if lost else set()


def patched_for(name, data, sha1, at):
    """the US file a patch was made for, and in a region tree also the other region's when the animation block at `at` is the same"""
    import hashlib, struct
    if hashlib.sha1(data).hexdigest() == sha1: return True
    us = us_file(name, data)
    if hashlib.sha1(us).hexdigest() != sha1 or len(us) != len(data): return False
    end = at + struct.unpack_from("<4I", us, at)[2]
    return us[at:end] == data[at:end]


def eff_ae8(d):
    """EFF1.AE8 (tools/mkap8disc.py): the effect tables' places in the executable"""
    return _finish().eff_ae8(d) if PORT else d


OK = {"us": "cross", "jp": "circle"}[REGION]      # harness: the button the menus take (character select and fights: the same in both)

_own = []                                        # [(US address, size, address here)] of the hack's compiled pieces, per image


def use(cue):
    """harness: the image under test (its NAME.region.json from tools/regionfinish.py says where the hack's own code and data are)"""
    import json
    p = os.path.splitext(cue)[0] + ".region.json"
    if REGION != "us": _own[:] = json.load(open(p))["pieces"] if os.path.exists(p) else []


def _end():
    import regiongame
    return regiongame.EXE_END


def ram(addr):
    """address used by a test harness: EXE variables are mapped, the dynamic area (stage heap and
    above, XvSF 0x80098000..) and the BIOS/low area are the same in every region"""
    if REGION == "us" or addr < 0x80010000 or addr >= _end(): return addr
    for a, n, b in _own:
        if a <= addr < a + n: return b + addr - a
    r = _rm()
    try: return r.data(addr)[0]
    except Exception: pass
    try: return r.entry(addr)[0]
    except Exception: pass
    try: return r.code(addr)[0]                              # a word inside a routine (a patched site)
    except Exception: pass
    # HARNESS ONLY (never used by the build): an unreferenced address inside an array moves with the
    # array, i.e. with the nearest referenced symbol below it (at most 0x100 away)
    import bisect
    k = bisect.bisect_right(r.skeys, addr) - 1
    if k >= 0 and addr - r.skeys[k] <= 0x100: return r.seen[r.skeys[k]][0] + (addr - r.skeys[k])
    raise KeyError(f"{addr:08x}: no mapping for the harness")


def harness(e, cue):
    """an emulator object (ram / poke) that takes the tests' US addresses for the image under test; US: nothing changes"""
    if REGION == "us" or getattr(e, "region", None): return e
    use(cue); peek, poke, word, e.region = e.ram, e.poke, e.u32, REGION; e.native, e.peek = poke, peek
    e.ram = lambda a, n: peek(ram(a), n)
    e.poke = lambda a, d: poke(ram(a), d)
    e.u32 = lambda a: unram(word(a))                         # (a pointer to a fighter: the tests go on with it)
    return e


def overlay(name, addr):
    """harness: a place in a code overlay (US address, file such as "P/P4/SELECT.BIN") in the image under test"""
    if REGION == "us": return addr
    import regiongame, regionport
    us, other = (open(os.path.join(regiongame.files(r), *name.split("/")), "rb").read() for r in ("us", REGION))
    return regionport.OvlMap(REGION, us, other, regiongame.CODE.get(name, (0x80098000,))[0]).addr(addr, "d")[0]


_inv = None


def unram(v):
    """a pointer READ from the other region's RAM, turned back into the US address the harness scripts
    expect (only values that are the image of a referenced EXE data address: objects, tables)"""
    global _inv
    if REGION == "us" or not (0x80010000 <= v < _end()): return v
    for a, n, b in _own:
        if b <= v < b + n: return a + v - b
    if _inv is None: _inv = {j: a for a, (j, n) in _rm().seen.items()}; _inv[0] = sorted(_inv)
    if v in _inv: return _inv[v]
    import bisect
    k = bisect.bisect_right(_inv[0], v) - 1                  # inside an array (an entry of the voice table): with the symbol below it, if that leads back
    if k < 0: return v
    a = _inv[_inv[0][k]] + v - _inv[0][k]
    try: return a if ram(a) == v else v
    except KeyError: return v
