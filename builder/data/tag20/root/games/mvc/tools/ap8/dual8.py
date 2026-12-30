"""MvC 8 MB "dual blob" disc (2026-11-24, user rule: an 8 MB disc in 2 MB mode must behave EXACTLY like the 2 MB disc).

    python dual8.py D2.bin D8.bin OUT_NAME
D2 = the 2 MB final (mktag), D8 = the 8 MB build (mkap8) with the SAME flags.  The 8 MB build differs from D2 below D2's
end only in its EXE and in the loader blob item (2 MB loader relinked + the 8 MB stub); the 8 MB items are appended.
OUT = D2 byte for byte (2 MB blob, EXE) + D8's appended 8 MB items at the same sectors + D8's 8 MB blob as a NEW item
at the end + an EXE boot chain change in the zero (BSS) area only:
    old chain exit (j 0x800106e0) -> DUAL (0x8014dc00):
        8 MB test, open-bus proof: hi := A, read lo, read hi == A; hi := ~A, read lo, read hi == ~A; lo unchanged
        (a 2 MB console mirrors (lo changes) or floats (hi reads back the lo value), so only real upper RAM passes)
        8 MB: blobent (0x8001b4d4 MSF, 0x8001b4d8 size) -> the 8 MB blob, and every other EXE word D8 has for its blob
        both: copy WIPE to 0x801ff800, j BOOT8 (D8's 8 MB boot stub at 0x8014d800, unchanged; its own test again)
    BOOT8's exit -> WIPE: clears 0x8014d800-0x8014e000 (both stubs), j 0x800106e0.
    --sel8 (docs/LOADTIME.md 15): D8's late loader sits in the stub page at LL_SRC; DUAL's 8 MB branch copies it to
    LL_AT in upper RAM and points RD (0x80024800) at it: the select engine's image is read from the disc at the game's
    first file read.  The 2 MB path runs the same instructions as without it and the WIPE clears the same page.
    The directory items hold the loader's planning code, linked against the blob (tagload.c PLANOVL): D8's differ from D2's
    and go behind the 8 MB blob, whose position words for them are changed.
In 2 MB mode nothing but the test touches RAM (the test word is restored at once) and the stubs wipe themselves: the RAM
the game starts with equals D2's, and every battle reads D2's blob."""
import json, os, shutil, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT = os.path.abspath(os.path.join(GAME, "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "tools"), os.path.join(GAME, "tools", "diag")]
from mkdisc import fix_sector
from mipsasm import Asm
import diag, region

SS = 2352
EXE_BASE, EXE_HDR = 0x80010000, 0x800
BLOBENT = 0x8001b4d4
ENTRY = 0x800106e0
BOOT8, DUAL, WIPE_AT, ZEND = 0x8014d800, 0x8014da00, 0x801ff800, 0x8014e000
SEL8_SRC = 0x80143000                    # (l15: the select engine's installer + image here, below BOOT8; since l16 none)
LL_SRC, LL_AT = 0x8014dd80, 0x807fe000   # mkap8.py SEL8_LL_SRC / SEL8_LL: the select engine's late loader (D8, 8 MB only)
RD_AT = 0x80024800


def j(t): return 0x08000000 | (t >> 2 & 0x3FFFFFF)
def bcd(x): return (x // 10) << 4 | x % 10
def msf_word(lba):
    l = lba + 150
    return bcd(l // 4500) | bcd(l // 75 % 60) << 8 | bcd(l % 75) << 16
def lba_of(m):
    u = lambda b: (b >> 4) * 10 + (b & 15)
    return u(m & 0xff) * 4500 + u(m >> 8 & 0xff) * 75 + u(m >> 16 & 0xff) - 150


def read_exe(path):
    lba, sz = diag.find_exe(path)
    f = open(path, "rb"); e = bytearray()
    for s in range((sz + 2047) // 2048):
        f.seek((lba + s) * SS + 24); e += f.read(2048)
    return lba, sz, e


def low(w, at, get):
    """the instruction w for the word `at` of the executable (`addiu`, its lui in front of it, get(address) = a word there) with
    the lower half this region needs: the DUAL code writes it at run time, where the end of a region build does not see it"""
    hi = get(at - 4); assert hi >> 26 == 15 and w >> 26 == 9 and w >> 21 & 31 == hi >> 16 & 31, "%08x: no lui + addiu" % at
    a = ((hi & 0xFFFF) << 16) + ((w & 0xFFFF) ^ 0x8000) - 0x8000; b = region.at(a)
    assert (b + 0x8000 ^ a + 0x8000) >> 16 == 0, "%08x: %08x needs another upper half" % (at, b)
    return w & 0xFFFF0000 | b & 0xFFFF


def own_items(bad, items):
    """[(lba, sectors)] of the directory items that differ in the sectors `bad`"""
    return [(l, n) for l, n, nm in items if nm in ("dirx", "solo_dir", "solo_dir2") and any(l <= s < l + n for s in bad)]


def point(raw, repl, size):
    """the blob's position words (raw: its disc sectors): old -> new lba; its last word keeps the sum of its words at 0"""
    word = lambda i: struct.unpack_from("<I", raw, i)[0]
    last = (size - 4) // 2048 * SS + 24 + (size - 4) % 2048
    for old, new in repl:
        w = struct.pack("<I", msf_word(old))
        hits = [i for i in range(24, len(raw), 4) if i % SS - 24 in range(0, 2048, 4) and raw[i:i + 3] == w[:3]]
        assert len(hits) == 1, ("position word of the item at %d" % old, hits)
        was = word(hits[0]); raw[hits[0]:hits[0] + 3] = struct.pack("<I", msf_word(new))[:3]
        struct.pack_into("<I", raw, last, word(last) + was - word(hits[0]) & 0xFFFFFFFF)


def main(d2, d8, name):
    n2, n8 = os.path.getsize(d2) // SS, os.path.getsize(d8) // SS
    la2, sz2, E2 = read_exe(d2); la8, sz8, E8 = read_exe(d8)
    assert (la2, sz2) == (la8, sz8), "EXE location differs"
    off = lambda a: a - EXE_BASE + EXE_HDR
    w = lambda E, a: struct.unpack_from("<I", E, off(a))[0]
    bmsf, bsz = w(E8, BLOBENT), w(E8, BLOBENT + 4)
    assert w(E2, BLOBENT) == bmsf, "blob item not in the same place"
    blba, bsec = lba_of(bmsf), (bsz + 2047) // 2048
    # ---- layout check: below n2 only EXE sectors and the blob item may differ ----
    A, B = open(d2, "rb"), open(d8, "rb"); bad = []
    exe_secs = set(range(la2, la2 + (sz2 + 2047) // 2048)); blob_secs = set(range(blba, blba + bsec))
    CH = 1024
    for s0 in range(0, n2, CH):
        a = A.read(SS * CH); b = B.read(SS * CH)
        if a == b: continue
        for k in range(min(len(a), len(b)) // SS):
            s = s0 + k
            if a[k * SS:(k + 1) * SS] != b[k * SS:(k + 1) * SS] and s not in exe_secs and s not in blob_secs: bad.append(s)
    ip = d8[:-4] + ".items.json"
    own = own_items(bad, json.load(open(ip)) if bad and os.path.exists(ip) else [])
    bad = [s for s in bad if not any(l <= s < l + n for l, n in own)]
    assert not bad, ("sectors differ outside EXE / blob", bad[:20])
    # ---- EXE words D8 has for its blob (outside the boot area) ----
    lo = SEL8_SRC if any(E8[off(SEL8_SRC):off(BOOT8)]) else BOOT8   # boot area: [lo, ZEND) (the sel8 payload when D8 has one)
    words = [(EXE_BASE + i - EXE_HDR, struct.unpack_from("<I", E8, i)[0]) for i in range(EXE_HDR, sz2, 4)
             if E2[i:i + 4] != E8[i:i + 4] and not (lo <= EXE_BASE + i - EXE_HDR < ZEND)]
    chain = [(a, v) for a, v in words if v == j(BOOT8)]
    assert len(chain) == 1, chain
    chain_at = chain[0][0]; assert w(E2, chain_at) == j(ENTRY), hex(w(E2, chain_at))
    blobw = [(a, v) for a, v in words if a != chain_at and a not in (BLOBENT, BLOBENT + 4)]
    extra = sorted(a for a, v in blobw if a not in (0x8001412c,))
    assert not extra, ("EXE differs beyond the blob words: D2 and D8 not built from the same flags?", [hex(x) for x in extra])
    new_lba = n8
    blobw = [(a, low(v, a, lambda x: w(E8, x))) for a, v in blobw]
    blobw += [(BLOBENT, msf_word(new_lba)), (BLOBENT + 4, bsz)]
    print("dual8: blob %d B at lba %d -> appended at %d; 8 MB-only EXE words %s" % (bsz, blba, new_lba,
          ", ".join("%08x=%08x" % (a, v) for a, v in blobw)))
    # ---- BOOT8 (D8, unchanged) + its exit -> WIPE ----
    E = bytearray(E2)
    assert E[off(lo):off(ZEND)] == bytes(ZEND - lo), "D2 boot area not zero"
    boot8 = bytearray(E8[off(lo):off(DUAL)])             # BOOT8 (+ the sel8 payload below it)
    ll = bytes(E8[off(LL_SRC):off(ZEND)]).rstrip(b"\0")
    ll += bytes(-len(ll) % 4)
    assert E8[off(DUAL):off(LL_SRC)] == bytes(LL_SRC - DUAL), "D8 uses the DUAL area"
    ex = [i for i in range(0, len(boot8) - 8, 4)
          if struct.unpack_from("<3I", boot8, i) == (0x3C080000 | ENTRY >> 16, 0x35080000 | ENTRY & 0xFFFF, 0x01000008)]
    assert len(ex) == 1, ex                              # lui t0, 0x8001; ori t0, 0x06e0; jr t0 (the chain's last 'done')
    struct.pack_into("<2I", boot8, ex[0], 0x3C080000 | WIPE_AT >> 16, 0x35080000 | WIPE_AT & 0xFFFF)
    # ---- WIPE (runs at WIPE_AT) ----
    wa = Asm(WIPE_AT)
    wa.lui("$t0", lo >> 16); wa.ori("$t0", "$t0", lo & 0xFFFF)
    wa.lui("$t1", ZEND >> 16); wa.ori("$t1", "$t1", ZEND & 0xFFFF)
    wa.label("wl"); wa.sw("$zero", 0, "$t0"); wa.addiu("$t0", "$t0", 4); wa.bne("$t0", "$t1", "wl"); wa.nop()
    wa.word(j(ENTRY)); wa.nop()
    wipe = wa.assemble()
    # ---- DUAL ----
    a = Asm(DUAL)
    def li(r, v): a.lui(r, v >> 16 & 0xFFFF); a.ori(r, r, v & 0xFFFF)
    li("$t0", 0x80085800); li("$t2", region.at(0x800858ac) - 0xac + 0x600000)   # (region build: 6 MB above where the word is there)
    a.lw("$t1", 0xac, "$t0"); a.nop()                    # lo
    a.word(0x01205827)                                   # nor t3, t1, zero: A = ~lo
    a.sw("$t3", 0xac, "$t2"); a.lw("$t5", 0xac, "$t0"); a.lw("$t4", 0xac, "$t2"); a.nop()   # hi := A; read lo; read hi
    a.bne("$t4", "$t3", "no2"); a.nop()
    a.bne("$t5", "$t1", "no2"); a.nop()
    a.lui("$t6", 0x5a5a); a.ori("$t6", "$t6", 0xa5a5); a.word(0x01cb7026)   # xor t6, t6, t3: B = A ^ 0x5a5aa5a5 (!= A)
    a.sw("$t6", 0xac, "$t2"); a.lw("$t5", 0xac, "$t0"); a.lw("$t4", 0xac, "$t2"); a.nop()
    a.bne("$t4", "$t6", "no2"); a.nop()
    a.bne("$t5", "$t1", "no2"); a.nop()
    for adr, v in blobw:                                 # 8 MB: the 8 MB blob
        li("$t7", adr); li("$t8", v); a.sw("$t8", 0, "$t7")
    if struct.pack("<I", 0x8D09FF50) in boot8:           # --ram8opt (mkap8.fr8_menu's call of sel8_menu): 8MB MODE OFF (sel8.c M8W2): the 2 MB disc's blob size, word, position
        li("$t7", 0x807dff44)
        for k, adr in enumerate((BLOBENT + 4, 0x8001412c, BLOBENT)):
            li("$t8", low(w(E2, adr), adr, lambda x: w(E2, x)) if adr == 0x8001412c else w(E2, adr)); a.sw("$t8", 4 * k, "$t7")
    if ll:                                               # 8 MB, --sel8: the late loader up, RD -> it
        li("$t7", LL_SRC); li("$t8", LL_AT); li("$t9", LL_SRC + len(ll))
        a.label("llc"); a.lw("$t3", 0, "$t7"); a.addiu("$t7", "$t7", 4); a.sw("$t3", 0, "$t8"); a.bne("$t7", "$t9", "llc")
        a.addiu("$t8", "$t8", 4)
        li("$t7", RD_AT); li("$t8", j(LL_AT)); a.sw("$t8", 0, "$t7"); a.sw("$zero", 4, "$t7")
    a.label("no2")
    a.sw("$t1", 0xac, "$t0")                             # lo back (a mirror wrote it)
    li("$t0", DUAL + 0x300); li("$t1", WIPE_AT); a.addiu("$t2", "$zero", len(wipe) // 4)   # WIPE image -> WIPE_AT
    a.label("cp"); a.lw("$t3", 0, "$t0"); a.addiu("$t0", "$t0", 4); a.addiu("$t2", "$t2", -1); a.sw("$t3", 0, "$t1")
    a.bne("$t2", "$zero", "cp"); a.addiu("$t1", "$t1", 4)
    a.word(j(BOOT8)); a.nop()
    dual = a.assemble()
    assert len(dual) <= 0x300 and DUAL + 0x300 + len(wipe) <= LL_SRC
    E[off(lo):off(lo) + len(boot8)] = boot8
    E[off(DUAL):off(DUAL) + len(dual)] = dual
    E[off(DUAL + 0x300):off(DUAL + 0x300) + len(wipe)] = wipe
    E[off(LL_SRC):off(LL_SRC) + len(ll)] = ll
    struct.pack_into("<I", E, off(chain_at), j(DUAL))
    # ---- write OUT ----
    out = os.path.join(GAME, "build", name + ".bin")
    shutil.copyfile(d2, out)
    with open(out, "r+b") as O, open(d8, "rb") as B:
        O.seek(n2 * SS); B.seek(n2 * SS)
        while True:
            c = B.read(SS * 4096)
            if not c: break
            O.write(c)
        at = new_lba + bsec; repl = []
        for l, n in own: repl.append((l, at)); at += n
        B.seek(blba * SS); raw = bytearray(B.read(SS * bsec))
        point(raw, repl, bsz)
        assert sum(struct.unpack("<%dI" % (bsz // 4), b"".join(raw[k * SS + 24:k * SS + 24 + 2048] for k in range(bsec))[:bsz])) & 0xFFFFFFFF == 0, "blob sum"
        for l, n in own: B.seek(l * SS); raw += B.read(SS * n)
        for k in range(len(raw) // SS):                  # the 8 MB blob and its directories, re-addressed
            s = raw[k * SS:(k + 1) * SS]
            l = new_lba + k + 150
            s[12:15] = bytes([bcd(l // 4500), bcd(l // 75 % 60), bcd(l % 75)])
            fix_sector(s); O.write(s)
    with open(out, "r+b") as O:                          # EXE sectors
        for s in range((sz2 + 2047) // 2048):
            if E[s * 2048:(s + 1) * 2048] == E2[s * 2048:(s + 1) * 2048]: continue
            O.seek((la2 + s) * SS); sec = bytearray(O.read(SS)); sec[24:24 + 2048] = E[s * 2048:(s + 1) * 2048]
            fix_sector(sec); O.seek((la2 + s) * SS); O.write(sec)
    json.dump({"blob_lba": new_lba, "blob_size": bsz, "d2": os.path.basename(d2), "d8": os.path.basename(d8)},
              open(os.path.join(GAME, "build", name + ".dual.json"), "w"))
    open(os.path.join(GAME, "build", name + ".cue"), "w").write(
        'FILE "%s.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n' % name)
    print("dual8: %s.bin %d sectors (D2 %d, D8 %d + blob %d + directories %d)" % (name, at, n2, n8, bsec, at - new_lba - bsec))


if __name__ == "__main__":
    main(*sys.argv[1:4])
