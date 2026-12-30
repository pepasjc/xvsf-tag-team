"""XvSF 2 MB load time (--rdz, docs/LOADTIME.md section 12): compressed copies of the files every battle load reads.

The decoder is tools/snd/rdzx.c, compiled into the sound directory's code (tools/sndpatch.py, -DRDZ): the battle loader
reads the sound directory (sndres.S snd_list, 0x801e0000) before the stage, the VS screen data, the effects files and
the characters' code files, which are the files with a copy.  The design is MSHvSF 1.2's (games/mshvsf/tools/tagload/
rdz.c, lzb.py): each copy is an LZ4 block stream read so that it ends where the stock read of the raw file ends and
decoded forwards in place while the sectors arrive; dst then holds the stock read's bytes.

EXE (1 word, a trampoline, 14 words in place at RETRY_AT):
  0x8002de60  LOADFILE's `jal 0x8002dd40` (the raw read)  -> jal TRAMP
  TRAMP       15 words in the dead tail of the tag loader's chunk c (tools/mktagdisc.py CHUNKS, 0x80016bcc-0x80016ce8;
              its code ends at c_end, checked): byte 3 of the file's table entry (0 = no copy) and the sound directory's
              head and tail words decide between the raw read and rdz() in the directory.
Disc: the copies take the place of the raw copies in DMY.DAT (read order unchanged, fewer sectors); the raw files stay
where the trampoline's fallback finds them: the game's own files (file table entries point at them again, byte 3 = k),
our code / effects files appended after the image (their entries in the tag loader's directory sectors).
"""
import os, sys, struct, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "games", "mshvsf", "tools", "tagload"))
import lzb                                                   # MSHvSF 1.2's encoder / in-place proof (shared format)

LOADFILE_JAL, LOADFILE_JAL_ORIG = 0x8002de60, 0x0C00B750    # jal 0x8002dd40
RAWREAD = 0x8002dd40
TRAMP, TRAMP_END = 0x80016cac, 0x80016ce8                   # chunk c tail (dead range claimed by the tag loader)
FTABLE = 0x8003d91c
# The raw read's second half, rewritten in place (the size in sectors in fewer words): CdReadSync answers -1 when its own
# repeats failed as well (a command refused, 20 seconds gone).  The stock code goes on as if the file were there; here the
# whole read starts again, as it already does when Setloc or CdRead are refused (GitHub #24).  The data-ready
# callback goes first: a CdRead over a read that still runs takes that read's callback for the game's and leaves it
# installed (the game has none of its own).  libcd's CdReadBreak is not there to call, the tag loader's chunk e is in its
# place.  A CdRead that was refused needs no test here: CdReadSync sees it, repeats it and answers -1 in the end.
RETRY_AT, RETRY_SHA1 = 0x8002dd94, "a3898ab8ea05caadf4f44bd3909744523ccac7c1"      # (the 14 stock words)
_jal = lambda t: 0x0C000000 | (t >> 2 & 0x03FFFFFF)
RETRY = [0x8fa20014, 0x02402821, 0x244207ff, 0x000222c2,             # lw v0,size ; move a1,s2 ; addiu v0,0x7ff ; srl a0,v0,11
         _jal(0x800156a0), 0x34060080, 0x00002021,                   # jal CdRead ; li a2,0x80 ; move a0,zero
         _jal(0x800157a4), 0x02002821, 0x04410004, 0x8fa20014,       # jal CdReadSync ; move a1,s0 ; bgez v0,done ; lw v0,size
         _jal(0x800128d8), 0x00002021, 0x1000ffe5]                   # jal CdReadyCallback ; move a0,zero ; b again (done: lw ra)
RZN = 48                                                    # rdzx.c struct rzdir


def enabled():
    return "--rdz" in sys.argv


def pack(raw):
    """raw = the bytes the stock read writes (whole sectors) -> lzb.pack dict (cached by content in work/rzcache)"""
    assert len(raw) % 2048 == 0
    cache = os.path.join(ROOT, "work", "rzcache"); os.makedirs(cache, exist_ok=True)
    key = os.path.join(cache, hashlib.sha1(raw).hexdigest() + ".lzb")
    if os.path.exists(key):
        b = open(key, "rb").read(); soff, dlen = struct.unpack_from("<2I", b); p = dict(file=b[8:], soff=soff, dlen=dlen)
        p["guard"] = lzb.guard(p["file"][soff:len(p["file"]) - (len(raw) - dlen)])
    else:
        p = lzb.pack(raw)
        if p is None: return None
        open(key + ".tmp", "wb").write(struct.pack("<2I", p["soff"], p["dlen"]) + p["file"]); os.replace(key + ".tmp", key)
    f = p["file"]
    assert len(f) % 2048 == 0 and len(f) <= len(raw)
    assert lzb.decompress_n(f[p["soff"]:len(f) - (len(raw) - p["dlen"])], p["dlen"]) + f[len(f) - (len(raw) - p["dlen"]):] == raw
    assert p["guard"] < 0x10000
    return p


