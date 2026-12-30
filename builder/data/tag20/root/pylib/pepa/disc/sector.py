"""Raw CD-ROM sectors (2352 bytes): sync, BCD MSF header, mode 2 subheader,
EDC and ECC P/Q for Mode 1, Mode 2 Form 1 and Mode 2 Form 2 (ECMA-130,
Neill Corlett's ECM tables).

    python -m pepa.disc.sector verify IMAGE.bin [FIRST [COUNT]]
    python -m pepa.disc.sector fix    IMAGE.bin [FIRST [COUNT]] [--restamp]

`verify` counts sectors with a bad sync / header MSF / EDC / ECC (per mode);
`fix` recomputes EDC/ECC of every sector in place (and with --restamp the
header MSF from the sector's position). Both are vectorised (numpy).

Layouts (offsets in the 2352-byte sector):
  0..11   sync 00 FF*10 00      12..14 MSF of LBA+150 in BCD      15 mode
  Mode 1:        16..2063 data, 2064 EDC over 0..2063, 2068..2075 zero,
                 2076 ECC P / 2248 ECC Q over 12..2075 WITH the header
  Mode 2 Form 1: 16..23 subheader (twice), 24..2071 data, 2072 EDC over
                 16..2071, 2076 P / 2248 Q computed with the header ZEROED
  Mode 2 Form 2: 24..2347 data (2324 bytes), 2348 EDC over 16..2347
                 (0 = no EDC, allowed); subheader submode bit 0x20 set

Python API (all `fix_*` work in place on a bytearray and also return it):
  edc_compute(data)  ecc_block(...)  fix_mode1  fix_form1  fix_form2  fix_sector
  build_mode1(lba, data)  build_form1(lba, data, submode|eof=)  build_form2
  new_sector(lba)  pad_sector(lba)  msf(lba)  msf_to_lba  verify_sector(sec)
numpy (n, 2352) uint8 arrays: fix_sectors(secs)  headers(lbas)  make_sectors(lbas, data)
"""
from __future__ import annotations

import struct
import sys

SECTOR = 2352
USER = 2048
FORM2_USER = 2324
SYNC = bytes([0] + [0xFF] * 10 + [0])

# subheader submode bits
SUB_EOR = 0x01
SUB_VIDEO = 0x02
SUB_AUDIO = 0x04
SUB_DATA = 0x08
SUB_TRIGGER = 0x10
SUB_FORM2 = 0x20
SUB_RT = 0x40
SUB_EOF = 0x80

# --- EDC/ECC tables (Neill Corlett's ECM) -----------------------------------
EDC_LUT = []
for _i in range(256):
    _e = _i
    for _ in range(8):
        _e = (_e >> 1) ^ (0xD8018001 if _e & 1 else 0)
    EDC_LUT.append(_e)

ECC_F_LUT = [0] * 256
ECC_B_LUT = [0] * 256
for _i in range(256):
    _j = ((_i << 1) ^ (0x11D if _i & 0x80 else 0)) & 0xFF
    ECC_F_LUT[_i] = _j
    ECC_B_LUT[_i ^ _j] = _i


from pepa.core import ckernels  # noqa: E402

_CK = ckernels.lib("sector")                 # pepa/ck/sector.c: sec_edc, sec_ecc (PEPA_CK=0: the Python code)


def edc_compute(data, edc: int = 0) -> int:
    """CRC-32 (poly 0xD8018001 reflected), init 0, of `data`.  C kernel when available (edc_compute_py)."""
    k = _CK.raw()
    if k is not None and 64 <= len(data) < 1 << 28 and 0 <= edc <= 0xFFFFFFFF:
        import numpy as np
        a = np.frombuffer(bytes(data), np.uint8)
        return k("sec_edc", [], a, len(a), edc) & 0xFFFFFFFF
    return edc_compute_py(data, edc)


def edc_compute_py(data, edc: int = 0) -> int:
    lut = EDC_LUT
    for b in data:
        edc = (edc >> 8) ^ lut[(edc ^ b) & 0xFF]
    return edc


