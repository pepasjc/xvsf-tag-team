"""--blkz (docs/LOADTIME.md section 20): the head of a character's block on the disc, compressed.

A block is [head | pixel section].  In RAM the head is code (a0) | kind-6 set + relocation table (st) | sprite tables | sound
entries (sndbuild.head), each padded to whole sectors.  On the disc it is

    u16 offset of the streams, zeros, LZ4 stream of a0 | st, LZ4 stream of the tables, the sound entries as they are

read so that it ends where the head ends in RAM (the pixels behind it land in their place) and decoded forwards from the head's
start by tagload.c mgread / stagez.c.  The output must never pass the input that is still to be read: head() proves it."""
import functools, hashlib, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "mshvsf", "tools", "tagload"))
import lzb

CACHE = os.path.join(HERE, "..", "..", "work", "lz4")
sec = lambda n: (n + 2047) // 2048
pad = lambda b: b + bytes(-len(b) % 2048)


class NoRoom(AssertionError):
    """the tables fill their last sector: the output would reach the last literals' token.  A few bytes more give a sector"""


@functools.lru_cache(None)
def stream(raw, literal=0):
    """raw as an LZ4 stream; the last `literal` bytes are not matched"""
    name = os.path.join(CACHE, hashlib.sha1(raw).hexdigest() + "_%d" % literal)
    if os.path.exists(name): return open(name, "rb").read()
    body, tail = raw[:len(raw) - literal], raw[len(raw) - literal:]
    c = lzb.compress(body)
    ip, op = list(lzb._seqs(c))[-1]
    if tail:
        if lzb._is_literal_only(c, ip): c, tail = c[:ip], body[op:] + tail       # one literal run at the end
        n = len(tail) - 15
        c += bytes([min(len(tail), 15) << 4]) + (b"\xff" * (n // 255) + bytes([n % 255]) if n >= 0 else b"") + tail
    assert lzb.decompress(c, len(raw)) == raw
    os.makedirs(CACHE, exist_ok=True)
    open(name + ".tmp%d" % os.getpid(), "wb").write(c); os.replace(name + ".tmp%d" % os.getpid(), name)
    return c


def overrun(streams, end):
    """streams: [(stream, output offset, output size)], the last one ends at `end` -> the most the output passes the input"""
    ip0, worst = end - sum(len(c) for c, _, _ in streams), -end
    for c, at, size in streams:
        seqs = list(lzb._seqs(c)) + [(len(c), size)]
        assert seqs[-1][1] == size
        worst = max([worst] + [at + op - (ip0 + ip) for ip, op in seqs])      # (after a match: the input behind it)
        ip0 += len(c)
    return worst


def head(a0, st, tab, snd):
    a = pad(a0) + pad(st)
    end = len(a) + len(pad(tab))
    for literal in (0, 32, 64, 128, 256, 512, 1024, 2048):
        s = [(stream(a), 0, len(a)), (stream(tab, min(literal, len(tab))), len(a), len(tab))]
        if overrun(s, end) <= 0: break
    else: raise NoRoom("no safe place for the streams (%d + %d B)" % (len(a), len(tab)))
    z = s[0][0] + s[1][0]
    n = sec(len(z) + 2)
    f = bytes(n * 2048 - len(z)) + z
    f = (n * 2048 - len(z)).to_bytes(2, "little") + f[2:] + pad(snd)
    assert len(f) % 2048 == 0 and n * 2048 <= end
    return f
