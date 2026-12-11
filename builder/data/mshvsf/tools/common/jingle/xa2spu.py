"""XA ADPCM -> SPU ADPCM, lossless repack (docs/JINGLE.md).

An XA sound group (128 bytes: 16 bytes of unit parameters, 112 of samples) holds 8 4-bit units of 28 samples; a stereo
stream puts the left channel in the even units.  An SPU ADPCM block (16 bytes: shift / filter, flags, 14 bytes) holds 28
samples of one channel with the same filters 0-3, shift rule (13-15 = 9), rounding and clamp.  So every XA unit becomes
one SPU block bit for bit: the voice decodes the same samples as the CD-ROM's XA decoder (before each path's own
resampler / interpolation to 44.1 kHz).

    extract(image, lba0, lba1, file, chan) -> (rate, [128-byte sound groups])   raw 2352-byte image, Mode 2 Form 2 audio
    interleave(left, right) -> (disc bytes, stride)   sector-interleaved channels for the streamed read
    repack(groups, nsamples) -> (left, right)     SPU block streams (bytes), nsamples per channel (rounded up to 28);
                                                  the last block has flags 1 (end + mute: the voice stops, as the XA cut)
    decode_xa(groups) / decode_spu(blocks)        reference decoders (tests)

    python common/jingle/xa2spu.py IMAGE LBA0 LBA1 FILE CHAN NSAMPLES OUT.bin     writes left + right
"""
import struct
import sys

SECTOR = 2352
F0 = (0, 60, 115, 98, 122)
F1 = (0, 0, -52, -55, -60)


def extract(image, lba0, lba1, file, chan):
    """Sound groups of the XA audio sectors lba0..lba1 (inclusive) whose subheader is file / chan (4-bit stereo only)."""
    out, rate = [], None
    with open(image, "rb") as f:
        f.seek(lba0 * SECTOR)
        data = f.read((lba1 - lba0 + 1) * SECTOR)
    for s in range(0, len(data) - SECTOR + 1, SECTOR):
        sub = data[s + 16:s + 24]
        if sub[0] != file or sub[1] != chan or not sub[2] & 0x04:
            continue
        ci = sub[3]
        assert ci & 1 and not ci & 0x10, "xa2spu: only 4-bit stereo (coding info %02x)" % ci
        r = 18900 if ci & 4 else 37800
        assert rate in (None, r), "xa2spu: rate changes inside the stream"
        rate = r
        out += [data[s + 24 + 128 * g:s + 24 + 128 * (g + 1)] for g in range(18)]
    return rate, out


def _unit_block(g, u):
    """XA unit u of sound group g -> 16-byte SPU block (flags 0)."""
    p = g[4 + u]
    b = bytearray(16)
    b[0] = (p & 0x0f) | ((p >> 4) & 3) << 4
    nib = [(g[16 + i * 4 + (u >> 1)] >> (4 * (u & 1))) & 15 for i in range(28)]
    for k in range(14):
        b[2 + k] = nib[2 * k] | nib[2 * k + 1] << 4
    return bytes(b)


def repack(groups, nsamples):
    """-> (left, right) SPU block streams of ceil(nsamples / 28) blocks; last block flags 1 (end, mute)."""
    nb = (nsamples + 27) // 28
    units = [[], []]
    for g in groups:
        for u in range(8):
            units[u & 1].append(_unit_block(g, u))
    assert len(units[0]) >= nb, "xa2spu: stream has %d blocks, %d wanted" % (len(units[0]), nb)
    out = []
    for ch in (0, 1):
        bl = [bytearray(x) for x in units[ch][:nb]]
        bl[-1][1] = 1
        out.append(b"".join(bl))
    return out[0], out[1]


def interleave(left, right):
    """-> (disc bytes, stride): the channels in 2048-byte pieces, left / right alternating (piece k of a channel goes to
    SPU base + channel * stride + k * 2048; stride = a channel's length rounded up to whole sectors)"""
    assert len(left) == len(right)
    stride = (len(left) + 2047) // 2048 * 2048
    l, r = left + bytes(stride - len(left)), right + bytes(stride - len(right))
    return b"".join(l[k:k + 2048] + r[k:k + 2048] for k in range(0, stride, 2048)), stride


def decode_xa(groups):
    """(left, right) sample lists, the CD-ROM decoder's output before resampling."""
    out, st = [[], []], [[0, 0], [0, 0]]
    for g in groups:
        for u in range(8):
            p = g[4 + u]; sh = p & 15; sh = 9 if sh > 12 else sh; fl = (p >> 4) & 3
            ch = u & 1; s1, s2 = st[ch]
            for i in range(28):
                n = (g[16 + i * 4 + (u >> 1)] >> (4 * (u & 1))) & 15
                n = n - 16 if n >= 8 else n
                v = ((n << 12) >> sh) + ((s1 * F0[fl] + s2 * F1[fl] + 32) >> 6)
                v = max(-32768, min(32767, v)); s2, s1 = s1, v; out[ch].append(v)
            st[ch] = [s1, s2]
    return out


def decode_spu(blocks):
    """sample list of an SPU block stream (flags ignored)."""
    out, s1, s2 = [], 0, 0
    for o in range(0, len(blocks) - 15, 16):
        sh = blocks[o] & 15; sh = 9 if sh > 12 else sh; fl = min(blocks[o] >> 4 & 7, 4)
        for i in range(28):
            n = (blocks[o + 2 + (i >> 1)] >> (4 * (i & 1))) & 15
            n = n - 16 if n >= 8 else n
            v = ((n << 12) >> sh) + ((s1 * F0[fl] + s2 * F1[fl] + 32) >> 6)
            v = max(-32768, min(32767, v)); s2, s1 = s1, v; out.append(v)
    return out


def main(argv):
    image, lba0, lba1, file, chan, n, out = argv[0], int(argv[1]), int(argv[2]), int(argv[3]), int(argv[4]), int(argv[5]), argv[6]
    rate, g = extract(image, lba0, lba1, file, chan)
    l, r = repack(g, n)
    open(out, "wb").write(l + r)
    print("%s: %d Hz, %d groups, %d blocks per channel, %d bytes" % (out, rate, len(g), len(l) // 16, len(l) + len(r)))


if __name__ == "__main__":
    main(sys.argv[1:])