def ecc_block(src, major_count: int, minor_count: int, major_mult: int, minor_inc: int) -> bytes:
    """One ECC parity block (P: 86, 24, 2, 86; Q: 52, 43, 86, 88) of `src`
    (the 2064 bytes from sector offset 12 for P; those plus P for Q).  C kernel when available (ecc_block_py)."""
    k = _CK.raw()
    if k is not None and 0 < major_count < 1 << 16 and 0 < minor_count < 1 << 16 and 0 <= major_mult < 1 << 16 \
            and 0 <= minor_inc < 1 << 16 and len(src) < 1 << 28:
        import numpy as np
        a = np.frombuffer(bytes(src), np.uint8)
        dest = np.zeros(2 * major_count, np.uint8)
        if k("sec_ecc", [6], a, len(a), major_count, minor_count, major_mult, minor_inc, dest) == 0:
            return dest.tobytes()
    return ecc_block_py(src, major_count, minor_count, major_mult, minor_inc)


def ecc_block_py(src, major_count: int, minor_count: int, major_mult: int, minor_inc: int) -> bytes:
    size = major_count * minor_count
    dest = bytearray(major_count * 2)
    f, bl = ECC_F_LUT, ECC_B_LUT
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        ecc_a = 0
        ecc_b = 0
        for _ in range(minor_count):
            temp = src[index]
            index += minor_inc
            if index >= size:
                index -= size
            ecc_a ^= temp
            ecc_b ^= temp
            ecc_a = f[ecc_a]
        ecc_a = bl[f[ecc_a] ^ ecc_b]
        dest[major] = ecc_a
        dest[major + major_count] = ecc_a ^ ecc_b
    return bytes(dest)


def _ecc_pq(body: bytes) -> tuple[bytes, bytes]:
    p = ecc_block(body, 86, 24, 2, 86)
    q = ecc_block(body + p, 52, 43, 86, 88)
    return p, q


def fix_form1(sec: bytearray) -> bytearray:
    """Recompute EDC + ECC of a Mode 2 Form 1 sector (in place; returns it)."""
    sec[2072:2076] = struct.pack("<I", edc_compute(sec[16:2072]))
    p, q = _ecc_pq(bytes(4) + bytes(sec[16:2076]))          # header zeroed for mode 2
    sec[2076:2248] = p
    sec[2248:2352] = q
    return sec


def fix_form2(sec: bytearray) -> bytearray:
    """Recompute the EDC of a Mode 2 Form 2 sector (in place; returns it)."""
    sec[2348:2352] = struct.pack("<I", edc_compute(sec[16:2348]))
    return sec


def fix_mode1(sec: bytearray) -> bytearray:
    """Recompute EDC + zero + ECC of a Mode 1 sector (in place; returns it)."""
    sec[2064:2068] = struct.pack("<I", edc_compute(sec[0:2064]))
    sec[2068:2076] = bytes(8)
    p, q = _ecc_pq(bytes(sec[12:2076]))                     # header included for mode 1
    sec[2076:2248] = p
    sec[2248:2352] = q
    return sec


def is_form2(sec) -> bool:
    return sec[15] == 2 and bool(sec[18] & SUB_FORM2)


def fix_sector(sec: bytearray) -> bytearray:
    """EDC/ECC by the sector's own mode byte (and form bit of the subheader)."""
    if sec[15] == 1:
        return fix_mode1(sec)
    if sec[15] == 2:
        return fix_form2(sec) if sec[18] & SUB_FORM2 else fix_form1(sec)
    return sec


def data_offset(mode: int) -> int:
    """Offset of the user data in a raw sector: 16 for Mode 1, 24 for Mode 2."""
    return 16 if mode == 1 else 24


