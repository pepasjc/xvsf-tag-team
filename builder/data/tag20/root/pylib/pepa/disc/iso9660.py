"""ISO9660 on raw CD images (MODE1/2352, MODE2/2352 Form 1, or plain 2048-byte
.iso): list, extract, read and write files, update directory records, append
relocated files past the image end, move a grown file into a padding file,
full re-layout, and a minimal image builder.

    python -m pepa.disc.iso9660 list    IMAGE.bin
    python -m pepa.disc.iso9660 extract IMAGE.bin OUTDIR [PATTERN...] [--lba-map FILE.json]
                                        [--key basename|path] [--max-size BYTES] [--skip .STR,.XA]
    python -m pepa.disc.iso9660 cat     IMAGE.bin PATH > out
    python -m pepa.disc.iso9660 write   IMAGE.bin PATH FILE      in place (must fit the file's sectors)
    python -m pepa.disc.iso9660 append  IMAGE.bin PATH FILE      relocate past the end, repoint the record
    python -m pepa.disc.iso9660 scan    IMAGE.bin WORD [--skip .STR,.XA]   whole-word hits in every file
    python -m pepa.disc.iso9660 info    IMAGE.bin

    from pepa.disc.iso9660 import IsoImage
    img = IsoImage("game.bin", writable=True)
    img.read_file("DATA/FONT.BIN")
    img.write_file("SLPS_001.54", exe)              # same sectors, EDC/ECC regenerated
    lba = img.append_file("SLPS_001.54", bigger)    # past the end + 150-sector post-gap, record repointed

Paths are "DIR/NAME.EXT" (no version, no leading slash; lookups also accept
"/DIR/NAME.EXT", backslashes and any case). Writing never touches an image
an emulator holds open: `ensure_writable()` / `prepare_output()` refuse a
locked file (a half-copied image boots to a crash).

Post-gap: pressed discs end with 150 empty sectors after the last file
(the drive reads ahead). Appended files keep that gap: with the exec in
the very last sector, the BIOS's read-ahead ran off the image
and a PS3 froze on the Sony logo while emulators that tolerate the overrun
booted. POSTGAP pad sectors match pressed ones: sync, header, zero
subheader and body, no EDC/ECC (Mode 1: a zero data sector with EDC/ECC).

Game-specific file tables (a game that finds files through its own LBA
table in the exe, not ISO9660) stay in the game project: `relayout()` takes
hooks {path: fn(data, positions) -> new data} for them.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import struct
import sys
from dataclasses import dataclass

from pepa.disc import sector as S
from pepa.disc.sector import SECTOR, USER

POSTGAP = 150


class ImageLocked(RuntimeError):
    """The image is open in another program (an emulator)."""


@dataclass
class Entry:
    path: str          # "DIR/NAME.EXT"; "" is the root directory
    lba: int
    size: int
    flags: int
    rec_lba: int       # sector holding this entry's directory record (-1: the root, in the PVD)
    rec_off: int       # offset of the record in that sector's user data
    parent: str        # path of the directory holding the record

    @property
    def is_dir(self) -> bool:
        return bool(self.flags & 2)

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def sectors(self) -> int:
        return (self.size + USER - 1) // USER


def norm(path: str) -> str:
    """'\\\\DIR\\\\FILE.BIN;1' / '/DIR/FILE.BIN' -> 'DIR/FILE.BIN'."""
    p = path.replace("\\", "/").strip("/")
    return "/".join(part.split(";")[0] for part in p.split("/")) if p else ""


def both32(v: int) -> bytes:
    return struct.pack("<I", v) + struct.pack(">I", v)


def both16(v: int) -> bytes:
    return struct.pack("<H", v) + struct.pack(">H", v)


def ensure_writable(path: str) -> None:
    """Raise ImageLocked when `path` exists but cannot be opened for writing."""
    if os.path.exists(path):
        try:
            open(path, "r+b").close()
        except PermissionError as e:
            raise ImageLocked(f"{path} is open in another program (an emulator?) - close it; "
                              "image NOT touched") from e


def prepare_output(src: str, dst: str, fresh: bool = False) -> str:
    """Make `dst` a full copy of `src` to patch in place.

    A copy that failed halfway (the emulator held the target) leaves a short
    stump that boots to a crash, and later runs would patch the stump: a dst
    shorter than src is recopied. fresh=True always starts from a new copy
    (an image kept from an earlier build carries that build's leftovers).
    Refuses (ImageLocked) when dst is open in another program."""
    if os.path.exists(dst) and (fresh or os.path.getsize(dst) < os.path.getsize(src)):
        ensure_writable(dst)
        os.remove(dst)
    ensure_writable(dst)
    if not os.path.exists(dst):
        try:
            shutil.copyfile(src, dst)
        except BaseException:
            if os.path.exists(dst):
                os.remove(dst)
            raise
    return dst


class IsoImage:
    """A raw (2352) or cooked (2048) CD image with an ISO9660 file system.

    IsoImage(path, writable=False) opens a file; IsoImage(data=bytes) works on
    a copy in memory (getvalue() / save(path) to get it back); IsoImage(fileobj=f,
    writable=True) works on any seekable file object (pepa.disc.overlay.OverlayFile)."""

    def __init__(self, path: str | None = None, writable: bool = False, data: bytes | None = None,
                 raw_size: int | None = None, mode: int | None = None, fileobj=None):
        self.path = path
        if fileobj is not None:
            self.f = fileobj
        elif data is not None:
            self.f = io.BytesIO(bytearray(data))
        else:
            if writable:
                ensure_writable(path)
            self.f = open(path, "r+b" if writable else "rb")
        self.writable = writable or data is not None
        self.raw_size = raw_size or self._detect_raw()
        if self.raw_size == USER:
            self.mode, self.off = 0, 0
        else:
            self.mode = mode or self._raw_bytes(16)[15] or 2
            self.off = S.data_offset(self.mode)
        self._entries = None
        pvd = self.user(16)
        if pvd[1:6] != b"CD001":
            raise ValueError(f"{path or 'image'}: no ISO9660 volume descriptor at sector 16")

    # --- raw access ----------------------------------------------------------
    def _detect_raw(self) -> int:
        self.f.seek(0, 2)
        size = self.f.tell()
        self.f.seek(16 * SECTOR)
        head = self.f.read(16)
        if size % SECTOR == 0 and head[:12] == S.SYNC:
            return SECTOR
        self.f.seek(16 * USER)
        if self.f.read(6)[1:6] == b"CD001":
            return USER
        return SECTOR

    def _raw_bytes(self, lba: int) -> bytes:
        self.f.seek(lba * self.raw_size)
        return self.f.read(self.raw_size)

    @property
    def sectors(self) -> int:
        self.f.seek(0, 2)
        return self.f.tell() // self.raw_size

    def raw(self, lba: int) -> bytes:
        """The whole stored sector (2352 or 2048 bytes; short/empty past the end)."""
        return self._raw_bytes(lba)

    def user(self, lba: int) -> bytes:
        """The 2048 data bytes of a sector."""
        self.f.seek(lba * self.raw_size + self.off)
        return self.f.read(USER)

    def write_raw(self, lba: int, sec: bytes) -> None:
        self.f.seek(lba * self.raw_size)
        self.f.write(sec)

    def seal(self, sec: bytearray) -> bytearray:
        """EDC/ECC for a data sector of this image (Mode 1, or Mode 2 Form 1 even
        when its subheader says otherwise - data written here is 2048-byte data)."""
        if self.raw_size == USER:
            return sec
        return S.fix_mode1(sec) if sec[15] == 1 else S.fix_form1(sec)

    def _blank(self, lba: int) -> bytearray:
        if self.raw_size == USER:
            return bytearray(USER)
        if self.mode == 1:
            sec = bytearray(SECTOR)
            sec[0:12] = S.SYNC
            sec[12:15] = S.msf(lba)
            sec[15] = 1
            return sec
        return S.new_sector(lba)

    def patch_user(self, lba: int, off: int, data: bytes) -> None:
        """Overwrite bytes of one sector's user data and reseal it."""
        sec = bytearray(self._raw_bytes(lba))
        o = self.off + off
        sec[o:o + len(data)] = data
        self.write_raw(lba, self.seal(sec))

    # --- the file system -------------------------------------------------------
    def pvd(self) -> bytes:
        return self.user(16)

    def root(self) -> tuple[int, int]:
        r = self.pvd()[156:190]
        return struct.unpack_from("<I", r, 2)[0], struct.unpack_from("<I", r, 10)[0]

    def volume_size(self) -> int:
        return struct.unpack_from("<I", self.pvd(), 80)[0]

    def entries(self, refresh: bool = False) -> list[Entry]:
        """Every file and directory, depth first in directory order (the root first)."""
        if self._entries is None or refresh:
            lba, size = self.root()
            out = [Entry("", lba, size, 2, -1, 156, "")]
            self._walk(lba, size, "", out)
            self._entries = out
        return self._entries

    def _walk(self, lba, size, path, out):
        for s in range((size + USER - 1) // USER):
            d = self.user(lba + s)
            p = 0
            while p < USER and d[p]:
                ln = d[p]
                nl = d[p + 32]
                name = d[p + 33:p + 33 + nl]
                if name not in (b"\0", b"\1"):
                    n = name.decode("latin1").split(";")[0]
                    full = f"{path}/{n}" if path else n
                    e = Entry(full, struct.unpack_from("<I", d, p + 2)[0], struct.unpack_from("<I", d, p + 10)[0],
                              d[p + 25], lba + s, p, path)
                    out.append(e)
                    if e.is_dir:
                        self._walk(e.lba, e.size, full, out)
                p += ln

    def files(self) -> dict:
        """{path: (lba, size)} of every file."""
        return {e.path: (e.lba, e.size) for e in self.entries() if not e.is_dir}

    def dirs(self) -> dict:
        """{path: (lba, size)} of every directory ("" = root)."""
        return {e.path: (e.lba, e.size) for e in self.entries() if e.is_dir}

    def find(self, path: str) -> Entry:
        want = norm(path).upper()
        for e in self.entries():
            if e.path.upper() == want:
                return e
        raise KeyError(path)

    def exists(self, path: str) -> bool:
        try:
            self.find(path)
            return True
        except KeyError:
            return False

    def read(self, lba: int, size: int) -> bytes:
        if self.raw_size == USER:
            self.f.seek(lba * USER)
            return self.f.read(size)
        out = bytearray()
        for s in range((size + USER - 1) // USER):
            out += self.user(lba + s)
        return bytes(out[:size])

    def read_file(self, path: str) -> bytes:
        e = self.find(path)
        return self.read(e.lba, e.size)

    def lba_map(self, key: str = "path") -> dict:
        """{path or basename: [lba, size]} of every file. key="basename" gives a
        flat map by file name (asserts names are unique)."""
        out = {}
        for e in self.entries():
            if e.is_dir:
                continue
            k = e.name if key == "basename" else e.path
            assert k not in out, f"duplicate basename {k}"
            out[k] = [e.lba, e.size]
        return out

    def extract(self, outdir: str, patterns=None, max_size: int | None = None, skip=()) -> list[Entry]:
        """Write files under outdir with their ISO paths. patterns: substrings
        (any case) of the paths to take; skip: suffixes to leave out (.STR,
        .XA - Form 2 streams are not 2048-byte data); max_size: bigger files
        are left out. Returns the entries written."""
        done = []
        for e in self.entries():
            if e.is_dir:
                continue
            if patterns and not any(p.lower() in e.path.lower() for p in patterns):
                continue
            if skip and e.path.upper().endswith(tuple(x.upper() for x in skip)):
                continue
            if max_size is not None and e.size > max_size:
                continue
            dst = os.path.join(outdir, *e.path.split("/"))
            os.makedirs(os.path.dirname(dst) or outdir, exist_ok=True)
            with open(dst, "wb") as o:
                o.write(self.read(e.lba, e.size))
            done.append(e)
        return done

    def grep(self, pattern: bytes, skip=(".STR", ".XA", ".FIL", ".VB", ".SEQ"), context: int = 24):
        """Yield (path, offset, context bytes) for every regex match in every file."""
        rx = re.compile(pattern)
        for e in self.entries():
            if e.is_dir or e.path.upper().endswith(tuple(skip)):
                continue
            data = self.read(e.lba, e.size)
            for m in rx.finditer(data):
                yield e.path, m.start(), data[max(0, m.start() - context):m.start() + context]

    # --- writing ---------------------------------------------------------------
    def _need_write(self):
        if not self.writable:
            raise PermissionError("image opened read-only (writable=True to patch)")

    def write_sectors(self, lba: int, data: bytes, eof: bool = False, zero_tail: bool = False) -> int:
        """Write `data` as 2048-byte blocks from `lba` on, resealing every sector.

        Sectors past the end of the image are created (sync, header, data
        subheader). An existing sector without sync - a gap left inside the
        file when a later file was appended first - is rebuilt too (DuckStation
        never completes a read of such a sector; Beetle does). On Mode 2 Form 1
        images, non-final sectors and eof=True writes normalize the Form 1 data
        subheader to 0x08 so stale EOR+EOF (0x81) bits from previously-occupied
        sectors are never left mid-file; only the last sector gets EOR+EOF
        (0x89) when eof=True. The last partial block overwrites only its own
        bytes unless zero_tail. Returns the number of sectors written."""
        self._need_write()
        nsec = (len(data) + USER - 1) // USER
        end = self.sectors
        for s in range(nsec):
            n = lba + s
            if n >= end:
                sec = self._blank(n)
            else:
                sec = bytearray(self._raw_bytes(n))
                if self.raw_size == SECTOR:
                    if sec[1:11] != bytes([0xFF] * 10):
                        sec = self._blank(n)
                    if self.mode == 2 and (sec[16:24] == bytes(8) or eof or s < nsec - 1):
                        sec[16:24] = S.new_sector(n)[16:24]
            chunk = data[s * USER:(s + 1) * USER]
            if zero_tail:
                chunk = chunk.ljust(USER, b"\0")
            sec[self.off:self.off + len(chunk)] = chunk
            if eof and s == nsec - 1 and self.mode == 2 and self.raw_size == SECTOR:
                sec[18] |= 0x81
                sec[22] |= 0x81
            self.write_raw(n, self.seal(sec))
        return nsec

    def write_file(self, path: str, data: bytes, update_size: bool = True) -> Entry:
        """Write a file in place. It must fit the sectors the file occupies now
        (an oversized write would clobber the next file's first sector - relocate
        it with append_file instead). A changed size is written to the record."""
        e = self.find(path)
        nsec = (len(data) + USER - 1) // USER
        if nsec > max(e.sectors, 1):
            raise ValueError(f"{e.path}: {nsec} sectors do not fit the {e.sectors} it occupies - "
                             "relocate it (append_file)")
        self.write_sectors(e.lba, data)
        if update_size and len(data) != e.size:
            self.set_extent(e.path, size=len(data))
        return self.find(e.path)

    def patch_file(self, path: str, offset: int, data: bytes) -> list[int]:
        """Overwrite bytes of a file at `offset` (inside its current size);
        returns the sectors resealed."""
        self._need_write()
        e = self.find(path)
        if offset < 0 or offset + len(data) > e.size:
            raise ValueError(f"{e.path}: patch {offset:#x}+{len(data)} outside the file ({e.size} bytes)")
        touched = []
        o = offset
        while o < offset + len(data):
            s, within = divmod(o, USER)
            k = min(USER - within, offset + len(data) - o)
            self.patch_user(e.lba + s, within, data[o - offset:o - offset + k])
            touched.append(e.lba + s)
            o += k
        return touched

    def set_extent(self, path: str, lba: int | None = None, size: int | None = None) -> None:
        """Point a directory record at a new extent and/or size (both byte orders)."""
        self._need_write()
        e = self.find(path)
        lba = e.lba if lba is None else lba
        size = e.size if size is None else size
        if e.rec_lba < 0:
            self.patch_user(16, 156 + 2, both32(lba) + both32(size))
        else:
            self.patch_user(e.rec_lba, e.rec_off + 2, both32(lba) + both32(size))
        self._entries = None

    def update_dir_entries(self, dir_path: str, updates: dict) -> int:
        """{name: (lba, size)} for records of one directory (names without
        version, exact case); one reseal per touched sector. Returns the count."""
        self._need_write()
        d = self.find(dir_path) if norm(dir_path) else self.entries()[0]
        n = 0
        for s in range(d.sectors):
            sec = bytearray(self._raw_bytes(d.lba + s))
            touched = False
            i = 0
            while i < USER:
                ln = sec[self.off + i]
                if ln == 0:
                    break
                nl = sec[self.off + i + 32]
                nm = sec[self.off + i + 33:self.off + i + 33 + nl].decode("ascii", "replace").split(";")[0]
                if nm in updates:
                    new_lba, new_sz = updates[nm]
                    sec[self.off + i + 2:self.off + i + 18] = both32(new_lba) + both32(new_sz)
                    touched = True
                    n += 1
                i += ln
            if touched:
                self.write_raw(d.lba + s, self.seal(sec))
        self._entries = None
        return n

    def set_volume_size(self, nsec: int) -> None:
        self.patch_user(16, 80, both32(nsec))

    def data_end(self) -> int:
        """First sector after every extent the file system names."""
        end = 0
        for e in self.entries():
            end = max(end, e.lba + max(e.sectors, 1))
        return end

    def pad_image(self, end_lba: int, postgap: int = POSTGAP) -> int:
        """Grow the image with empty sectors up to end_lba + postgap; returns how many."""
        self._need_write()
        have = self.sectors
        want = end_lba + postgap
        self.f.seek(have * self.raw_size)
        for n in range(have, want):
            if self.raw_size == USER:
                self.f.write(bytes(USER))
            elif self.mode == 1:
                self.f.write(S.build_mode1(n))
            else:
                self.f.write(S.pad_sector(n))
        return max(0, want - have)

    def append_file(self, path: str, data: bytes, at: int | None = None, postgap: int = POSTGAP,
                    register: bool = True, update_volume: bool = False) -> int:
        """Write `data` past the end of the image (or at `at`), keep the post-gap
        after it, and repoint `path`'s directory record (register=False: a blob
        only the game's own code knows about). Returns its LBA.

        Default position: after every ISO extent and after the image's own
        data (its size minus the post-gap it already has)."""
        self._need_write()
        if at is None:
            at = max(self.data_end(), self.sectors - postgap)
        n = self.write_sectors(at, data)
        self.pad_image(at + n, postgap)
        if register:
            self.set_extent(path, at, len(data))
        if update_volume:
            self.set_volume_size(max(self.volume_size(), self.sectors))
        return at

    def move_file_into(self, path: str, data: bytes, donor: str) -> int:
        """Write `path` with new contents (any size) into the last sectors of the
        file `donor` (a padding file, whole sectors), which shrinks by as many
        sectors; both records are updated. Returns the new LBA."""
        self._need_write()
        d = self.find(donor)
        n = (len(data) + USER - 1) // USER
        dn = d.sectors
        assert d.size % USER == 0 and n < dn, f"{donor}: {dn} sectors cannot give {n}"
        lba = d.lba + dn - n
        for i in range(n):
            sec = bytearray(self._raw_bytes(lba + i))
            if self.mode == 2 and self.raw_size == SECTOR:
                sub = 0x89 if i == n - 1 else 0x08         # data, the last one also end of record/file
                sec[16:24] = bytes((0, 0, sub, 0)) * 2
            sec[self.off:self.off + USER] = data[i * USER:(i + 1) * USER].ljust(USER, b"\0")
            self.write_raw(lba + i, self.seal(sec))
        self.set_extent(donor, d.lba, d.size - n * USER)
        self.set_extent(path, lba, len(data))
        return lba

    # --- lifetime --------------------------------------------------------------
    def flush(self):
        self.f.flush()

    def close(self):
        self.f.close()

    def getvalue(self) -> bytes:
        return self.f.getvalue()

    def save(self, path: str) -> None:
        ensure_writable(path)
        with open(path, "wb") as o:
            o.write(self.f.getvalue())

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


# --- full re-layout -------------------------------------------------------------
GAP = "__GAP__"


def relayout(src: str | bytes, out_path: str | None, front: list, tail: list, *, front_start: int,
             front_end: int, contents: dict | None = None, hooks: dict | None = None,
             fixed: dict | None = None, postgap: int = POSTGAP, write_cue: bool = True,
             tail_submode: int = 0x20):
    """Rebuild an image with a new file layout. Returns (positions, front_free, image bytes).

    front / tail: ordered paths of files and directories ("DIR" for a directory,
    "" for the root). `front` fills [front_start, front_end) - the sectors there
    are blanked first - and one GAP entry takes all the free room at that point
    (it pushes the rest to the region's end); `tail` goes after the original end,
    followed by `postgap` pad sectors. Everything not listed stays where it is.
    contents: {path: bytes} for files whose data changes; everything else is
    copied as raw sectors with only the MSF moved (Mode 2's EDC/ECC leave the
    header out; Mode 1 sectors are resealed).
    hooks: {path: fn(data, positions) -> bytes}, for files that hold the game's
    own file table (an exe): called once with {} to size the file, then with
    the final {path: (lba, size)}; the result may not need more sectors.
    fixed: {path: (lba, size, raw sectors or None)} placed by the caller.
    Directory records (both byte orders), '.'/'..', the path tables the PVD
    names and the volume space size are rewritten."""
    img = IsoImage(data=src if isinstance(src, (bytes, bytearray)) else open(src, "rb").read())
    if img.raw_size != SECTOR:
        raise ValueError("relayout needs a raw 2352-byte image")
    raw = img.getvalue()
    nsec0 = len(raw) // SECTOR
    mode = img.mode
    off = img.off
    out = bytearray(raw)
    ents = img.entries()
    dirs = {e.path: (e.lba, e.size) for e in ents if e.is_dir}
    files = {e.path: (e.lba, e.size) for e in ents if not e.is_dir}
    front = [p if p == GAP else norm(p) for p in front]
    tail = [norm(p) for p in tail]
    contents = {norm(k): v for k, v in (contents or {}).items()}
    hooks = {norm(k): v for k, v in (hooks or {}).items()}
    fixed = {norm(k): v for k, v in (fixed or {}).items()}

    def sector(lba):
        return raw[lba * SECTOR:(lba + 1) * SECTOR]

    def file_bytes(p):
        lba, size = files[p]
        return b"".join(sector(lba + i)[off:off + USER] for i in range((size + USER - 1) // USER))[:size]

    def make(lba, data, sub):
        return bytes(S.build_mode1(lba, data) if mode == 1 else S.build_form1(lba, data, submode=sub))

    def write(lba, sec):
        end = (lba + 1) * SECTOR
        if end > len(out):
            out.extend(bytes(end - len(out)))
        out[lba * SECTOR:end] = sec

    def user(lba):
        return bytes(out[lba * SECTOR + off:lba * SECTOR + off + USER])

    def patch_user(lba, o, data):
        s = bytearray(out[lba * SECTOR:(lba + 1) * SECTOR])
        s[off + o:off + o + len(data)] = data
        img.seal(s)
        out[lba * SECTOR:(lba + 1) * SECTOR] = s

    for p, fn in hooks.items():                    # size only; positions come later
        contents[p] = fn(file_bytes(p), {})

    def size_of(p):
        if p in contents:
            return len(contents[p])
        return (dirs if p in dirs else files)[p][1]

    pos = {}
    lba = front_start
    total_front = sum(max((size_of(p) + USER - 1) // USER, 1) for p in front if p != GAP)
    assert front_start + total_front <= front_end, \
        f"front region overflows by {front_start + total_front - front_end} sectors"
    front_free = front_end - (front_start + total_front)
    for p in front:
        if p == GAP:
            lba += front_free
            continue
        n = (size_of(p) + USER - 1) // USER
        pos[p] = (lba, size_of(p))
        lba += max(n, 1)
    lba2 = nsec0
    for p in tail:
        n = (size_of(p) + USER - 1) // USER
        pos[p] = (lba2, size_of(p))
        lba2 += max(n, 1)
    new_nsec = lba2 + postgap if tail else nsec0
    for p, (l, sz, _) in fixed.items():
        pos[p] = (l, sz)
    for p, fn in hooks.items():
        old_n = (len(contents[p]) + USER - 1) // USER
        contents[p] = fn(file_bytes(p), pos)
        assert (len(contents[p]) + USER - 1) // USER <= max(old_n, (pos[p][1] + USER - 1) // USER), \
            f"{p}: the hook grew the file after placement"
    for l in range(front_start, front_end):         # blank the front region
        write(l, make(l, bytes(USER), 0x08))
    for p, (l, sz) in pos.items():                  # files
        if p in dirs:
            continue
        if p in fixed:
            if fixed[p][2] is not None:
                for i, s in enumerate(fixed[p][2]):
                    write(l + i, S.relocate(s, l + i))
            continue
        if p in contents:
            data = contents[p]
            n = max(1, (len(data) + USER - 1) // USER)
            for i in range(n):
                write(l + i, make(l + i, data[i * USER:(i + 1) * USER].ljust(USER, b"\0"),
                                  0x89 if i == n - 1 else 0x08))
        else:
            ol, osz = files[p]
            for i in range((osz + USER - 1) // USER):
                write(l + i, S.relocate(sector(ol + i), l + i))
    for p, (l, sz) in pos.items():                  # directories: copy, then fix records
        if p in dirs:
            ol, osz = dirs[p]
            for i in range((osz + USER - 1) // USER):
                write(l + i, S.relocate(sector(ol + i), l + i))
    dirpos = {d: pos.get(d, dirs[d]) for d in dirs}
    for e in ents[1:]:
        if e.path in pos:
            nl, nsz = pos[e.path]
            s = e.rec_lba - dirs[e.parent][0]
            patch_user(dirpos[e.parent][0] + s, e.rec_off + 2,
                       both32(nl) + both32(nsz if not e.is_dir else dirs[e.path][1]))
    if "" in pos:                                   # the root moved: the PVD's root record
        patch_user(16, 156 + 2, both32(pos[""][0]))
    for d, (l, sz) in dirpos.items():               # '.' and '..'
        par = d.rsplit("/", 1)[0] if "/" in d else ""
        dl = user(l)[0]
        patch_user(l, 2, both32(l))
        patch_user(l, dl + 2, both32(dirpos[par][0]))
    pvd = img.user(16)
    ptsize = struct.unpack_from("<I", pvd, 132)[0]
    names = {dirs[d][0]: d for d in dirs}
    tables = [(struct.unpack_from("<I", pvd, 140)[0], False), (struct.unpack_from("<I", pvd, 144)[0], False),
              (struct.unpack_from(">I", pvd, 148)[0], True), (struct.unpack_from(">I", pvd, 152)[0], True)]
    for tl, big in tables:
        if not tl:
            continue
        nts = max(1, (ptsize + USER - 1) // USER)
        pt = bytearray(b"".join(user(tl + i) for i in range(nts)))
        p = 0
        while p < ptsize:
            nl = pt[p]
            olba = struct.unpack_from(">I" if big else "<I", pt, p + 2)[0]
            struct.pack_into(">I" if big else "<I", pt, p + 2, dirpos[names[olba]][0])
            p += 8 + nl + (nl & 1)
        for i in range(nts):
            patch_user(tl + i, 0, bytes(pt[i * USER:(i + 1) * USER]))
    patch_user(16, 80, both32(new_nsec))
    for l in range(lba2, new_nsec):
        write(l, make(l, bytes(USER), tail_submode))
    out = out[:new_nsec * SECTOR]
    if out_path:
        ensure_writable(out_path)
        with open(out_path, "wb") as f:
            f.write(out)
        if write_cue:
            from pepa.disc import cue
            cue.write(os.path.splitext(out_path)[0] + ".cue",
                      cue.single_track(os.path.basename(out_path), "MODE1/2352" if mode == 1 else "MODE2/2352"))
    return pos, front_free, bytes(out)


# --- a minimal image builder (tests, new discs) -----------------------------------
def _dir_record(name: bytes, lba: int, size: int, flags: int, date: bytes = bytes(7)) -> bytes:
    nl = len(name)
    ln = 33 + nl + (1 - nl % 2)
    r = bytearray(ln)
    r[0] = ln
    r[2:10] = both32(lba)
    r[10:18] = both32(size)
    r[18:25] = date
    r[25] = flags
    r[28:32] = both16(1)
    r[32] = nl
    r[33:33 + nl] = name
    return bytes(r)


def build_iso(files: dict, mode: int = 2, volume_id: str = "PEPA", system_id: str = "",
              system_area: bytes = b"", postgap: int = POSTGAP, raw: bool = True) -> bytes:
    """A complete ISO9660 image from {"DIR/NAME.EXT": bytes}: system area 0-15,
    PVD 16, terminator 17, path tables L 18/19 and M 20/21, directories, then
    the files (sorted by path), then `postgap` pad sectors. mode 1 = MODE1/2352,
    2 = MODE2/2352 Form 1 (last sector of each file EOR+EOF), raw=False = 2048."""
    files = {norm(k): v for k, v in files.items()}
    tree = {"": []}
    for p in sorted(files):
        parts = p.split("/")
        for k in range(1, len(parts)):
            d = "/".join(parts[:k])
            if d not in tree:
                tree[d] = []
                tree["/".join(parts[:k - 1])].append((parts[k - 1], d, True))
        tree["/".join(parts[:-1])].append((parts[-1], p, False))
    # directories in path-table order: by depth, then parent number, then name
    order = [""]
    for d in order:
        for name, child, isdir in sorted(tree[d]):
            if isdir:
                order.append(child)
    number = {d: i + 1 for i, d in enumerate(order)}

    def recs_of(d):
        return sorted(tree[d])

    def dir_size(d):
        size, used = USER, 34 * 2
        for name, child, isdir in recs_of(d):
            ln = len(_dir_record((name if isdir else name + ";1").encode(), 0, 0, 0))
            if used + ln > USER:
                size += USER
                used = 0
            used += ln
        return size

    lba = 22
    dlba = {}
    for d in order:
        dlba[d] = lba
        lba += dir_size(d) // USER
    flba = {}
    for p in sorted(files):
        flba[p] = lba
        lba += max(1, (len(files[p]) + USER - 1) // USER)
    data_end = lba
    total = data_end + postgap
    blocks = {}                       # lba -> (2048 bytes, eof)

    def put(at, data):
        n = max(1, (len(data) + USER - 1) // USER)
        for i in range(n):
            blocks[at + i] = (data[i * USER:(i + 1) * USER].ljust(USER, b"\0"), i == n - 1)

    put(0, system_area.ljust(16 * USER, b"\0")[:16 * USER])
    for i in range(16):
        blocks[i] = (blocks[i][0], False)
    # path tables
    pt_l, pt_m = bytearray(), bytearray()
    for d in order:
        name = d.rsplit("/", 1)[-1].encode() if d else b"\0"
        parent = number[d.rsplit("/", 1)[0] if "/" in d else ""]
        for tab, end in ((pt_l, "<"), (pt_m, ">")):
            tab += bytes([len(name), 0]) + struct.pack(end + "I", dlba[d]) + struct.pack(end + "H", parent)
            tab += name + (b"\0" if len(name) & 1 else b"")
    for d in order:
        out = bytearray()
        size = dir_size(d)
        parent = d.rsplit("/", 1)[0] if "/" in d else ""
        recs = [_dir_record(b"\0", dlba[d], size, 2), _dir_record(b"\1", dlba[parent], dir_size(parent), 2)]
        for name, child, isdir in recs_of(d):
            if isdir:
                recs.append(_dir_record(name.encode(), dlba[child], dir_size(child), 2))
            else:
                recs.append(_dir_record((name + ";1").encode(), flba[child], len(files[child]), 0))
        for r in recs:
            if len(out) % USER + len(r) > USER:
                out += bytes(USER - len(out) % USER)
            out += r
        put(dlba[d], bytes(out).ljust(size, b"\0"))
    pvd = bytearray(USER)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[6] = 1
    pvd[8:40] = system_id.encode().ljust(32)[:32]
    pvd[40:72] = volume_id.encode().ljust(32)[:32]
    pvd[80:88] = both32(total)
    pvd[120:124] = both16(1)
    pvd[124:128] = both16(1)
    pvd[128:132] = both16(USER)
    pvd[132:140] = both32(len(pt_l))
    struct.pack_into("<I", pvd, 140, 18)
    struct.pack_into("<I", pvd, 144, 19)
    struct.pack_into(">I", pvd, 148, 20)
    struct.pack_into(">I", pvd, 152, 21)
    pvd[156:190] = _dir_record(b"\0", dlba[""], dir_size(""), 2)
    pvd[881] = 1
    put(16, bytes(pvd))
    put(17, b"\xffCD001\x01")
    put(18, bytes(pt_l)); put(19, bytes(pt_l)); put(20, bytes(pt_m)); put(21, bytes(pt_m))
    for p, data in files.items():
        put(flba[p], data)
    out = bytearray()
    for n in range(total):
        data, eof = blocks.get(n, (None, False))
        if not raw:
            out += data if data is not None else bytes(USER)
        elif n >= data_end:
            out += S.build_mode1(n) if mode == 1 else S.pad_sector(n)
        elif mode == 1:
            out += S.build_mode1(n, data or b"")
        else:
            out += S.build_form1(n, data or b"", eof=eof)
    return bytes(out)


# --- command line -----------------------------------------------------------------
def _opt(argv, name, default=None):
    if name in argv:
        i = argv.index(name)
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return default


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd, image = argv[0], argv[1]
    rest = argv[2:]
    if cmd == "list":
        img = IsoImage(image)
        for e in img.entries()[1:]:
            print(f"{e.lba:7d} {e.size:10d} {e.flags:02x} {e.path}{'/' if e.is_dir else ''}")
    elif cmd == "info":
        img = IsoImage(image)
        pvd = img.pvd()
        print(f"sector {img.raw_size}, mode {img.mode}, {img.sectors} sectors; volume "
              f"{pvd[40:72].decode('latin1').strip()!r}, space {img.volume_size()}, "
              f"files {len(img.files())}, data end {img.data_end()}")
    elif cmd == "extract":
        lmap = _opt(rest, "--lba-map")
        key = _opt(rest, "--key", "path")
        maxs = _opt(rest, "--max-size")
        skip = _opt(rest, "--skip", "")
        outdir, pats = rest[0], rest[1:]
        img = IsoImage(image)
        done = img.extract(outdir, pats or None, int(maxs) if maxs else None,
                           tuple(s for s in skip.split(",") if s))
        for e in done:
            print(f"extracted {e.path} ({e.size})")
        if lmap:
            os.makedirs(os.path.dirname(os.path.abspath(lmap)), exist_ok=True)
            with open(lmap, "w") as f:
                json.dump(img.lba_map(key), f, indent=0)
            print(f"wrote {lmap}")
    elif cmd == "cat":
        sys.stdout.buffer.write(IsoImage(image).read_file(rest[0]))
    elif cmd in ("write", "append"):
        with IsoImage(image, writable=True) as img:
            data = open(rest[1], "rb").read()
            if cmd == "write":
                e = img.write_file(rest[0], data)
                print(f"wrote {e.path}: {len(data)} bytes at LBA {e.lba}")
            else:
                lba = img.append_file(rest[0], data)
                print(f"appended {rest[0]}: {len(data)} bytes at LBA {lba}, image {img.sectors} sectors")
    elif cmd == "scan":
        skip = _opt(rest, "--skip", ".STR,.XA,.FIL,.VB,.SEQ")
        word = rest[0].encode()
        pat = rb"(?<![A-Za-z])" + re.escape(word) + rb"(?![A-Za-z])"
        for path, o, ctx in IsoImage(image).grep(pat, tuple(s for s in skip.split(",") if s)):
            print(f"{path} {o:#x} {ctx!r}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
