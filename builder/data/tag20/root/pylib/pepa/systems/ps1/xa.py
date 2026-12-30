"""CD-XA ADPCM audio: decode XA sectors from a disc image, encode 37.8 kHz stereo 4-bit payloads.

    python -m pepa.systems.ps1.xa decode IMAGE.bin FILE CHAN LBA0 LBA1 OUT.wav

decode(image, lba0, lba1, file, chan) -> (rate, channels, samples)
    Reads raw 2352-byte Mode 2 Form 2 sectors lba0..lba1 (inclusive) of the image, keeps the ones whose
    subheader names `file`/`chan` and carries audio (submode bit 2), and decodes them (psx-spx "CDROM XA
    Audio ADPCM Compression"): 18 sound groups of 128 bytes per sector, 16 bytes of sound parameters
    (bytes 4..11 = one per unit) then 112 bytes of samples; 4-bit units of 28 samples, shift in the low
    nibble (>12 treated as 9), filter in the high.  Stereo puts the left channel in the even units.
    Coding info: bit0 stereo, bit2 18.9 kHz, bit4 8-bit.
decode_sectors(data, file, chan)   same on bytes (consecutive raw sectors); file/chan None = any
wav(...) / wav_bytes(rate, channels, samples)
encode(left, right) -> [2324-byte Form 2 payloads]    (37.8 kHz stereo 4-bit,
    per unit tries every filter and the best shift)
decode_payloads(payloads) -> (L, R)                   the matching decoder on 2324-byte payloads
"""
import io
import struct
import sys
import wave

SECTOR = 2352
K0 = (0, 60, 115, 98)
K1 = (0, 0, -52, -55)
POS, NEG = K0, K1


def _units(block, is_8bit):
    """Yield (param, [28 raw sample values as signed 16-bit-shifted ints]) per unit."""
    if is_8bit:
        for u in range(4):
            p = block[4 + u]
            raw = [block[16 + i * 4 + u] for i in range(28)]
            yield p, [((b ^ 0x80) - 0x80) << 8 for b in raw]
    else:
        for u in range(8):
            p = block[4 + u]
            byte_off = 16 + (u >> 1)
            if u & 1:
                raw = [block[byte_off + i * 4] >> 4 for i in range(28)]
            else:
                raw = [block[byte_off + i * 4] & 0xF for i in range(28)]
            yield p, [((n ^ 8) - 8) << 12 for n in raw]


def decode_sectors(data, file=None, chan=None):
    """Decode consecutive raw 2352-byte sectors.  -> (sample_rate, channels, interleaved int list)"""
    rate, channels = 37800, 1
    out = [[], []]
    state = [[0, 0], [0, 0]]          # per channel: old, older
    for s in range(0, len(data) - SECTOR + 1, SECTOR):
        sub = data[s + 16:s + 24]
        if (file is not None and sub[0] != file) or (chan is not None and sub[1] != chan) or not (sub[2] & 0x04):
            continue
        ci = sub[3]
        channels = 2 if ci & 0x01 else 1
        rate = 18900 if ci & 0x04 else 37800
        is_8bit = bool(ci & 0x10)
        base = s + 24
        for b in range(18):
            block = data[base + b * 128: base + (b + 1) * 128]
            for u, (p, raw) in enumerate(_units(block, is_8bit)):
                ch = (u & 1) if channels == 2 else 0
                shift = p & 0x0F
                if shift > 12:
                    shift = 9
                flt = (p >> 4) & 0x03
                k0, k1 = K0[flt], K1[flt]
                old, older = state[ch]
                dst = out[ch]
                for v in raw:
                    smp = (v >> shift) + ((old * k0 + older * k1 + 32) >> 6)
                    if smp > 32767:
                        smp = 32767
                    elif smp < -32768:
                        smp = -32768
                    dst.append(smp)
                    older, old = old, smp
                state[ch] = [old, older]
    if channels == 2:
        n = min(len(out[0]), len(out[1]))
        samples = [0] * (2 * n)
        samples[0::2] = out[0][:n]
        samples[1::2] = out[1][:n]
    else:
        samples = out[0]
    return rate, channels, samples


def decode(image, lba0=0, lba1=0, file=0, chan=0):
    """Return (sample_rate, channels, list of int16) for sectors lba0..lba1 (inclusive) of a raw image."""
    with open(image, "rb") as f:
        f.seek(lba0 * SECTOR)
        data = f.read((lba1 - lba0 + 1) * SECTOR)
    return decode_sectors(data, file, chan)


