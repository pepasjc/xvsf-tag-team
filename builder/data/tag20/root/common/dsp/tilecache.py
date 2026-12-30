"""Decoded sprite tiles kept in the RAM a battle leaves free (tilecache.S).

A fighter uses the same few tiles over and over. A copy costs about a tenth of a DSM5 decode and a fifth of the game's
RLE. The loader copies the code to `at` after its last read, writes the start of the free RAM to at - 8 and `at` itself
to at - 4; clearing at - 4 switches the cache off. The free RAM ends at the table, 4 KB below."""
from functools import lru_cache
from pathlib import Path
import struct

TABLE = 4096                # 1024 chains
LARGEST = 8192              # tiles above this are always decoded: a record must fit into the smallest ring
HEADER = 12                 # record: tile address, next record of the chain, bytes and chain


def _build(text, at, defs):
    from tempfile import TemporaryDirectory

    from pepa.engines.capcom_dsp import dlib
    with TemporaryDirectory() as folder:
        path = Path(folder) / "tilecache.S"
        path.write_text(text)
        code, symbols = dlib.assemble(str(path), at, folder, defs + [f"LARGEST={LARGEST}"])
    bad = dlib.hazards(code, at)
    if bad:
        raise ValueError(bad)
    return code, symbols


@lru_cache(None)
def assembled(at, plain, scene, start=None, low=0, out=None):
    """-> bytes and offset of the state words behind the code; parameters as for code()"""
    if at % 8:
        raise ValueError("the cache needs an address that is a multiple of 8")
    if low % 0x20000:
        raise ValueError("low goes in steps of 128 KB")
    text = Path(__file__).with_name("tilecache.S").read_text()
    data, symbols = _build(text, at, [f"PLAIN=0x{plain:x}", f"SCENE=0x{scene:x}", f"TABLE=0x{at - 8 - TABLE:x}",
                                      f"START=0x{start or at - 8:x}", f"LOW=0x{low >> 17:x}"] + ([f"OUT=0x{out:x}"] if out else []))
    return data + bytes(-len(data) % 8), symbols["STATE"] - at


def code(at, plain, scene, start=None, low=0, out=None):
    """The cache for the address `at`; plain: where the decoder's dispatch goes on; scene: byte that is 8 in a fight;
    start: word with the start of the free RAM (default: at - 8); low: tiles below this address (128 KB steps) are never
    kept (the buffer a game reads tiles from the disc into); out: halfword that is 8 while a battle is on, for a game where
    `scene` keeps its 8 when a fight is left through the pause: any other value switches the cache off."""
    return assembled(at, plain, scene, start, low, out)[0]


STASH, LEAST = 0x5000, 0xc000      # MvC: bytes at the start of the free RAM for the decode-ahead, free RAM the cache needs
MVC_OFF = 0x540                     # the cache in the block behind the RAM decoder (up to its byte 0x800)


def mvc(at, plain, table, mbx):
    return mvc_assembled(at, plain, table, mbx)[0]


def mvc_assembled(at, plain, table, mbx):
    """-> bytes and offset of the state words.
    MvC: the cache stands in front of the RAM decoder `plain` (dshptr) and finds the free RAM in the mailbox of the
    decode-ahead (tools/speed4/dxahead.py), which keeps to its first STASH bytes when there are LEAST or more. The loader
    copies the code, and with it cleared state, for every battle. table: the last 4 KB below the mailbox's fixed end."""
    text = Path(__file__).with_name("tilecache.S").read_text()
    data, symbols = _build(text, at, [f"PLAIN=0x{plain:x}", "SCENE=0x8007b828", f"TABLE=0x{table:x}", f"MBX=0x{mbx:x}",
                                "OPTION=0x80011768", "LOADED=0x8001b4e0", f"STASH=0x{STASH:x}", f"LEAST=0x{LEAST:x}"])
    return data + bytes(-len(data) % 8), symbols["STATE"] - at


def gate(at, dec, table, slots, where, room):
    """-> [(address, bytes)]: the dispatch at `dec` goes through a check at `where`, which enters the cache only while the
    word at - 4 holds `at`."""
    hi, lo = (table + 0x8000) >> 16, table & 0xffff
    text = f"""
        .set    noreorder
        .set    noat
        .text
        lui     $t8, %hi({at})
        addiu   $t8, $t8, %lo({at})
        lw      $t9, -4($t8)
        addiu   $t2, $t1, {4 * slots}
        bne     $t9, $t8, 1f
        nop
        jr      $t8
        nop
1:      j       {dec + 16}
        nop
"""
    body = _build(text, where, [])[0].rstrip(b"\0")
    body += bytes(-len(body) % 4 + 4)
    if len(body) > room:
        raise ValueError(f"the gate takes {len(body)} of {room} bytes")
    old = struct.pack("<4I", 0, 0x3c090000 | hi, 0x25290000 | lo, 0x252a0000 | 4 * slots)[4:]
    new = struct.pack("<2I", 0x08000000 | where >> 2 & 0x3ffffff, 0x25290000 | lo)
    return [(dec + 8, new), (where, body)], old


def apply(patches, at, dec, table, slots, where, room):
    """The patches of the DSM5 decoder with the gate in its dispatch."""
    extra, old = gate(at, dec, table, slots, where, room)
    out = []
    for a, d in patches:
        if a == dec:
            if d[4:16] != old:
                raise ValueError("the dispatch does not start as expected")
            d = d[:8] + extra[0][1] + d[16:]
        out.append((a, d))
    return out + [extra[1]]
