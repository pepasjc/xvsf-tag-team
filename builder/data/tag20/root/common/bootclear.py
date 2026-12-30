"""Clear the words that switch code in upper RAM on, before the game starts.

A console keeps its RAM over RESET and over the menu of an optical drive emulator.  A word the battle loader sets once it
has copied code (tile cache, group decoder) then still says "ready" while the game boots, and the first sprite of the boot
screen jumps into whatever is there now.  The stub runs first (PS-EXE header pc0) and goes on to the old entry point.
Test: tests/test_scenario_warmboot.py"""
import struct


def stub(entry, words):
    out = []
    for a in words:
        out += [0x3C080000 | (a + 0x8000) >> 16 & 0xFFFF, 0xAD000000 | a & 0xFFFF]      # lui t0 / sw zero
    out += [0x08000000 | entry >> 2 & 0x3FFFFFF, 0]
    return struct.pack("<%dI" % len(out), *out)


def apply(read, write, header, at, words):
    """read / write(address, ..) on the executable; header: address of its first byte (load address - 0x800); at: zero
    bytes of the file that nothing uses at boot"""
    entry = struct.unpack("<I", read(header + 0x10, 4))[0]
    code = stub(entry, words)
    assert read(at, len(code)) == bytes(len(code)), "%08x is in use" % at
    write(at, code)
    write(header + 0x10, struct.pack("<I", at))
    return entry
