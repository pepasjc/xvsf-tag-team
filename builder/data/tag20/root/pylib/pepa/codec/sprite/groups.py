"""pepa codec.sprite.groups {g3,g4} {pack,unpack} INPUT OUTPUT

G3PK uses literal escapes. G4PK uses ranges and tracks sequential tile IDs.

Five 64-entry tables follow the header. Their 16-bit entries hold a
12-bit value and a four-bit prefix length. Bit 15 selects a literal
after the prefix. The five fields are flags and modes, tile delta,
attribute, X delta and Y delta. Wide coordinates append the high byte.
Each group starts with the count and a header index (255 for raw).
"""
from collections import Counter
from dataclasses import dataclass
from collections.abc import Callable
import struct
from pathlib import Path

from pepa.codec.sprite.group_tables import literal_table, range_table


@dataclass(frozen=True)
class Format:
    magic: bytes
    table: Callable
    anchor_size: int
    header_stride: int

    @property
    def name(self):
        return self.magic[:2].decode("ascii").lower()

    def pack(self, section, starts=None):
        return _pack(self, section, starts)

    def unpack(self, data):
        return _unpack(self, data)


g3 = Format(b"G3PK", literal_table, anchor_size=4, header_stride=4)
g4 = Format(b"G4PK", range_table, anchor_size=6, header_stride=2)