# --- headers ---------------------------------------------------------------
def bcd(v: int) -> int:
    return ((v // 10) << 4) | (v % 10)


def unbcd(b: int) -> int:
    return (b >> 4) * 10 + (b & 15)


def msf(lba: int, offset: int = 150) -> bytes:
    """BCD minute/second/frame of a sector (the header MSF is LBA + 150)."""
    a = lba + offset
    m, rem = divmod(a, 75 * 60)
    s, f = divmod(rem, 75)
    return bytes([bcd(m), bcd(s), bcd(f)])


def msf_to_lba(m: int, s: int, f: int, bcd_coded: bool = True, offset: int = 150) -> int:
    if bcd_coded:
        m, s, f = unbcd(m), unbcd(s), unbcd(f)
    return (m * 60 + s) * 75 + f - offset


def header_lba(sec) -> int:
    """LBA from a raw sector's header MSF."""
    return msf_to_lba(sec[12], sec[13], sec[14])


def subheader(submode: int = SUB_DATA, file: int = 0, channel: int = 0, coding: int = 0) -> bytes:
    """The 8-byte mode 2 subheader (4 bytes, repeated)."""
    return bytes((file, channel, submode, coding)) * 2


def new_sector(lba: int) -> bytearray:
    """Empty Mode 2 Form 1 sector with sync, BCD MSF header and data subheader
    (0x08), no EDC/ECC yet - for sectors appended past the end of an image."""
    sec = bytearray(SECTOR)
    sec[0] = 0
    sec[1:11] = bytes([0xFF] * 10)
    sec[11] = 0
    sec[12:15] = msf(lba)
    sec[15] = 0x02
    sec[16:20] = bytes([0, 0, 0x08, 0])
    sec[20:24] = bytes([0, 0, 0x08, 0])
    return sec


def pad_sector(lba: int) -> bytearray:
    """A post-gap pad sector as pressed PS1 discs carry: sync, header, zero
    subheader and body, no EDC/ECC."""
    sec = new_sector(lba)
    sec[16:24] = bytes(8)
    return sec


def build_mode1(lba: int, data: bytes = b"") -> bytearray:
    """Complete Mode 1 sector holding `data` (<= 2048 bytes, zero padded)."""
    sec = bytearray(SECTOR)
    sec[0:12] = SYNC
    sec[12:15] = msf(lba)
    sec[15] = 1
    sec[16:16 + len(data)] = data
    return fix_mode1(sec)


def build_form1(lba: int, data: bytes = b"", submode: int | None = None, eof: bool = False,
                file: int = 0, channel: int = 0) -> bytearray:
    """Complete Mode 2 Form 1 sector. submode defaults to 0x08 (data), 0x89 with eof
    (data + end of record + end of file, the last sector of a file)."""
    if submode is None:
        submode = 0x89 if eof else 0x08
    sec = bytearray(SECTOR)
    sec[0:12] = SYNC
    sec[12:15] = msf(lba)
    sec[15] = 2
    sec[16:24] = subheader(submode, file, channel)
    sec[24:24 + len(data)] = data
    return fix_form1(sec)


def build_form1_many(lba: int, data: bytes, subheaders=None) -> bytes:
    """Complete Mode 2 Form 1 sectors from `lba` on for all of `data` (zero padded to whole sectors); subheaders: 8
    bytes a sector, default data sectors, as packed bytes, a sequence of subheader() values or an (n, 8) array.
    C kernel when available."""
    import numpy as np
    n = -(-len(data) // 2048)
    if subheaders is None:
        subheaders = np.tile(np.frombuffer(subheader(), np.uint8), (n, 1))
    if not isinstance(subheaders, (bytes, bytearray, memoryview, np.ndarray)):
        subheaders = b"".join(bytes(s) for s in subheaders)
    if not isinstance(subheaders, np.ndarray):
        subheaders = np.frombuffer(subheaders, np.uint8)
    sub = np.ascontiguousarray(subheaders, np.uint8).reshape(-1, 8)
    if len(sub) != n:
        raise ValueError(f"{len(sub)} subheaders for {n} sectors")
    k = _CK.raw()
    if k is None:
        out = []
        for i in range(n):
            s = build_form1(lba + i, data[i * 2048:(i + 1) * 2048])
            s[16:24] = sub[i].tobytes()
            out.append(bytes(fix_form1(s)))
        return b"".join(out)
    out = np.zeros(n * SECTOR, np.uint8)
    for i in range(0, n, 4096):
        d = np.frombuffer(bytes(data[i * 2048:(i + 4096) * 2048]), np.uint8)
        m = -(-len(d) // 2048)
        if len(d) < m * 2048:
            d = np.concatenate([d, np.zeros(m * 2048 - len(d), np.uint8)])
        o = np.zeros(m * SECTOR, np.uint8)
        k("sec_form1", [4], d, sub[i:i + m].copy(), m, lba + i, o)
        out[i * SECTOR:(i + m) * SECTOR] = o
    return out.tobytes()


def build_form2(lba: int, data: bytes = b"", submode: int = SUB_FORM2, edc: bool = True,
                file: int = 0, channel: int = 0, coding: int = 0) -> bytearray:
    """Complete Mode 2 Form 2 sector (2324 data bytes); edc=False leaves EDC 0."""
    sec = bytearray(SECTOR)
    sec[0:12] = SYNC
    sec[12:15] = msf(lba)
    sec[15] = 2
    sec[16:24] = subheader(submode | SUB_FORM2, file, channel, coding)
    sec[24:24 + len(data)] = data
    return fix_form2(sec) if edc else sec


def build_sector(lba: int, data: bytes, mode: int, **kw) -> bytearray:
    return build_mode1(lba, data) if mode == 1 else build_form1(lba, data, **kw)


def relocate(sec, lba: int) -> bytes:
    """A copy of a raw sector moved to `lba`: new MSF; Mode 1 sectors also get
    new EDC/ECC (their ECC covers the header, Mode 2's does not)."""
    s = bytearray(sec)
    s[12:15] = msf(lba)
    if s[15] == 1:
        fix_mode1(s)
    return bytes(s)


def verify_sector(sec, lba: int | None = None) -> list[str]:
    """Problems of one raw sector: 'sync', 'header' (MSF != lba, when given),
    'mode', 'subheader' (mode 2 copies differ), 'edc', 'ecc'. [] = good."""
    bad = []
    if bytes(sec[:12]) != SYNC:
        bad.append("sync")
    if lba is not None and bytes(sec[12:15]) != msf(lba):
        bad.append("header")
    mode = sec[15]
    if mode not in (0, 1, 2):
        bad.append("mode")
        return bad
    if mode == 0:
        return bad
    ref = bytearray(sec)
    if mode == 2 and sec[16:20] != sec[20:24]:
        bad.append("subheader")
    if mode == 2 and sec[18] & SUB_FORM2:
        stored = struct.unpack_from("<I", sec, 2348)[0]
        if stored and stored != edc_compute(sec[16:2348]):
            bad.append("edc")
        return bad
    fix_sector(ref)
    e = 2064 if mode == 1 else 2072
    if sec[e:e + 4] != ref[e:e + 4]:
        bad.append("edc")
    if sec[2076:2352] != ref[2076:2352]:
        bad.append("ecc")
    return bad


# --- numpy, vectorised over sectors -------------------------------------------
def _np():
    import numpy as np
    return np


_NP = {}


def _tables():
    if not _NP:
        np = _np()
        _NP["edc"] = np.array(EDC_LUT, dtype=np.uint32)
        _NP["f"] = np.array(ECC_F_LUT, dtype=np.uint8)
        _NP["b"] = np.array(ECC_B_LUT, dtype=np.uint8)

        def idx(major_count, minor_count, major_mult, minor_inc):
            size = major_count * minor_count
            a = np.zeros((major_count, minor_count), dtype=np.int64)
            for major in range(major_count):
                index = (major >> 1) * major_mult + (major & 1)
                for minor in range(minor_count):
                    a[major, minor] = index
                    index += minor_inc
                    if index >= size:
                        index -= size
            return a
        _NP["p"] = idx(86, 24, 2, 86)
        _NP["q"] = idx(52, 43, 86, 88)
    return _NP


def edc_np(block):
    """block (n, L) uint8 -> (n,) uint32 EDC of each row."""
    np = _np()
    t = _tables()["edc"]
    e = np.zeros(block.shape[0], dtype=np.uint32)
    for i in range(block.shape[1]):
        e = (e >> 8) ^ t[(e ^ block[:, i]) & 0xFF]
    return e


def _ecc_np(src, idx, major_count):
    np = _np()
    T = _tables()
    n = src.shape[0]
    a = np.zeros((n, major_count), dtype=np.uint8)
    b = np.zeros((n, major_count), dtype=np.uint8)
    for minor in range(idx.shape[1]):
        t = src[:, idx[:, minor]]
        a ^= t
        b ^= t
        a = T["f"][a]
    a = T["b"][T["f"][a] ^ b]
    return np.concatenate([a, a ^ b], axis=1)


def ecc_pq_np(body):
    """body (n, 2064): sector bytes 12..2075 (header zeroed for mode 2) -> (P, Q)."""
    np = _np()
    T = _tables()
    p = _ecc_np(body, T["p"], 86)
    q = _ecc_np(np.concatenate([body, p], axis=1), T["q"], 52)
    return p, q


def fix_sectors(secs, mode: int | None = None):
    """EDC/ECC of every row of secs (n, 2352) uint8, in place; returns secs.
    mode None = by each sector's mode byte / form bit; 1 or 2 forces Mode 1 or
    Mode 2 Form 1 for all."""
    np = _np()
    n = secs.shape[0]
    if not n:
        return secs
    if mode == 1:
        m1 = np.ones(n, bool); f1 = f2 = np.zeros(n, bool)
    elif mode == 2:
        f1 = np.ones(n, bool); m1 = f2 = np.zeros(n, bool)
    else:
        m1 = secs[:, 15] == 1
        f2 = (secs[:, 15] == 2) & ((secs[:, 18] & SUB_FORM2) != 0)
        f1 = (secs[:, 15] == 2) & ~f2
    if m1.any():
        s = secs[m1]
        s[:, 2064:2068] = edc_np(s[:, :2064]).astype("<u4").view(np.uint8).reshape(-1, 4)
        s[:, 2068:2076] = 0
        p, q = ecc_pq_np(s[:, 12:2076])
        s[:, 2076:2248] = p
        s[:, 2248:2352] = q
        secs[m1] = s
    if f1.any():
        s = secs[f1]
        s[:, 2072:2076] = edc_np(s[:, 16:2072]).astype("<u4").view(np.uint8).reshape(-1, 4)
        body = np.concatenate([np.zeros((len(s), 4), np.uint8), s[:, 16:2076]], axis=1)
        p, q = ecc_pq_np(body)
        s[:, 2076:2248] = p
        s[:, 2248:2352] = q
        secs[f1] = s
    if f2.any():
        s = secs[f2]
        s[:, 2348:2352] = edc_np(s[:, 16:2348]).astype("<u4").view(np.uint8).reshape(-1, 4)
        secs[f2] = s
    return secs


def headers(lbas, mode: int = 1):
    """(n, 16) uint8: sync + BCD MSF header + mode byte for an array of LBAs."""
    np = _np()
    lbas = np.asarray(lbas)
    h = np.zeros((len(lbas), 16), dtype=np.uint8)
    h[:, 1:11] = 0xFF
    a = lbas + 150
    m, rem = a // (75 * 60), a % (75 * 60)
    s, f = rem // 75, rem % 75
    b = lambda v: ((v // 10) << 4) | (v % 10)
    h[:, 12], h[:, 13], h[:, 14], h[:, 15] = b(m), b(s), b(f), mode
    return h


def make_sectors(lbas, data: bytes, mode: int = 1, submode: int = 0x08):
    """Raw sectors (n, 2352) for `data` (n * 2048 bytes) at `lbas`: Mode 1, or
    Mode 2 Form 1 with `submode` in every subheader."""
    np = _np()
    n = len(lbas)
    secs = np.zeros((n, SECTOR), dtype=np.uint8)
    secs[:, :16] = headers(lbas, mode)
    off = data_offset(mode)
    if mode == 2:
        secs[:, 16:24] = np.frombuffer(subheader(submode), np.uint8)
    secs[:, off:off + USER] = np.frombuffer(data, dtype=np.uint8).reshape(n, USER)
    return fix_sectors(secs, mode)


def check_image(path: str, first: int = 0, count: int | None = None, fix: bool = False,
                restamp: bool = False, chunk: int = 8192, lba0: int = 0) -> dict:
    """Verify (or with fix=True rewrite) EDC/ECC of sectors first..first+count of a
    raw image (lba0 = disc LBA of the file's first sector, for a later track's file). Returns {'sectors', 'bad': {sync, header, edc, ecc}, 'first_bad': {...},
    'modes': {mode1, form1, form2, other}}. Form 2 sectors with EDC 0 count as good."""
    import os
    np = _np()
    total = os.path.getsize(path) // SECTOR
    n = total - first if count is None else min(count, total - first)
    bad = dict(sync=0, header=0, edc=0, ecc=0)
    first_bad: dict = {}
    modes = dict(mode1=0, form1=0, form2=0, other=0)
    sync = np.frombuffer(SYNC, np.uint8)
    with open(path, "r+b" if fix else "rb") as f:
        for s0 in range(first, first + n, chunk):
            k = min(chunk, first + n - s0)
            f.seek(s0 * SECTOR)
            sec = np.frombuffer(f.read(k * SECTOR), np.uint8).reshape(k, SECTOR).copy()
            lb = np.arange(s0, s0 + k)
            exp = headers(lb + lba0)[:, 12:15]
            m_sync = ~np.all(sec[:, :12] == sync, 1)
            m_hdr = ~np.all(sec[:, 12:15] == exp, 1)
            if restamp:
                sec[:, 12:15] = exp
            m1 = sec[:, 15] == 1
            f2 = (sec[:, 15] == 2) & ((sec[:, 18] & SUB_FORM2) != 0)
            f1 = (sec[:, 15] == 2) & ~f2
            modes["mode1"] += int(m1.sum()); modes["form1"] += int(f1.sum())
            modes["form2"] += int(f2.sum()); modes["other"] += int((~(m1 | f1 | f2)).sum())
            ref = fix_sectors(sec.copy())
            m_edc = np.zeros(k, bool)
            m_ecc = np.zeros(k, bool)
            m_edc[m1] = ~np.all(sec[m1][:, 2064:2068] == ref[m1][:, 2064:2068], 1)
            m_edc[f1] = ~np.all(sec[f1][:, 2072:2076] == ref[f1][:, 2072:2076], 1)
            stored2 = sec[f2][:, 2348:2352]
            m_edc[f2] = ~np.all(stored2 == ref[f2][:, 2348:2352], 1) & np.any(stored2 != 0, 1)
            mf = m1 | f1
            m_ecc[mf] = ~np.all(sec[mf][:, 2076:2352] == ref[mf][:, 2076:2352], 1)
            for key, m in (("sync", m_sync), ("header", m_hdr), ("edc", m_edc), ("ecc", m_ecc)):
                c = int(m.sum())
                bad[key] += c
                if c and key not in first_bad:
                    first_bad[key] = int(lb[m][0])
            if fix:
                f.seek(s0 * SECTOR)
                f.write(ref.tobytes())
    return dict(sectors=n, bad=bad, first_bad=first_bad, modes=modes)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    restamp = "--restamp" in argv
    argv = [a for a in argv if a != "--restamp"]
    if len(argv) < 2 or argv[0] not in ("verify", "fix"):
        print(__doc__)
        return 2
    op, img = argv[0], argv[1]
    first = int(argv[2]) if len(argv) > 2 else 0
    count = int(argv[3]) if len(argv) > 3 else None
    r = check_image(img, first, count, fix=(op == "fix"), restamp=restamp)
    print(f"{img}: {r['sectors']} sectors {r['modes']}; {'before fix: ' if op == 'fix' else ''}"
          f"bad {r['bad']}, first bad LBA {r['first_bad']}")
    return 0 if op == "fix" or not any(r["bad"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