def rzdir_bytes(ents, stage_copies=None):
    """ents: [(copy msf 4 bytes, lzb.pack dict)] in marker order (k = 1..) -> struct rzdir (without its tail word).
    stage_copies (--vspre): [(k, [copy msf 4 bytes] x NST)] x NSK for AKE.PAC / SP_EFF2 / SP_EFF0 / SP_EFF1 (XVM1, RLE)
    (rdzx.c sk / smsf)"""
    assert len(ents) <= RZN
    b = struct.pack("<2I", 0x315a5258, len(ents))
    for m, p in ents:
        assert m[3] == 0
        assert len(p["file"]) % 2048 == 0 and len(p["file"]) >> 11 < 256 and p["dlen"] < 1 << 24
        b += m + struct.pack("<I2H", len(p["file"]) << 13 | p["dlen"], p["soff"], p["guard"])
    b += bytes(12 * (RZN - len(ents)))
    if stage_copies is not None:
        assert len(stage_copies) == NSK and all(len(ms) == NST for k, ms in stage_copies)
        b += bytes([k for k, ms in stage_copies] + [0] * (8 - NSK))
        for k, ms in stage_copies:
            for m in ms: assert m[3] == 0; b += m
    return b


NST, NSK = 11, 5                                            # stages 0..10, effects files with per-stage copies (rdzx.c)


TAIL_MAGIC = 0x5a52564c                                     # rz_dir.tail ('LVRZ'); head = the sound directory's 'XVS1'


def trampoline(rdz, tail_addr, head_magic):
    """15 words at TRAMP (a0 = file index, a1 = dst; called by LOADFILE in place of the raw read), hand-encoded:
        lui   t0, 0x8004
        sll   t1, a0, 3
        addu  t0, t0, t1
        lbu   t1, -0x26e1(t0)        byte 3 of the entry (0x8003d91f + 8 * idx): copy number k
        lui   t2, 0x801e
        beqz  t1, 0x8002dd40         no copy: the raw read
        lw    t3, 0(t2)              head: the sound directory's magic
        lw    t4, tail(t2)           tail: rz_dir.tail
        lui   t5, K >> 16
        ori   t5, t5, K & 0xffff     K = head magic ^ tail magic
        xor   t3, t3, t4
        bne   t3, t5, 0x8002dd40     directory not intact: the raw read
        nop
        j     rdz
        nop"""
    k = head_magic ^ TAIL_MAGIC
    assert tail_addr >> 16 == 0x801e and tail_addr & 0xffff < 0x8000
    T0, T1, T2, T3, T4, T5, A0 = 8, 9, 10, 11, 12, 13, 4
    I = lambda op, rs, rt, imm: op << 26 | rs << 21 | rt << 16 | (imm & 0xffff)
    R = lambda rs, rt, rd, sa, fn: rs << 21 | rt << 16 | rd << 11 | sa << 6 | fn
    br = lambda i, target: ((target - (TRAMP + 4 * i + 4)) >> 2)
    w = [I(0x0f, 0, T0, 0x8004), R(0, A0, T1, 3, 0), R(T0, T1, T0, 0, 0x21), I(0x24, T0, T1, -0x26e1),
         I(0x0f, 0, T2, 0x801e), None, I(0x23, T2, T3, 0), I(0x23, T2, T4, tail_addr & 0xffff),
         I(0x0f, 0, T5, k >> 16), I(0x0d, T5, T5, k & 0xffff), R(T3, T4, T3, 0, 0x26), None, 0,
         0x08000000 | (rdz >> 2 & 0x03ffffff), 0]
    for i, rs, rt, op in ((5, T1, 0, 0x04), (11, T3, T5, 0x05)):     # beq t1, zero / bne t3, t5
        d = br(i, RAWREAD)
        assert -0x8000 <= d < 0x8000
        w[i] = I(op, rs, rt, d)
    assert (TRAMP >> 28) == (rdz >> 28)
    code = struct.pack("<15I", *w)
    assert TRAMP + len(code) <= TRAMP_END
    return code


def exe_patches(exe_read, c_end, rdz, tail_addr, head_magic):
    assert c_end <= TRAMP, "rdz: the tag loader's chunk c reaches the trampoline (%08x)" % c_end
    assert struct.unpack("<I", exe_read(LOADFILE_JAL, 4))[0] == LOADFILE_JAL_ORIG, "rdz: LOADFILE call is not stock"
    assert hashlib.sha1(exe_read(RETRY_AT, 4 * len(RETRY))).hexdigest() == RETRY_SHA1, "rdz: the raw read is not stock"
    jal = struct.pack("<I", 0x0C000000 | (TRAMP >> 2 & 0x03FFFFFF))
    return [(TRAMP, trampoline(rdz, tail_addr, head_magic)), (LOADFILE_JAL, jal),
            (RETRY_AT, struct.pack("<%dI" % len(RETRY), *RETRY))]