class Bits:
    def __init__(self): self.v = 0; self.n = 0
    def put(self, val, nb):
        assert 0 <= val < 1 << nb, (val, nb); self.v |= val << self.n; self.n += nb
    def bytes(self): return self.v.to_bytes((self.n + 7) // 8, "little")


def fields(rec):
    """raw part record -> (flags, xm, ym, tile, b3, xraw, yraw)"""
    v = rec[1] | rec[2] << 8; xm = (v >> 12) & 3; ym = v >> 14
    r = rec[4:]
    if xm == 3: xr = r[0] | r[1] << 8; r = r[2:]
    else: xr = r[0]; r = r[1:]
    yr = (r[0] | r[1] << 8) if ym == 3 else r[0]
    return rec[0], xm, ym, v & 0xFFF, rec[3], xr, yr


def build_record(fl, xm, ym, tile, b3, xr, yr):
    v = tile | xm << 12 | ym << 14
    out = bytes([fl, v & 0xff, v >> 8, b3])
    out += struct.pack("<H", xr) if xm == 3 else bytes([xr])
    out += struct.pack("<H", yr) if ym == 3 else bytes([yr])
    return out


WIDTHS = (12, 12, 8, 8, 8)
HEADER = 16 + 5 * 128


def split(sec, starts=None):
    """Read frame groups. An explicit offset list preserves gaps in cut files."""
    groups = []
    pos = 0
    it = iter(starts) if starts is not None else None
    while True:
        if it is not None:
            off = next(it, None)
            if off is None:
                break
            if off < pos or (not groups and off) or off+6 > len(sec):
                raise ValueError("invalid group offset")
            pos = off
        elif pos+6 > len(sec):
            break
        off = pos
        n = struct.unpack_from("<H", sec, off)[0]
        if n > 255:
            raise ValueError("too many parts for the runtime cache")
        pos += 6
        parts = []
        for _ in range(n):
            if pos+6 > len(sec):
                raise ValueError("short part")
            mode = sec[pos+2] >> 4
            end = pos + 6 + ((mode & 3) == 3) + (mode >> 2 == 3)
            if end > len(sec):
                raise ValueError("short coordinate")
            parts.append((pos, bytes(sec[pos:end])))
            pos = end
        groups.append((off, n, bytes(sec[off+2:off+6]), parts))
    return groups, bytes(sec[pos:]) if it is None else b""


def _pack(fmt, sec, starts):
    if len(sec) > 65535:
        raise ValueError("group offsets must fit 16 bits")
    groups, tail = split(sec, starts)
    hist = [Counter() for _ in WIDTHS]
    records = []
    seeds = [0]
    for off, n, header, parts in groups:
        pt = px = py = 0
        seed = seeds[-1]
        row = []
        for _, rec in parts:
            fl, xm, ym, t, b, x, y = fields(rec)
            delta = (t-pt)&4095
            if fmt == g4 and t == seed:
                delta = 4096
                seed += 1
            vals = (fl | xm << 8 | ym << 10, delta, b, (x-px)&255, (y-py)&255)
            for h, v in zip(hist, vals):
                h[v] += 1
            row.append((vals, x, y))
            pt, px, py = t, x, y
        records.append(row)
        seeds.append(seed)
    tables = [fmt.table(tuple(h.items()), w) for h,w in zip(hist, WIDTHS)]
    common = [v for v,count in Counter(g[2] for g in groups).most_common(255) if count > 1]
    if fmt == g4:
        common = [h[:2] for h in common if h[2:] == bytes(2)][:254]
    codes = {v:i for i,v in enumerate(common)}
    tab = b''.join(a for a,b in tables) + b''.join(common)
    anchors, streams = bytearray(), bytearray()
    seen = {}
    size = lambda v: bytes([v]) if v < 255 else struct.pack("<BH",255,v)
    for i,(off,n,h,parts) in enumerate(groups):
        if len(streams) > 65535:
            raise ValueError("stream offsets exceed 16 bits")
        if not i % 16:
            anchors.extend(struct.pack("<HH",off,len(streams)))
            if fmt == g4:
                anchors.extend(struct.pack("<H", seeds[i]))
        bits = Bits()
        for vals, x, y in records[i]:
            for j,v in enumerate(vals):
                code = tables[j][1]
                if v in code:
                    bits.put(*code[v])
                else:
                    bits.put(*code[-1])
                    bits.put(v,WIDTHS[j])
                if j >= 3 and (vals[0] >> (2*j+2)) & 3 == 3:
                    bits.put((x if j == 3 else y) >> 8, 8)
        span = groups[i+1][0]-off-6 if i+1 < len(groups) else sum(len(r) for _,r in parts)
        if fmt == g4:
            key = codes.get(h[:2]) if h[2:] == bytes(2) else None
            body = (bytes([key]) if key is not None else b'\xff'+h) + bits.bytes()
            extra = span - 6*n
            fresh = seeds[i+1] - seeds[i]
            identity = (h, tuple(r for _, r in parts))
            if not fresh and identity in seen and len(body) > 5:
                body = struct.pack("<BHH", 254, *seen[identity])
            if n < 32 and fresh < 16 and len(body) < 127 and (not extra or (extra <= 8 and len(body) < 32)):
                shape = struct.pack("<H", (127 if extra else len(body)) | n << 7 | fresh << 12)
                if extra:
                    shape += bytes([len(body) | (extra-1) << 5])
            else:
                shape = struct.pack("<BHBBH", 0, len(body), n, fresh, span+6)
        else:
            body = (bytes([n]) if n < 127 else bytes([127,n])) + (bytes([codes[h]]) if h in codes else b'\xff'+h) + bits.bytes()
            shape = size(len(body)) + size(span + 6 if span >= 255 else span)
        if fmt == g4 and body[0] != 254:
            seen[identity] = (len(streams)+len(shape), seeds[i])
        streams += shape + body
    start = 16+len(tab)
    if start + len(anchors) > 65535 or len(streams) > 65535:
        raise ValueError("stream offsets exceed 16 bits")
    return struct.pack("<4s6H",fmt.magic,len(sec),len(groups),start,start+len(anchors),len(tail),0) + tab + anchors + streams + tail + bytes(4)


def _unpack(fmt, data):
    """Rebuild reachable group bytes. Padding between explicit starts becomes zero."""
    if len(data) < HEADER+4:
        raise ValueError("short group header")
    magic, size, count, anchors, pos, tail, _ = struct.unpack_from("<4s6H", data)
    limit = len(data)-4-tail
    stride = fmt.header_stride
    anchor_size = fmt.anchor_size
    seed = 0
    if (magic != fmt.magic or not HEADER <= anchors <= pos <= limit
            or anchors + anchor_size*((count+15)//16) != pos or (anchors-HEADER)%stride):
        raise ValueError("invalid group header")
    out = bytearray()
    base = pos
    bodies = {}
    for i in range(count):
        if i % 16 == 0:
            anchor = anchors+i//16*anchor_size
            if struct.unpack_from("<HH", data, anchor) != (len(out), pos-base):
                raise ValueError("invalid anchor")
            if fmt == g4 and struct.unpack_from("<H", data, anchor+4)[0] != seed:
                raise ValueError("invalid tile seed")
        def length(bias):
            nonlocal pos
            if pos >= limit:
                raise ValueError("short group")
            val = data[pos]
            pos += 1
            if val < 255:
                return val + bias
            if pos+2 > limit:
                raise ValueError("short length")
            pos += 2
            return struct.unpack_from("<H",data,pos-2)[0]
        if fmt == g4:
            if pos+2 > limit:
                raise ValueError("missing shape")
            shape = struct.unpack_from("<H", data, pos)[0]
            nbytes = shape & 127
            if not nbytes:
                if pos+7 > limit:
                    raise ValueError("short extended span")
                nbytes, n, fresh, span = struct.unpack_from("<HBBH", data, pos+1)
                pos += 7
            else:
                n, fresh = (shape >> 7) & 31, shape >> 12
                span = 6 + 6*n
                pos += 2
                if nbytes == 127:
                    if pos >= limit:
                        raise ValueError("missing span")
                    nbytes = data[pos] & 31
                    span += 1 + (data[pos] >> 5)
                    pos += 1
            next_seed = seed + fresh
            end = len(out) + span
        else:
            nbytes = length(0)
            end = len(out) + length(6)
        body = data[pos:pos+nbytes]
        pos += nbytes
        if pos > limit or end > size or len(body) < (1 if fmt == g4 else 2):
            raise ValueError("invalid group span")
        if fmt == g4:
            shared = body[0] == 254
            if shared:
                if nbytes != 5 or fresh:
                    raise ValueError("invalid shared group")
                offset, original_seed = struct.unpack_from("<HH", body, 1)
                if offset not in bodies:
                    raise ValueError("unknown shared group")
                body, original_count, source_seed = bodies[offset]
                if n != original_count or original_seed != source_seed:
                    raise ValueError("incorrect shared group")
                nbytes = len(body)
                seed = original_seed
            else:
                bodies[pos-nbytes-base] = body, n, seed
        j = 0 if fmt == g4 else (2 if body[0] == 127 else 1)
        if j >= len(body):
            raise ValueError("missing header index")
        if fmt == g3:
            n = body[j-1]
        key = body[j]
        j += 1
        if key == 255:
            header = body[j:j+4]
            j += 4
        else:
            at = HEADER+stride*key
            if at+stride > anchors:
                raise ValueError("invalid header index")
            header = data[at:at+stride] + bytes(4-stride)
        if len(header) != 4:
            raise ValueError("short header")
        out.extend(bytes((n,0))+header)
        bits = int.from_bytes(body[j:], "little")
        available = 8*(nbytes-j)
        prev = [0]*5
        for _ in range(n):
            vals = []
            for field, width in enumerate(WIDTHS):
                entry = struct.unpack_from("<H", data, 16+128*field+2*(bits & 63))[0]
                depth = (entry >> 12) & 7
                if depth > 6 or (fmt == g3 and not depth):
                    raise ValueError("invalid code")
                bits >>= depth
                available -= depth
                mask = (1 << width)-1
                if fmt == g4 and field == 1 and entry & 0x8fff == 0x8000:
                    value = seed - prev[1]
                    seed += 1
                elif entry & 32768:
                    extra = (entry & 15) if fmt == g4 else width
                    if not 4 <= extra <= width:
                        raise ValueError("invalid suffix")
                    value = (entry & 0xff0) | (bits & ((1 << extra)-1))
                    bits >>= extra
                    available -= extra
                else:
                    value = entry & mask
                if field in (1,3,4):
                    value = prev[field] = (value+prev[field]) & mask
                if field >= 3 and (vals[0] >> (2*field+2)) & 3 == 3:
                    value |= (bits & 255) << 8
                    bits >>= 8
                    available -= 8
                vals.append(value)
            flags,t,b,x,y = vals
            out.extend(build_record(flags&255, (flags>>8)&3, flags>>10, t,b,x,y))
        if fmt == g4 and shared:
            seed = next_seed
        if fmt == g4 and (seed != next_seed or seed > 4096):
            raise ValueError("incorrect tile count")
        if available < 0 or len(out) > end:
            raise ValueError("invalid group data")
        out.extend(bytes(end-len(out)))
    if not tail and 0 < size-len(out) <= 3:
        out.extend(bytes(size-len(out)))
    if pos != limit or len(out)+tail != size:
        raise ValueError("invalid section length")
    return bytes(out)+data[limit:limit+tail]


def main(argv=None):
    import argparse

    formats = {fmt.name: fmt for fmt in (g3, g4)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=formats)
    parser.add_argument("action", choices=("pack", "unpack"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    codec = formats[args.format]
    convert = codec.pack if args.action == "pack" else codec.unpack
    args.output.write_bytes(convert(args.source.read_bytes()))


if __name__ == "__main__":
    main()
