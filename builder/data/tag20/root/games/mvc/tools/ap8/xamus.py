"""MvC 8 MB: the select-screen BGM (CD-XA) as an SPU-ADPCM stream file, built from the user's disc (docs/LOADTIME.md 14).

    python games/mvc/tools/ap8/xamus.py [DISC.bin] [OUT.bin] [--wav OUT.wav]

The select music is BGM.XA track 2 (XA player 0x80087608(1, 2)): file 1, channel 4, 37.8 kHz stereo 4-bit, LBA
112032..129936 of the stock disc (the XA player's track table: start / end sector, channel), 119.4 s, looped by the
player at its end.  The 8 MB build plays it from the SPU instead (ap8/sel8.c), so the drive is free during the select:

  * decoded exactly (pepa.systems.ps1.xa, the psx-spx XA ADPCM decoder);
  * pre-equalised (EQ_DB, see below; XAMUS_EQ=0: not, and then the encoding is bit-exact);
  * left and right encoded as two continuous SPU-ADPCM streams (pepa.systems.ps1.spuadpcm.encode, the search
    encoder; one stream per channel so the decoder history runs on across the whole track, as the voice plays it);
  * stored per 2048-byte sector as [64 left blocks][64 right blocks] = 1792 samples per channel (47.4 ms at 37.8 kHz),
    flags byte 0 (sel8.c sets the loop flags of its SPU ring).
  -> OUT.bin (whole sectors), header-free; sel8 gets its size / sectors from the module directory (mkap8.py).

Cached in games/mvc/work/ap8mus/ by the disc's size / time and this file's hash (the encode takes a while)."""
import hashlib
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))

TRACK = dict(file=1, chan=4, lba0=112032, lba1=129936)     # BGM.XA track 2 (stock disc LBAs, checked against the file)
BGM_LBA, BGM_SECT = 2380, 127720                          # XA/BGM.XA on the stock disc
RATE = 37800
SPS = 1792                                                # samples per channel per stream sector (64 blocks x 28)


def decode(disc):
    """-> (left, right) int16 arrays of the track, as the XA decoder outputs it"""
    from pepa.systems.ps1 import xa
    from pepa.disc.iso9660 import IsoImage
    im = IsoImage(disc)
    lba, size = im.files()["XA/BGM.XA"]
    assert (lba, (size + 2047) // 2048) == (BGM_LBA, BGM_SECT), "BGM.XA not where the stock disc has it: %r" % ((lba, size),)
    rate, ch, s = xa.decode(disc, TRACK["lba0"], TRACK["lba1"], TRACK["file"], TRACK["chan"])
    assert (rate, ch) == (RATE, 2), (rate, ch)
    s = np.asarray(s, dtype=np.int32).reshape(-1, 2)
    return s[:, 0].astype(np.int16), s[:, 1].astype(np.int16)


# SPU playback vs the XA path, measured (tools/loadtime/ltaudio.py, SwanStation): the voices' Gaussian interpolation at
# pitch 0xdb7 rolls the highs off against the CD-XA resampler: -0.6 dB at 6.4 kHz, -1.5 at 8.1, -2.7 at 10.2, -5.1 at
# 12.9, -8.3 at 16.3 kHz.  The stream is pre-equalised by the inverse (a 63-tap linear-phase FIR at 37.8 kHz).
EQ_DB = ((0, 0.0), (5000, 0.0), (6450, 0.6), (8130, 1.5), (10240, 2.7), (12900, 5.1), (16250, 8.3), (18900, 10.0))
EQ_TAPS = 63


def eq_fir():
    n = 2048
    f = np.arange(n // 2 + 1) * RATE / n
    db = np.interp(f, [p[0] for p in EQ_DB], [p[1] for p in EQ_DB])
    h = np.fft.irfft(10 ** (db / 20.0), n)
    h = np.roll(h, EQ_TAPS // 2)[:EQ_TAPS] * np.hanning(EQ_TAPS + 2)[1:-1]
    return h / h[EQ_TAPS // 2] * (10 ** (db[0] / 20.0)) if False else h


def equalise(x):
    """x (int16) through the EQ FIR, delay compensated, clipped"""
    y = np.convolve(x.astype(np.float64), eq_fir())[EQ_TAPS // 2:EQ_TAPS // 2 + len(x)]
    return np.clip(np.round(y), -32768, 32767).astype(np.int16)


def channel(x):
    """one channel in SPU-ADPCM, padded to whole stream sectors; kept under the hash of its samples (tools/sets20.py makes
    both ahead, in two processes)"""
    from pepa.systems.ps1 import spuadpcm
    x = np.concatenate([x, np.zeros(-len(x) % SPS, np.int16)])
    d = os.path.join(GAME, "work", "ap8mus"); p = os.path.join(d, "ch_%s.bin" % hashlib.sha1(x.tobytes()).hexdigest())
    if not os.path.exists(p):
        os.makedirs(d, exist_ok=True); b = spuadpcm.encode(x)
        with open(p + ".tmp%d" % os.getpid(), "wb") as f: f.write(b)
        os.replace(p + ".tmp%d" % os.getpid(), p)
    with open(p, "rb") as f: return f.read()


def encode(left, right):
    n = (len(left) + SPS - 1) // SPS * SPS
    bl, br = channel(left), channel(right)
    out = bytearray()
    for k in range(n // SPS):
        out += bl[k * 1024:(k + 1) * 1024] + br[k * 1024:(k + 1) * 1024]
    for i in range(1, len(out), 16):
        out[i] = 0
    return bytes(out), len(left)


def build(disc=None):
    """-> (stream bytes, samples per channel); cached"""
    disc = disc or os.path.join(GAME, "disc", "mvc.bin")
    st = os.stat(disc)
    eq = os.environ.get("XAMUS_EQ", "1") != "0"           # XAMUS_EQ=0: the XA samples as they are (bit-exact, duller)
    h = hashlib.sha1(open(__file__, "rb").read())
    h.update(("%d %d %d" % (st.st_size, int(st.st_mtime), eq)).encode())
    d = os.path.join(GAME, "work", "ap8mus")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "selbgm_%s.bin" % h.hexdigest()[:16])
    if os.path.exists(p):
        b = open(p, "rb").read()
        return b[8:], struct.unpack_from("<I", b, 0)[0]
    left, right = decode(disc)
    data, n = encode(equalise(left), equalise(right)) if eq else encode(left, right)
    open(p, "wb").write(struct.pack("<2I", n, len(data)) + data)
    return data, n


def to_pcm(data, n):
    """decode the stream file back (both channels, int16) - checks / the test's reference"""
    from pepa.systems.ps1 import spuadpcm
    L, R = bytearray(), bytearray()
    for k in range(0, len(data), 2048):
        L += data[k:k + 1024]; R += data[k + 1024:k + 2048]
    return np.asarray(spuadpcm.decode(bytes(L)), np.int16)[:n], np.asarray(spuadpcm.decode(bytes(R)), np.int16)[:n]


def main(argv):
    a = [x for x in argv if not x.startswith("--")]
    disc = a[0] if a else None
    data, n = build(disc)
    print("select BGM: %d samples (%.2f s), %d B = %d sectors" % (n, n / RATE, len(data), len(data) // 2048))
    if len(a) > 1: open(a[1], "wb").write(data)
    if "--wav" in argv:
        import wave
        l, r = to_pcm(data, n)
        w = wave.open(argv[argv.index("--wav") + 1], "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(np.stack([l, r], 1).astype("<i2").tobytes()); w.close()


if __name__ == "__main__":
    main(sys.argv[1:])