def wav_bytes(rate, channels, samples):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack("<%dh" % len(samples), *samples))
    return buf.getvalue()


def wav(image, lba0=0, lba1=0, file=0, chan=0):
    return wav_bytes(*decode(image, lba0, lba1, file, chan))


# -- encoder ----------------------------------------------------------------------
def _unit(x, s1, s2):
    """28 samples -> (param byte, 28 nibbles, new state). Tries every filter, best shift."""
    best = None
    for f in range(4):
        # residual estimate with ideal reconstruction to choose the shift
        p1, p2 = s1, s2
        mx = 0
        for v in x:
            pred = (p1 * POS[f] + p2 * NEG[f] + 32) >> 6
            r = v - pred
            mx = max(mx, abs(r))
            p2, p1 = p1, v
        sh = 12
        while sh > 0 and (mx >> (12 - sh)) > 7:
            sh -= 1
        for shift in (sh, max(0, sh - 1)):
            p1, p2 = s1, s2
            err = 0
            nib = []
            for v in x:
                pred = (p1 * POS[f] + p2 * NEG[f] + 32) >> 6
                n = (v - pred) / (1 << (12 - shift))
                n = int(max(-8, min(7, round(n))))
                out = ((n << 12) >> shift) + pred
                out = max(-32768, min(32767, out))
                err += (out - v) ** 2
                nib.append(n & 15)
                p2, p1 = p1, out
            if best is None or err < best[0]:
                best = (err, (f << 4) | shift, nib, p1, p2)
    return best[1], best[2], best[3], best[4]


def encode(left, right):
    """int16 arrays (37.8 kHz) -> list of 2324-byte Form2 payloads (18 sound groups + zero pad)."""
    import numpy as np
    n = len(left)
    per = 18 * 4 * 28
    tot = -(-n // per) * per
    L = np.zeros(tot, int)
    R = np.zeros(tot, int)
    L[:n] = left
    R[:n] = right
    st = [[0, 0], [0, 0]]
    out = []
    pos = 0
    while pos < tot:
        sec = bytearray(2324)
        for g in range(18):
            grp = bytearray(128)
            params = []
            units = []
            for u in range(8):
                ch = u & 1
                src = L if ch == 0 else R
                x = [int(v) for v in src[pos + (u >> 1) * 28:pos + (u >> 1) * 28 + 28]]
                p, nib, a, b = _unit(x, st[ch][0], st[ch][1])
                st[ch] = [a, b]
                params.append(p)
                units.append(nib)
            grp[0:4] = bytes(params[0:4])
            grp[4:12] = bytes(params)
            grp[12:16] = bytes(params[4:8])
            for j in range(28):
                for u in range(0, 8, 2):
                    grp[16 + j * 4 + (u >> 1)] = units[u][j] | (units[u + 1][j] << 4)
            sec[g * 128:(g + 1) * 128] = grp
            pos += 4 * 28
        out.append(bytes(sec))
    return out


def decode_payloads(secs):
    """2324-byte stereo 4-bit payloads -> (L, R) numpy arrays."""
    import numpy as np
    st = [[0, 0], [0, 0]]
    L, R = [], []
    for sec in secs:
        for g in range(18):
            grp = sec[g * 128:(g + 1) * 128]
            for blk in range(4):
                for ch in range(2):
                    u = blk * 2 + ch
                    p = grp[4 + u]
                    f, sh = p >> 4, p & 15
                    s1, s2 = st[ch]
                    o = L if ch == 0 else R
                    for j in range(28):
                        b = grp[16 + j * 4 + blk]
                        n = (b >> 4) if ch else (b & 15)
                        if n >= 8:
                            n -= 16
                        v = ((n << 12) >> sh) + ((s1 * POS[f] + s2 * NEG[f] + 32) >> 6)
                        v = max(-32768, min(32767, v))
                        o.append(v)
                        s2, s1 = s1, v
                    st[ch] = [s1, s2]
    return np.array(L), np.array(R)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 7 or argv[0] != "decode":
        print(__doc__)
        return 1
    image = argv[1]
    file, chan, a, b = (int(x) for x in argv[2:6])
    rate, channels, samples = decode(image, a, b, file, chan)
    with open(argv[6], "wb") as fh:
        fh.write(wav_bytes(rate, channels, samples))
    print(f"{argv[6]}: {rate} Hz x{channels}, {len(samples) // channels} frames, "
          f"{len(samples) / channels / rate:.2f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
