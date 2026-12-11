"""Bare-metal boot screens injected at a PS-EXE's entry point (GPU driven by CPU stores).

    python -m pepa.systems.ps1.bootsplash card-preview OUT.png ["TITLE" ["SUBTITLE"]]   (no title: logo)
    python -m pepa.systems.ps1.bootsplash disclaimer-preview OUT.png "TITLE" "SUBTITLE" [--url ...]
    python -m pepa.systems.ps1.bootsplash install IN.EXE OUT.EXE ["TITLE" ["SUBTITLE"]] [--hold 3.0]

Generic parts of the Snatcher PS1 translation's boot screens
(snatcher-unified ps1/tools/splash.py card(), bootcard.py, bootsplash.py),
re2tools splash.py (the multi-scene player), and the XvSF / MSHvSF / MvC
boot-card & fan-patch disclaimer system (logopatch.py + logo.S, card2patch.py + card2.S).
Nothing here calls the BIOS, enables interrupts or needs the game's libraries: it runs
before the game's own entry, and the stubs end by jumping to it (or returning).

1. The 1-bpp title card (bootcard.py / logopatch.py): logo_image() (the pepasoft logo) or
   card_image() (a title between bars) + card_bits() + card_stub()
   (with optional VRAM clear & self-wipe at 0x801FF000 for zero-growth in-place EXE placement;
   skip_after=N: START / X on Pad 1 ends the hold from frame N, the same bare-metal poll as Card 2).
2. The 15-bit fan-patch notice / disclaimer card (card2patch.py / card2.S):
   - disclaimer_layer() + compose_disclaimer() / disclaimer_image(): slanted portrait panels
     with vertical gradients (portraits composed at build time from the user's disc) or a clean
     text-only disclaimer banner, rendered to 320x240 15-bit BGR;
   - card15_stub(): tear-free upload to VRAM (0,256), h-blank hold on timer 1, bare-metal
     Pad 1 SIO skip on START / X after `skip_after` frames, VRAM black clear, and optional
     self-wipe from 0x801FF000;
   - install_cards(): chains Card 1 (1-bpp) -> Card 2 (15-bit) inside a PS-EXE's zero area.
3. Animated players over a sprite atlas (VRAM pages + CLUTs uploaded by CPU,
   double buffer at (0,0)/(0,256), one frame = 263 h-blanks on free-running
   timer 1 with the overshoot carried - sync mode 1 did not hold on MiSTer):
   - simple_player(): one scene on a fill colour, entries `id<<24|y<<16|x`,
     id 0xFF = subtractive fade rectangle; ends with `j orig_pc` (bootsplash.py);
     skip_after=N: START / X ends it from frame N;
   - scene_player(): several scenes, per-entry modulation colour, the pad
     (game's readpad routine) skips a scene; a jal-able subroutine (re2tools).
   encode_simple()/encode_scenes() build their timelines; layout_tail() lays out
   code + upload table + sprite table + timeline + pixels at one address.
Atlas helpers: bgr15(), rgb_to_bgr15(), bgr15_to_rgb(), pack_shelves(), vram_8bpp()/vram_4bpp(), sprite_entry().

Gotchas carried over: poll GPUSTAT bit 26 before each command and bit 28
before an A0 upload (bit 25 never read 1 under Beetle); `sltiu` sign-extends,
so h-blank holds stay below 32768 per round; the tail lands in the game's
BSS - copy what must survive before jumping to the game.
Fonts: TrueType files are searched in FONTS_DIR (config key, os.pathsep list),
%WINDIR%/Fonts and the usual Linux/macOS dirs (Windows fonts are not shipped).
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
import zlib

from pepa.core import config
from pepa.systems.ps1 import psexe

W, H = 320, 240
IO = 0x1F80                              # lui half of the I/O page
LINES_PER_FRAME = 263                    # h-blanks per NTSC frame
HBLANK_HZ = 15734                        # NTSC line rate
FADE_ID = 0xFF
NEUTRAL = 0x808080                       # modulation colour = texture as is

_FONT_DIRS = ["/usr/share/fonts/truetype/msttcorefonts", "/usr/share/fonts/truetype",
              "/usr/share/fonts", "/Library/Fonts", "/System/Library/Fonts/Supplemental",
              os.path.expanduser("~/Library/Fonts")]


def _asm():
    from pepa.systems.ps1.mipsasm import Asm, REG
    for i in range(8):                   # the scene player uses $s4..$s7
        REG.setdefault(f"$s{i}", 16 + i)
    return Asm


# --- fonts / the card picture ------------------------------------------------------

def find_font(name: str, dirs=()) -> str | None:
    cands = list(dirs)
    extra = config.get("FONTS_DIR")
    if extra:
        cands += extra.split(os.pathsep)
    if os.environ.get("WINDIR"):
        cands.append(os.path.join(os.environ["WINDIR"], "Fonts"))
    cands += _FONT_DIRS
    if os.path.isfile(name):
        return name
    for d in cands:
        for root, _, files in os.walk(d) if os.path.isdir(d) else ():
            for f in files:
                if f.lower() == name.lower():
                    return os.path.join(root, f)
    return None


def truetype(name: str, size: int, dirs=()):
    from PIL import ImageFont
    p = find_font(name, dirs)
    if p is None:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            raise FileNotFoundError(f"font {name} not found: set FONTS_DIR or install it") from None
    return ImageFont.truetype(p, size)


def card_image(title: str = "", sub: str = "", font=("impact.ttf", 26), subfont=("arialbd.ttf", 11),
               w: int = W, h: int = H, font_loader=truetype):
    """No title: the pepasoft logo (logo_image()). A title: black title between two bars, optional grey
    subtitle under it, on white (splash.card(style="house"))."""
    if not title:
        assert not sub, "the logo card has no subtitle: pass a title for the house card"
        return logo_image(w, h)
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f = font_loader(*font)
    bb = d.textbbox((0, 0), title, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cx, cy = w // 2, (h // 2 - 6 if sub else h // 2)
    bar_w = tw + 24
    d.rectangle([cx - bar_w // 2, cy - th // 2 - 14, cx + bar_w // 2, cy - th // 2 - 10], fill=(0, 0, 0))
    d.rectangle([cx - bar_w // 2, cy + th // 2 + 10, cx + bar_w // 2, cy + th // 2 + 14], fill=(0, 0, 0))
    d.text((cx - tw // 2 - bb[0], cy - th // 2 - bb[1]), title, font=f, fill=(0, 0, 0))
    if sub:
        fs = font_loader(*subfont)
        sb = d.textbbox((0, 0), sub, font=fs)
        d.text((cx - (sb[2] - sb[0]) // 2 - sb[0], cy + th // 2 + 22 - sb[1]), sub, font=fs, fill=(90, 90, 90))
    return im


def logo_image(w: int = W, h: int = H):
    """The pepasoft logo card (pepa.gfx.splash.logo): gold / teal pixel letters on black. Through
    card_bits() the 1-bpp stub shows it as white letters on black."""
    from pepa.gfx import splash
    return splash.logo(w, h)


def card_bits(im) -> bytes:
    """A 320x240 picture as 1 bpp rows, MSB first, 1 = ink (luma < 128)."""
    im = im.convert("L")
    assert im.size == (W, H), im.size
    px = im.load()
    out = bytearray()
    for y in range(H):
        acc = 0
        for x in range(W):
            acc = (acc << 1) | (1 if px[x, y] < 128 else 0)
            if x % 8 == 7:
                out.append(acc)
                acc = 0
    return bytes(out)


def bits_image(bits: bytes):
    from PIL import Image
    return Image.frombytes("1", (W, H), bytes(b ^ 0xFF for b in bits))


# --- 1. the 1-bpp title card stub ----------------------------------------------------

def _emit_self_wipe(a, wipe_start: int, wipe_end: int, next_pc: int, scratch_va: int = 0x801FF000):
    """Copy a 6-instruction position-independent zero loop to `scratch_va`, wipe
    `wipe_start..wipe_end` (word-aligned) to 0, and jump to `next_pc` (xvsf logo.S / card2.S)."""
    assert wipe_start % 4 == 0 and wipe_end % 4 == 0 and wipe_end > wipe_start
    wipe_va = a.org + a.size() + 19 * 4
    a.lui("$t2", (wipe_va >> 16) & 0xFFFF)
    a.ori("$t2", "$t2", wipe_va & 0xFFFF)
    a.addiu("$t3", "$t2", 24)
    a.lui("$t4", (scratch_va >> 16) & 0xFFFF)
    a.ori("$t4", "$t4", scratch_va & 0xFFFF)
    a.addu("$t5", "$t4", "$zero")
    a.label("wipe_copy")
    a.lw("$t6", 0, "$t2")
    a.addiu("$t2", "$t2", 4)
    a.sw("$t6", 0, "$t4")
    a.bne("$t2", "$t3", "wipe_copy")
    a.addiu("$t4", "$t4", 4)
    a.lui("$t2", (wipe_start >> 16) & 0xFFFF)
    a.ori("$t2", "$t2", wipe_start & 0xFFFF)
    a.lui("$t3", (wipe_end >> 16) & 0xFFFF)
    a.ori("$t3", "$t3", wipe_end & 0xFFFF)
    a.lui("$t7", (next_pc >> 16) & 0xFFFF)
    a.ori("$t7", "$t7", next_pc & 0xFFFF)
    a.jr("$t5")
    a.nop()
    assert a.org + a.size() == wipe_va
    a.label("wipe_loop")
    a.sw("$zero", 0, "$t2")
    a.addiu("$t2", "$t2", 4)
    a.bne("$t2", "$t3", "wipe_loop")
    a.nop()
    a.jr("$t7")
    a.nop()
    assert a.org + a.size() == wipe_va + 24


def _emit_pad_skip(a, p: str, exit_label: str):
    """Bare-metal Pad 1 poll over SIO (01 42 00 00 00; no ACK IRQ, Beetle pre-read included);
    branches to `exit_label` while START or X is held. Labels start with `p`. Clobbers
    $t1 $t3-$t7 $t9; $t0 = 0x1F800000 (I/O page). The pad port is deselected after."""
    a.ori("$t1", "$zero", 0x000D); a.sh("$t1", 0x1048, "$t0")  # JOY_MODE
    a.ori("$t1", "$zero", 0x0088); a.sh("$t1", 0x104E, "$t0")  # JOY_BAUD 250 kHz
    a.ori("$t1", "$zero", 0x0013); a.sh("$t1", 0x104A, "$t0")  # JOY_CTRL select pad 1
    a.ori("$t9", "$zero", 0x0400)
    a.label(p + "sel_wait")
    a.addiu("$t9", "$t9", -1)
    a.bne("$t9", "$zero", p + "sel_wait")
    a.nop()
    a.ori("$t6", "$zero", 0xFF)
    a.ori("$t7", "$zero", 0xFF)
    a.addu("$t5", "$zero", "$zero")
    a.label(p + "byte")
    a.ori("$t4", "$zero", 16)
    a.label(p + "drain")
    a.lhu("$t9", 0x1044, "$t0")
    a.addiu("$t4", "$t4", -1)
    a.andi("$t9", "$t9", 2)
    a.beq("$t9", "$zero", p + "preread")
    a.nop()
    a.lbu("$t9", 0x1040, "$t0")
    a.bne("$t4", "$zero", p + "drain")
    a.nop()
    a.label(p + "preread")
    a.lbu("$t9", 0x1040, "$t0")          # Mednafen/Beetle needs a read before RX
    a.ori("$t1", "$zero", 0x01)
    a.beq("$t5", "$zero", p + "tx_wait_init")
    a.nop()
    a.ori("$t1", "$zero", 0x42)
    a.ori("$t9", "$zero", 1)
    a.beq("$t5", "$t9", p + "tx_wait_init")
    a.nop()
    a.addu("$t1", "$zero", "$zero")
    a.label(p + "tx_wait_init")
    a.ori("$t9", "$zero", 0x0400)
    a.label(p + "tx_wait")
    a.lhu("$t4", 0x1044, "$t0")
    a.addiu("$t9", "$t9", -1)
    a.andi("$t4", "$t4", 1)
    a.bne("$t4", "$zero", p + "tx_send")
    a.nop()
    a.bne("$t9", "$zero", p + "tx_wait")
    a.nop()
    a.label(p + "tx_send")
    a.sw("$t1", 0x1040, "$t0")
    a.ori("$t9", "$zero", 0x1000)
    a.ori("$t3", "$zero", 0xFF)
    a.label(p + "rx_wait")
    a.lhu("$t4", 0x1044, "$t0")
    a.addiu("$t9", "$t9", -1)
    a.andi("$t4", "$t4", 2)
    a.bne("$t4", "$zero", p + "rx_read")
    a.nop()
    a.bne("$t9", "$zero", p + "rx_wait")
    a.nop()
    a.b(p + "rx_store")
    a.nop()
    a.label(p + "rx_read")
    a.lbu("$t3", 0x1040, "$t0")
    a.label(p + "rx_store")
    a.ori("$t9", "$zero", 3)
    a.bne("$t5", "$t9", p + "chk4")
    a.nop()
    a.addu("$t6", "$t3", "$zero")
    a.label(p + "chk4")
    a.ori("$t9", "$zero", 4)
    a.bne("$t5", "$t9", p + "ack_wait_init")
    a.nop()
    a.addu("$t7", "$t3", "$zero")
    a.label(p + "ack_wait_init")
    a.ori("$t9", "$zero", 0x0400)
    a.label(p + "ack_wait")
    a.addiu("$t9", "$t9", -1)
    a.bne("$t9", "$zero", p + "ack_wait")
    a.nop()
    a.addiu("$t5", "$t5", 1)
    a.sltiu("$t9", "$t5", 5)
    a.bne("$t9", "$zero", p + "byte")
    a.nop()
    a.sh("$zero", 0x104A, "$t0")         # deselect pad
    a.andi("$t6", "$t6", 0x08)           # START (active low)
    a.beq("$t6", "$zero", exit_label)
    a.nop()
    a.andi("$t7", "$t7", 0x40)           # X (active low)
    a.beq("$t7", "$zero", exit_label)
    a.nop()



def _emit_fixed_hold(a, hblanks: int, rounds: int):
    """`rounds` x `hblanks` h-blanks on timer 1 (the original card hold)."""
    a.ori("$t8", "$zero", rounds)
    a.label("round")
    a.ori("$t1", "$zero", 0x0100)        # timer 1 mode: source = h-blank (resets count)
    a.sw("$t1", 0x1114, "$t0")
    a.label("hold")
    a.lhu("$t9", 0x1110, "$t0")
    a.nop()
    a.sltiu("$t9", "$t9", hblanks)       # sltiu sign-extends: keep this under 32768
    a.bne("$t9", "$zero", "hold")
    a.nop()
    a.addiu("$t8", "$t8", -1)
    a.bne("$t8", "$zero", "round")
    a.nop()


def _emit_skippable_hold(a, p: str, frames: int, skip_after: int):
    """Hold `frames` frames of LINES_PER_FRAME h-blanks (timer 1 restarted each frame); from
    frame `skip_after` on, poll Pad 1 each frame and jump to `p + "exit"` on START / X
    (the label is placed here, after the hold). Pad port deselected at the end."""
    assert 0 < frames < 0x8000 and 0 <= skip_after < 0x8000
    a.addu("$t8", "$zero", "$zero")
    a.label(p + "frame")
    a.ori("$t1", "$zero", 0x0100)        # timer 1: h-blank clock, reset count
    a.sw("$t1", 0x1114, "$t0")
    a.addiu("$t8", "$t8", 1)
    a.sltiu("$t9", "$t8", skip_after)
    a.bne("$t9", "$zero", p + "wait_line")
    a.nop()
    _emit_pad_skip(a, p, p + "exit")
    a.label(p + "wait_line")
    a.lhu("$t9", 0x1110, "$t0")
    a.nop()
    a.sltiu("$t9", "$t9", LINES_PER_FRAME)
    a.bne("$t9", "$zero", p + "wait_line")
    a.nop()
    a.sltiu("$t9", "$t8", frames)
    a.bne("$t9", "$zero", p + "frame")
    a.nop()
    a.label(p + "exit")
    a.sh("$zero", 0x104A, "$t0")         # pad port deselected


def card_stub(org, next_pc, data_at, data_len, residents=(), hold_s=3.0, rounds=2,
              clear_vram=False, self_wipe=None, wipe_scratch=0x801FF000, skip_after=None) -> bytes:
    """bootcard.stub() / xvsf logo.S: residents = [(src, dst, nbytes)] word copies done first.
    Set clear_vram=True to black-fill VRAM and reset timer 1 before leaving; set
    self_wipe=(start_va, end_va) to zero the stub+bitmap from `wipe_scratch` before jumping.
    skip_after=N: hold frame by frame (round(hold_s * 59.83) frames, `rounds` unused) and
    leave early when Pad 1 holds START or X from frame N on. None: the fixed hold."""
    hblanks = int(hold_s / rounds * HBLANK_HZ)
    assert skip_after is not None or hblanks < 0x8000, "hold too long per round: raise rounds"
    a = _asm()(org)
    for src, dst, n in residents:
        a.lui("$t2", src >> 16)
        a.ori("$t2", "$t2", src & 0xFFFF)
        a.addiu("$t3", "$t2", n)
        a.lui("$t4", dst >> 16)
        a.ori("$t4", "$t4", dst & 0xFFFF)
        a.label(f"copy{dst:x}")
        a.lw("$t5", 0, "$t2")
        a.addiu("$t2", "$t2", 4)
        a.sw("$t5", 0, "$t4")
        a.bne("$t2", "$t3", f"copy{dst:x}")
        a.addiu("$t4", "$t4", 4)
    a.lui("$t0", IO)
    # GP1: reset, 320x240 NTSC 15-bit, display start 0, h/v ranges
    a.sw("$zero", 0x1814, "$t0")
    for hi, lo in ((0x0800, 0x0001), (0x0500, 0x0000), (0x06C6, 0x0260),
                   (0x0704, 0x0010)):
        a.lui("$t1", hi)
        a.ori("$t1", "$t1", lo)
        a.sw("$t1", 0x1814, "$t0")
    a.label("ready")                     # GPUSTAT bit 28: ready for a DMA block
    a.lw("$t9", 0x1814, "$t0")
    a.nop()
    a.srl("$t9", "$t9", 28)
    a.andi("$t9", "$t9", 1)
    a.beq("$t9", "$zero", "ready")
    a.nop()
    # GP0: CPU->VRAM rectangle (0,0) 320x240, no flow control on the pixel words
    a.lui("$t1", 0xA000)
    a.sw("$t1", 0x1810, "$t0")
    a.sw("$zero", 0x1810, "$t0")
    a.lui("$t1", H)
    a.ori("$t1", "$t1", W)
    a.sw("$t1", 0x1810, "$t0")
    a.lui("$t2", data_at >> 16)
    a.ori("$t2", "$t2", data_at & 0xFFFF)
    a.addiu("$t3", "$t2", data_len)
    a.label("byte")
    a.lbu("$t4", 0, "$t2")
    a.nop()
    a.ori("$t5", "$zero", 4)             # four words (eight pixels) per byte
    a.label("word")
    a.andi("$t6", "$t4", 0x80)           # pixel 0 = bit 7: ink -> 0, else white
    a.sltiu("$t6", "$t6", 1)
    a.sll("$t7", "$t6", 15)
    a.subu("$t6", "$t7", "$t6")          # 1 -> 0x7FFF, 0 -> 0
    a.andi("$t7", "$t4", 0x40)           # pixel 1 = bit 6, into the high half
    a.sltiu("$t7", "$t7", 1)
    a.sll("$t8", "$t7", 15)
    a.subu("$t7", "$t8", "$t7")
    a.sll("$t7", "$t7", 16)
    a.or_("$t6", "$t6", "$t7")
    a.sw("$t6", 0x1810, "$t0")
    a.sll("$t4", "$t4", 2)
    a.addiu("$t5", "$t5", -1)
    a.bne("$t5", "$zero", "word")
    a.nop()
    a.addiu("$t2", "$t2", 1)
    a.bne("$t2", "$t3", "byte")
    a.nop()
    # display on, then hold on timer 1 counting h-blanks
    a.lui("$t1", 0x0300)
    a.sw("$t1", 0x1814, "$t0")
    if skip_after is not None:
        _emit_skippable_hold(a, "c1_", round(hold_s * HBLANK_HZ / LINES_PER_FRAME), skip_after)
    else:
        _emit_fixed_hold(a, hblanks, rounds)
    if clear_vram:
        a.label("clr_ready")
        a.lw("$t9", 0x1814, "$t0")
        a.nop()
        a.srl("$t9", "$t9", 28)
        a.andi("$t9", "$t9", 1)
        a.beq("$t9", "$zero", "clr_ready")
        a.nop()
        a.lui("$t1", 0x0200)             # GP0(02): fill black, (0,0) 1008 x 511
        a.sw("$t1", 0x1810, "$t0")
        a.sw("$zero", 0x1810, "$t0")
        a.lui("$t1", 0x01FF)
        a.ori("$t1", "$t1", 0x03F0)
        a.sw("$t1", 0x1810, "$t0")
        a.sw("$zero", 0x1114, "$t0")     # timer 1 mode back to 0
    if self_wipe is not None:
        _emit_self_wipe(a, self_wipe[0], self_wipe[1], next_pc, wipe_scratch)
    else:
        a.j(next_pc)
        a.nop()
    return a.assemble()


# --- 1b. 15-bit disclaimer / fan-patch notice card (xvsf card2patch.py + card2.S) ----

DEFAULT_DISCLAIMER_LINES = (
    "A free fan-made patch. Not affiliated with",
    "or endorsed by the original publisher.",
    "This patch is free. If you paid for it,",
    "you were scammed.",
)
DEFAULT_PANELS = ((2, 52), (54, 104), (106, 156), (164, 214), (216, 266), (268, 318))
DEFAULT_PANEL_GRADS = (((20, 40, 120), (6, 10, 40)),) * 3 + (((130, 20, 15), (40, 5, 5)),) * 3


def rgb_to_bgr15(im) -> bytes:
    """PIL RGB image -> 15-bit LE BGR bytes (320x240 = 153,600 B)."""
    import numpy as np
    a = np.asarray(im.convert("RGB"), dtype=np.uint16) >> 3
    c15 = a[..., 0] | (a[..., 1] << 5) | (a[..., 2] << 10)
    return c15.astype("<u2").tobytes()


def bgr15_to_rgb(raw: bytes, w: int = W, h: int = H):
    """15-bit LE BGR bytes (or uint16 array) -> PIL RGB image."""
    import numpy as np
    from PIL import Image
    img = raw if isinstance(raw, np.ndarray) else np.frombuffer(raw, "<u2").reshape(h, w)
    rgb = np.dstack([(img & 31) << 3, ((img >> 5) & 31) << 3, ((img >> 10) & 31) << 3]).astype(np.uint8)
    return Image.fromarray(rgb, "RGB")


def disclaimer_panels(panels=DEFAULT_PANELS, top: int = 8, bot: int = 106, slant: int = 14):
    """Build slanted quadrilateral polygons [(tl,top),(tr,top),(xr,bot),(xl,bot)] for card 2."""
    out = []
    for k, (xl, xr) in enumerate(panels):
        tl = xl if k == 0 else xl + slant
        tr = xr if k == len(panels) - 1 else xr + slant
        out.append([(tl, top), (tr, top), (xr, bot), (xl, bot)])
    return out


def disclaimer_layer(
    title: str,
    sub: str = "FAN PATCH",
    lines=DEFAULT_DISCLAIMER_LINES,
    url: str = "",
    follow: str | None = None,
    *,
    panels=DEFAULT_PANELS,
    top: int = 8,
    bot: int = 106,
    slant: int = 14,
    title_font=("impact.ttf", 20),
    sub_font=("impact.ttf", 15),
    body_font=("arialbd.ttf", 12),
    url_font=("arialbd.ttf", 13),
    follow_font=("arialbd.ttf", 11),
    bg=(0, 0, 0),
    title_color=(255, 210, 40),
    sub_color=(240, 50, 40),
    body_color=(235, 235, 235),
    url_color=(110, 200, 255),
    follow_color=(255, 210, 40),
    w: int = W,
    h: int = H,
    font_loader=truetype,
) -> bytes:
    """Render the copyright-clean zlib layer (panel map + 15-bit overlay) of an XvSF-style
    fan-patch disclaimer card. Pass panels=() for a clean text-only disclaimer card."""
    import numpy as np
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    pm = Image.new("L", (w, h), 0)
    dp = ImageDraw.Draw(pm)
    bm = Image.new("L", (w, h), 0)
    db = ImageDraw.Draw(bm)

    polys = disclaimer_panels(panels, top=top, bot=bot, slant=slant) if panels else []
    for k, p in enumerate(polys):
        dp.polygon(p, fill=k + 1)
    for p in polys:
        d.line(p + [p[0]], fill=(255, 255, 255), width=2)
        db.line(p + [p[0]], fill=255, width=2)

    def text_c(y, s, font, fill, shadow=True):
        bb = d.textbbox((0, 0), s, font=font)
        x = w // 2 - (bb[2] - bb[0]) // 2 - bb[0]
        if shadow:
            for dx, dy in ((1, 1), (2, 2), (1, 2), (2, 1)):
                d.text((x + dx, y + dy - bb[1]), s, font=font, fill=(0, 0, 0))
        d.text((x, y - bb[1]), s, font=font, fill=fill)
        return bb[3] - bb[1]

    f_title = font_loader(*title_font)
    f_sub = font_loader(*sub_font)
    f_body = font_loader(*body_font)
    f_url = font_loader(*url_font)
    f_follow = font_loader(*follow_font) if follow else None

    tight = bool(follow)
    if polys:
        y = bot + (5 if tight else 7)
    else:
        # Center text block vertically when no portrait panels are drawn
        y = 32
        d.rectangle([24, y - 10, w - 24, y - 8], fill=title_color)
    y += text_c(y, title, f_title, title_color) + (2 if tight else 4)
    if sub:
        y += text_c(y, sub, f_sub, sub_color, shadow=False) + (4 if tight else 8)
    if not polys:
        d.rectangle([24, y - 2, w - 24, y], fill=sub_color)
        y += 10
    for i, s in enumerate(lines):
        gap = (2 if tight else 4) if i != 1 else (5 if tight else 8)
        y += text_c(y, s, f_body, body_color) + gap
    if url:
        y += 3 if tight else 5
        y += text_c(y, url, f_url, url_color)
    if follow and f_follow is not None:
        y += 2
        y += text_c(y, follow, f_follow, follow_color)
    assert y <= h - 10, f"disclaimer text overflowed TV-safe area: y={y} > {h - 10}"

    a = np.asarray(im, dtype=np.uint16) >> 3
    c15 = a[..., 0] | (a[..., 1] << 5) | (a[..., 2] << 10)
    pmap = np.asarray(pm, dtype=np.uint8)
    opaque = (pmap == 0) | (np.asarray(bm) > 0)
    ov = np.where(opaque, c15 | 0x8000, 0).astype("<u2")
    return zlib.compress(pmap.tobytes() + ov.tobytes(), 9)


def _panel_grad(top_rgb, bot_rgb, height: int):
    import numpy as np
    a = np.arange(height, dtype=np.float64)[:, None] / max(height - 1, 1)
    rgb = np.floor(np.array(top_rgb, np.float64)[None] * (1 - a) + np.array(bot_rgb, np.float64)[None] * a)
    c = rgb.astype(np.uint16) >> 3
    return c[:, 0] | (c[:, 1] << 5) | (c[:, 2] << 10)


def compose_disclaimer(
    layer_zlib: bytes,
    portraits=(),
    *,
    panels=DEFAULT_PANELS,
    grads=DEFAULT_PANEL_GRADS,
    top: int = 8,
    bot: int = 106,
    w: int = W,
    h: int = H,
):
    """Compose a disclaimer_layer() with optional build-time portraits into a 15-bit HxW uint16 array.
    Each portrait entry is (col_u16, mask_bool, (anchor_x, anchor_y)) or None (gradient only)."""
    import numpy as np
    raw = zlib.decompress(layer_zlib)
    assert len(raw) == w * h * 3
    pmap = np.frombuffer(raw[:w * h], np.uint8).reshape(h, w)
    ov = np.frombuffer(raw[w * h:], "<u2").reshape(h, w)
    img = np.zeros((h, w), np.uint16)
    for k, (xl, xr) in enumerate(panels):
        sel = pmap == (k + 1)
        if not np.any(sel):
            continue
        g = grads[k % len(grads)]
        pan = np.repeat(_panel_grad(*g, bot - top + 1)[:, None], w, 1)
        full = np.zeros((h, w), np.uint16)
        full[top:bot + 1] = pan
        if k < len(portraits) and portraits[k] is not None:
            col, op, (ax, ay) = portraits[k]
            ox = (xl + xr) // 2 + 7 - ax
            oy = top + 42 - ay
            y0, x0 = max(oy, 0), max(ox, 0)
            y1, x1 = min(oy + col.shape[0], h), min(ox + col.shape[1], w)
            if y1 > y0 and x1 > x0:
                sub = (slice(y0 - oy, y1 - oy), slice(x0 - ox, x1 - ox))
                reg = full[y0:y1, x0:x1]
                m = op[sub]
                reg[m] = col[sub][m] & 0x7FFF
        img[sel] = full[sel]
    o = (ov & 0x8000) != 0
    img[o] = ov[o] & 0x7FFF
    return img


def disclaimer_image(title: str, sub: str = "FAN PATCH", lines=DEFAULT_DISCLAIMER_LINES,
                     url: str = "", follow: str | None = None, portraits=(), **kw):
    """Convenience: render + compose a disclaimer card -> PIL RGB image."""
    if not portraits and "panels" not in kw:
        kw["panels"] = ()
    lay = disclaimer_layer(title, sub, lines, url, follow, **kw)
    panels = kw.get("panels", DEFAULT_PANELS)
    arr = compose_disclaimer(lay, portraits, panels=panels,
                             top=kw.get("top", 8), bot=kw.get("bot", 106),
                             w=kw.get("w", W), h=kw.get("h", H))
    return bgr15_to_rgb(arr, kw.get("w", W), kw.get("h", H))


def card15_stub(
    org: int,
    next_pc: int,
    img_at: int,
    img_len: int = W * H * 2,
    hold_frames: int = 270,
    skip_after: int = 60,
    lines: int = LINES_PER_FRAME,
    clear_vram: bool = True,
    self_wipe=None,
    wipe_scratch: int = 0x801FF000,
    init_gpu: bool = False,
) -> bytes:
    """Bare-metal 15-bit 320x240 boot card stub (port of xvsf tools/logo/card2.S).
    Uploads `img_at..img_at+img_len` to VRAM (0, 256) while (0, 0) is black, switches
    display start to (0, 256), holds `hold_frames` frames with bare-metal Pad 1 SIO
    skip on START / X from frame `skip_after` onwards, then resets GPU/timer/SIO and
    optionally self-wipes `self_wipe=(start_va, end_va)` before jumping to `next_pc`."""
    assert img_len % 4 == 0
    a = _asm()(org)
    a.lui("$t0", IO)
    if init_gpu:
        a.sw("$zero", 0x1814, "$t0")
        for hi, lo in ((0x0800, 0x0001), (0x0500, 0x0000), (0x06C6, 0x0260), (0x0704, 0x0010)):
            a.lui("$t1", hi)
            a.ori("$t1", "$t1", lo)
            a.sw("$t1", 0x1814, "$t0")
    # Wait for GPUSTAT bits 26 + 28 (idle + ready; any prior VRAM fill finished)
    a.lui("$t1", 0x1400)
    a.label("c2_idle")
    a.lw("$t9", 0x1814, "$t0")
    a.nop()
    a.and_("$t9", "$t9", "$t1")
    a.bne("$t9", "$t1", "c2_idle")
    a.nop()
    # GP0(A0): CPU -> VRAM (0, 256) 320 x 240
    a.lui("$t1", 0xA000)
    a.sw("$t1", 0x1810, "$t0")
    a.lui("$t1", 256)
    a.sw("$t1", 0x1810, "$t0")
    a.lui("$t1", H)
    a.ori("$t1", "$t1", W)
    a.sw("$t1", 0x1810, "$t0")
    _li(a, "$t2", img_at)
    _li(a, "$t3", img_at + img_len)
    a.label("c2_up")
    a.lw("$t4", 0, "$t2")
    a.addiu("$t2", "$t2", 4)
    a.nop(); a.nop(); a.nop(); a.nop()
    a.sw("$t4", 0x1810, "$t0")
    a.bne("$t2", "$t3", "c2_up")
    a.nop()
    # Wait ready, flip display start to (0, 256) and ensure display on
    a.label("c2_up_done")
    a.lw("$t9", 0x1814, "$t0")
    a.nop()
    a.srl("$t9", "$t9", 28)
    a.andi("$t9", "$t9", 1)
    a.beq("$t9", "$zero", "c2_up_done")
    a.nop()
    a.lui("$t1", 0x0504)                 # GP1(05): display start (0, 256)
    a.sw("$t1", 0x1814, "$t0")
    a.lui("$t1", 0x0300)                 # GP1(03): display on
    a.sw("$t1", 0x1814, "$t0")

    # Frame hold loop with Pad 1 SIO polling (START or X skips from frame `skip_after`)
    a.addu("$t8", "$zero", "$zero")
    a.label("c2_frame")
    a.ori("$t1", "$zero", 0x0100)        # timer 1: h-blank clock, reset count
    a.sw("$t1", 0x1114, "$t0")
    a.addiu("$t8", "$t8", 1)
    a.sltiu("$t9", "$t8", skip_after)
    a.bne("$t9", "$zero", "c2_wait_line")
    a.nop()
    _emit_pad_skip(a, "c2_", "c2_exit")

    a.label("c2_wait_line")
    a.lhu("$t9", 0x1110, "$t0")
    a.nop()
    a.sltiu("$t9", "$t9", lines)
    a.bne("$t9", "$zero", "c2_wait_line")
    a.nop()
    a.sltiu("$t9", "$t8", hold_frames)
    a.bne("$t9", "$zero", "c2_frame")
    a.nop()

    a.label("c2_exit")
    if clear_vram:
        a.lui("$t1", 0x1400)
        a.label("c2_clr_idle")
        a.lw("$t9", 0x1814, "$t0")
        a.nop()
        a.and_("$t9", "$t9", "$t1")
        a.bne("$t9", "$t1", "c2_clr_idle")
        a.nop()
        a.lui("$t1", 0x0200)             # GP0(02): fill black (0,0) 1008 x 511
        a.sw("$t1", 0x1810, "$t0")
        a.sw("$zero", 0x1810, "$t0")
        a.lui("$t1", 0x01FF)
        a.ori("$t1", "$t1", 0x03F0)
        a.sw("$t1", 0x1810, "$t0")
        a.lui("$t1", 0x0500)             # GP1(05): display start (0, 0)
        a.sw("$t1", 0x1814, "$t0")
    a.sw("$zero", 0x1114, "$t0")         # timer 1 mode back to 0
    a.sh("$zero", 0x104A, "$t0")         # pad port deselected
    if self_wipe is not None:
        _emit_self_wipe(a, self_wipe[0], self_wipe[1], next_pc, wipe_scratch)
    else:
        a.j(next_pc)
        a.nop()
    return a.assemble()


def install_cards(
    exe: bytes,
    card1_bits: bytes | None,
    card2_bgr15: bytes | None,
    at: int,
    *,
    hold1_s: float = 2.6,
    rounds1: int = 2,
    hold2_frames: int = 270,
    skip2_after: int = 60,
    expect_pc: int | None = None,
    self_wipe: bool = True,
    skip1_after: int | None = 30,
):
    """Install Card 1 (1-bpp) and/or Card 2 (15-bit skippable disclaimer) into a zero-filled
    region of an existing PS-EXE starting at RAM address `at` (no file growth; self-wipes back
    to zeros before jumping to the original entry). Returns (new_exe_bytes, info_dict).
    START / X skips Card 1 from frame `skip1_after` (None: fixed hold) and Card 2 from frame
    `skip2_after` of its own."""
    e = psexe.PsExe.parse(exe)
    if expect_pc is not None:
        assert e.pc0 == expect_pc, f"entry {e.pc0:#x} != expected {expect_pc:#x}"
    orig_pc = e.pc0
    cur = at
    patches: list[tuple[int, bytes]] = []
    info: dict = {"orig_pc": orig_pc, "entry": at}

    c2_entry = orig_pc
    c2_block = None
    if card2_bgr15 is not None:
        assert len(card2_bgr15) == W * H * 2
        img_at = cur
        stub2_at = img_at + len(card2_bgr15)
        # Assemble once to measure exact end for self-wipe
        probe = card15_stub(stub2_at, orig_pc, img_at, len(card2_bgr15), hold2_frames, skip2_after,
                            clear_vram=True, self_wipe=(img_at, stub2_at + 4) if self_wipe else None,
                            init_gpu=(card1_bits is None))
        end2 = stub2_at + len(probe)
        stub2 = card15_stub(stub2_at, orig_pc, img_at, len(card2_bgr15), hold2_frames, skip2_after,
                            clear_vram=True, self_wipe=(img_at, end2) if self_wipe else None,
                            init_gpu=(card1_bits is None))
        assert len(stub2) == len(probe)
        c2_block = (img_at, card2_bgr15 + stub2)
        c2_entry = stub2_at
        cur = end2
        info["card2"] = {"img_at": img_at, "stub_at": stub2_at, "end": end2}

    if card1_bits is not None:
        bits = card1_bits + b"\0" * (-len(card1_bits) % 4)
        c1_at = cur
        probe1 = card_stub(c1_at, c2_entry, c1_at + 0x200, len(bits), hold_s=hold1_s, rounds=rounds1, skip_after=skip1_after,
                           clear_vram=True, self_wipe=(c1_at, c1_at + 0x200 + len(bits)) if self_wipe else None)
        data1_at = c1_at + len(probe1)
        end1 = data1_at + len(bits)
        stub1 = card_stub(c1_at, c2_entry, data1_at, len(bits), hold_s=hold1_s, rounds=rounds1, skip_after=skip1_after,
                          clear_vram=True, self_wipe=(c1_at, end1) if self_wipe else None)
        assert len(stub1) == len(probe1)
        patches.append((c1_at, stub1 + bits))
        info["entry"] = c1_at
        info["card1"] = {"stub_at": c1_at, "bits_at": data1_at, "end": end1}
        cur = end1
    else:
        info["entry"] = c2_entry

    if c2_block is not None:
        patches.insert(0, c2_block)

    buf = bytearray(e.text)
    for va, blob in patches:
        o = va - e.t_addr
        assert 0 <= o and o + len(blob) <= len(buf), f"card range {va:#x}..{va+len(blob):#x} outside EXE text"
        assert not any(buf[o:o + len(blob)]), f"EXE region {va:#x}..{va+len(blob):#x} is not zero"
        buf[o:o + len(blob)] = blob
    e.text = bytes(buf)
    e.pc0 = info["entry"]
    info["end"] = cur
    return e.build(), info


def install(exe: bytes, bits: bytes, residents=(), splash=None, hold_s=3.0, rounds=2,
            stub_space=0x200, expect_pc=None):
    """bootcard.apply() on bytes. residents = [(payload bytes, dst addr)];
    splash = callable(at, orig_pc) -> bytes of a player placed after them that ends
    by jumping to orig_pc (else the card jumps straight to the game).
    Returns (new exe, info dict)."""
    e = psexe.PsExe.parse(exe)
    assert len(exe) == psexe.HDR + e.t_size, "exec already grown?"
    if expect_pc is not None:
        assert e.pc0 == expect_pc, f"entry {e.pc0:#x} is not the original - applied twice?"
    org, pc = e.end, e.pc0
    bits = bits + b"\0" * (-len(bits) % 4)
    res_blob, res_list = b"", []
    at = org + stub_space + len(bits)
    for data, dst in residents:
        data = data + b"\0" * (-len(data) % 4)
        res_list.append((at + len(res_blob), dst, len(data)))
        res_blob += data
    splash_at = at + len(res_blob)
    tail_splash = splash(splash_at, pc) if splash else b""
    code = card_stub(org, splash_at if splash else pc, org + stub_space, len(bits), res_list, hold_s, rounds)
    assert len(code) <= stub_space, f"stub {len(code)} B > {stub_space}"
    tail = code + b"\0" * (stub_space - len(code)) + bits + res_blob + tail_splash
    tail += b"\0" * (-len(tail) % 2048)
    e.grow(tail, 0)
    e.pc0 = org
    return e.build(), {"org": org, "orig_pc": pc, "stub": len(code), "card": len(bits),
                       "residents": res_list, "splash_at": splash_at if splash else None,
                       "tail": len(e.text) - (org - e.t_addr)}


# --- 2. atlas helpers ---------------------------------------------------------------------

def bgr15(c) -> int:
    """(r, g, b) -> 15-bit BGR; None -> 0 (transparent); black -> 0x8000 (opaque black)."""
    if c is None:
        return 0
    r, g, b = (int(v) >> 3 for v in c)
    v = r | g << 5 | b << 10
    return v if v else 0x8000


def pack_shelves(items, width=256):
    """Shelf-pack [(name, h, w)] into a page `width` texels wide -> ({name: (u, v)}, height)."""
    at, x, y, shelf = {}, 0, 0, 0
    for name, h, w in sorted(items, key=lambda t: -t[1]):
        if x + w > width:
            x, y, shelf = 0, y + shelf, 0
        at[name] = (x, y)
        x += w + (w & 1)
        shelf = max(shelf, h)
    return at, y + shelf


def vram_8bpp(page):
    """(h, w) uint8 index page -> (h, w/2) halfwords."""
    import numpy as np
    return page[:, 0::2].astype(np.uint16) | page[:, 1::2].astype(np.uint16) << 8


def vram_4bpp(page):
    import numpy as np
    return (page[:, 0::4].astype(np.uint16) | page[:, 1::4].astype(np.uint16) << 4
            | page[:, 2::4].astype(np.uint16) << 8 | page[:, 3::4].astype(np.uint16) << 12)


def clut_row(colours):
    import numpy as np
    return np.array([[bgr15(x) for x in colours]], np.uint16)


def sprite_entry(page_x, bpp, clut_x, clut_y, u, v, w, h, dither=False) -> bytes:
    """12-byte sprite: E1 texpage word (draw to display area on), clut<<16|v<<8|u, h<<16|w."""
    tp = page_x // 64 | {4: 0, 8: 1, 15: 2, 16: 2}[bpp] << 7
    clut = clut_y << 6 | clut_x >> 4
    return struct.pack("<III", 0xE1000000 | 1 << 10 | (1 << 9 if dither else 0) | tp,
                       clut << 16 | v << 8 | u, h << 16 | w)


# --- 2a. one-scene player (Snatcher bootsplash) ---------------------------------------------

def _gp0_ready(a, lab, reg="$t0", bit=26):
    a.label(lab)                         # GPUSTAT bit 26: ready for a command word
    a.lw("$t9", 0x1814, reg)
    a.nop()
    a.srl("$t9", "$t9", bit)
    a.andi("$t9", "$t9", 1)
    a.beq("$t9", "$zero", lab)
    a.nop()


def _li(a, reg, v):
    a.lui(reg, v >> 16 & 0xFFFF)
    a.ori(reg, reg, v & 0xFFFF)


def simple_player(org, orig_pc, uploads_at, n_uploads, sprites_at, timeline_at,
                  bg_fill=0x02FFFFFF, w=W, h=H, skip_after=None):
    """bootsplash.stub(): returns the Asm (assemble() / size()). Starts drawing into buffer 1
    (a card left in buffer 0 stays up), restores timer 1 and jumps to orig_pc at the end.
    skip_after=N: from the N-th shown frame on, START / X on Pad 1 ends the animation
    (frame count in $s0). None: plays to the end."""
    a = _asm()(org)
    a.lui("$t0", IO)
    _li(a, "$a0", uploads_at)
    a.ori("$a1", "$zero", n_uploads)
    a.label("up")
    a.label("up_ready")                  # GPUSTAT bit 28: ready for a DMA block
    a.lw("$t9", 0x1814, "$t0")
    a.nop()
    a.srl("$t9", "$t9", 28)
    a.andi("$t9", "$t9", 1)
    a.beq("$t9", "$zero", "up_ready")
    a.nop()
    a.lui("$t1", 0xA000)
    a.sw("$t1", 0x1810, "$t0")
    a.lw("$t1", 0, "$a0")
    a.nop()
    a.sw("$t1", 0x1810, "$t0")
    a.lw("$t1", 4, "$a0")
    a.nop()
    a.sw("$t1", 0x1810, "$t0")
    a.lw("$t2", 8, "$a0")
    a.lw("$t3", 12, "$a0")
    a.nop()
    a.label("up_word")
    a.lw("$t1", 0, "$t2")
    a.addiu("$t2", "$t2", 4)
    a.sw("$t1", 0x1810, "$t0")
    a.addiu("$t3", "$t3", -1)
    a.bne("$t3", "$zero", "up_word")
    a.nop()
    a.addiu("$a1", "$a1", -1)
    a.bne("$a1", "$zero", "up")
    a.addiu("$a0", "$a0", 16)
    a.ori("$t1", "$zero", 0x0100)        # timer 1: h-blanks, free-running
    a.sw("$t1", 0x1114, "$t0")
    _li(a, "$a0", timeline_at)
    _li(a, "$a2", sprites_at)
    a.ori("$a1", "$zero", 1)
    if skip_after is not None:
        assert 0 <= skip_after < 0x8000
        a.addu("$s0", "$zero", "$zero")
    a.label("frame")
    a.lw("$v0", 0, "$a0")
    a.addiu("$t1", "$zero", -1)
    a.beq("$v0", "$t1", "done")
    a.addiu("$a0", "$a0", 4)
    a.srl("$a3", "$v0", 16)              # repeat
    a.andi("$v1", "$v0", 0xFFFF)         # entries
    a.label("rep")
    a.sll("$t4", "$a1", 8)               # buffer y
    _gp0_ready(a, "r_e3")
    a.sll("$t1", "$t4", 10)
    a.lui("$t2", 0xE300)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1810, "$t0")           # draw area top-left
    a.addiu("$t1", "$t4", h - 1)
    a.sll("$t1", "$t1", 10)
    a.ori("$t1", "$t1", w - 1)
    a.lui("$t2", 0xE400)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1810, "$t0")           # bottom-right
    a.sll("$t1", "$t4", 11)
    a.lui("$t2", 0xE500)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1810, "$t0")           # offset
    _gp0_ready(a, "r_fill")
    _li(a, "$t1", bg_fill)
    a.sw("$t1", 0x1810, "$t0")
    a.sll("$t1", "$t4", 16)
    a.sw("$t1", 0x1810, "$t0")
    _li(a, "$t1", h << 16 | w)
    a.sw("$t1", 0x1810, "$t0")
    a.or_("$t5", "$a0", "$zero")         # entry cursor
    a.or_("$t6", "$v1", "$zero")
    a.label("ent")
    a.beq("$t6", "$zero", "ents_done")
    a.nop()
    a.lw("$t7", 0, "$t5")
    a.addiu("$t5", "$t5", 4)
    a.addiu("$t6", "$t6", -1)
    a.srl("$t8", "$t7", 24)              # id
    a.ori("$t1", "$zero", FADE_ID)
    a.beq("$t8", "$t1", "fade")
    a.sll("$t1", "$t8", 3)               # id * 12
    a.sll("$t2", "$t8", 2)
    a.addu("$t1", "$t1", "$t2")
    a.addu("$t1", "$t1", "$a2")
    _gp0_ready(a, "r_tp")
    a.lw("$t2", 0, "$t1")
    a.nop()
    a.sw("$t2", 0x1810, "$t0")           # E1 texpage
    _gp0_ready(a, "r_spr")
    a.lui("$t2", 0x6500)                 # textured rectangle, raw texture
    a.sw("$t2", 0x1810, "$t0")
    a.lui("$t2", 0x00FF)
    a.ori("$t2", "$t2", 0xFFFF)
    a.and_("$t2", "$t7", "$t2")          # y<<16 | x
    a.sw("$t2", 0x1810, "$t0")
    a.lw("$t2", 4, "$t1")
    a.nop()
    a.sw("$t2", 0x1810, "$t0")           # clut, v, u
    a.lw("$t2", 8, "$t1")
    a.nop()
    a.sw("$t2", 0x1810, "$t0")           # h, w
    a.b("ent")
    a.nop()
    a.label("fade")                      # subtract x from every channel
    _gp0_ready(a, "r_ftp")
    _li(a, "$t2", 0xE1000000 | 1 << 10 | 2 << 5)
    a.sw("$t2", 0x1810, "$t0")
    _gp0_ready(a, "r_frect")
    a.andi("$t2", "$t7", 0xFF)
    a.sll("$t1", "$t2", 8)
    a.or_("$t2", "$t2", "$t1")
    a.sll("$t1", "$t1", 8)
    a.or_("$t2", "$t2", "$t1")
    a.lui("$t1", 0x6200)                 # monochrome rectangle, semi-transparent
    a.or_("$t2", "$t2", "$t1")
    a.sw("$t2", 0x1810, "$t0")
    a.sw("$zero", 0x1810, "$t0")
    _li(a, "$t2", h << 16 | w)
    a.sw("$t2", 0x1810, "$t0")
    a.b("ent")
    a.nop()
    a.label("ents_done")
    a.label("vb")                        # LINES_PER_FRAME h-blanks, overshoot carried
    a.lhu("$t3", 0x1110, "$t0")
    a.nop()
    a.sltiu("$t1", "$t3", LINES_PER_FRAME)
    a.bne("$t1", "$zero", "vb")
    a.nop()
    a.addiu("$t3", "$t3", -LINES_PER_FRAME)
    a.sw("$t3", 0x1110, "$t0")
    a.sll("$t1", "$t4", 10)              # GP1 05: display start (0, buffer y)
    a.lui("$t2", 0x0500)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1814, "$t0")
    if skip_after is not None:
        a.addiu("$s0", "$s0", 1)
        a.sltiu("$t9", "$s0", skip_after)
        a.bne("$t9", "$zero", "sp_shown")
        a.nop()
        _emit_pad_skip(a, "sp_", "done")
        a.label("sp_shown")
    a.xori("$a1", "$a1", 1)
    a.addiu("$a3", "$a3", -1)
    a.bne("$a3", "$zero", "rep")
    a.nop()
    a.sll("$t1", "$v1", 2)
    a.b("frame")
    a.addu("$a0", "$a0", "$t1")
    a.label("done")
    a.ori("$t1", "$zero", 0x0100)        # timer 1 as the card leaves it
    a.sw("$t1", 0x1114, "$t0")
    a.j(orig_pc)
    a.nop()
    return a


def encode_simple(ids: dict, frames) -> bytes:
    """frames = [(entries, fade)], entries = [(sprite name, x, y)]; equal consecutive
    frames become one header with a repeat count. -> timeline bytes."""
    out, prev, rep = bytearray(), None, 0

    def flush():
        if prev is None:
            return
        ents, fade = prev
        words = [(ids[n] << 24 | (y & 0xFF) << 16 | (x & 0xFFFF)) for n, x, y in ents]
        if fade:
            words.append(FADE_ID << 24 | fade)
        out.extend(struct.pack("<I", len(words) | rep << 16))
        out.extend(struct.pack(f"<{len(words)}I", *words))

    for fr in frames:
        if fr == prev and rep < 0xFFFF:
            rep += 1
        else:
            flush()
            prev, rep = fr, 1
    flush()
    return bytes(out + struct.pack("<I", 0xFFFFFFFF))


# --- 2b. multi-scene player (re2tools) --------------------------------------------------------

def scene_player(org, readpad, uploads_at, n_uploads, sprites_at, timeline_at, io="$s3", w=W, h=H,
                 gp1_init=(0x00000000, 0x03000001, 0x08000001, 0x06C60260, 0x07040010, 0x05000000)):
    """re2tools splash.player(): a subroutine (jal; returns, display off). Needs `io` =
    0x1F800000 (also what readpad expects); readpad() -> $v0 = buttons held. Clobbers
    t*, v*, a*, s0-s2, s4-s7. Returns the Asm."""
    a = _asm()(org)
    n = [0]

    def ready(bit=26):
        n[0] += 1
        lab = f"rdy{n[0]}"
        a.label(lab)
        a.lw("$t9", 0x1814, io)
        a.nop()
        a.srl("$t9", "$t9", bit)
        a.andi("$t9", "$t9", 1)
        a.beq("$t9", "$zero", lab)
        a.nop()

    a.addiu("$sp", "$sp", -16)
    a.sw("$ra", 0, "$sp")
    for v in gp1_init:                   # GPU: reset, display off, 320x240 NTSC 15-bit
        _li(a, "$t1", v)
        a.sw("$t1", 0x1814, io)
    _li(a, "$a0", uploads_at)
    a.ori("$a1", "$zero", n_uploads)
    a.label("up")
    ready(28)
    a.lui("$t1", 0xA000)
    a.sw("$t1", 0x1810, io)
    a.lw("$t1", 0, "$a0")
    a.nop()
    a.sw("$t1", 0x1810, io)
    a.lw("$t1", 4, "$a0")
    a.nop()
    a.sw("$t1", 0x1810, io)
    a.lw("$t2", 8, "$a0")
    a.lw("$t3", 12, "$a0")
    a.nop()
    a.label("up_word")
    a.lw("$t1", 0, "$t2")
    a.addiu("$t2", "$t2", 4)
    a.sw("$t1", 0x1810, io)
    a.addiu("$t3", "$t3", -1)
    a.bne("$t3", "$zero", "up_word")
    a.nop()
    a.addiu("$a1", "$a1", -1)
    a.bne("$a1", "$zero", "up")
    a.addiu("$a0", "$a0", 16)
    a.ori("$t1", "$zero", 0x0100)
    a.sw("$t1", 0x1114, io)
    _li(a, "$s4", timeline_at)
    _li(a, "$s5", sprites_at)
    a.ori("$s6", "$zero", 1)             # draw buffer
    a.addiu("$s1", "$zero", -1)          # pad: "all held" until a real read
    a.lui("$s2", 0x0200)                 # background fill word
    a.label("frame")
    a.lw("$v0", 0, "$s4")
    a.addiu("$t1", "$zero", -1)
    a.beq("$v0", "$t1", "done")
    a.addiu("$t1", "$zero", -2)
    a.bne("$v0", "$t1", "normal")
    a.nop()
    a.lw("$s2", 4, "$s4")                # scene: background
    a.b("frame")
    a.addiu("$s4", "$s4", 8)
    a.label("normal")
    a.srl("$s7", "$v0", 16)
    a.andi("$s0", "$v0", 0xFFFF)
    a.label("rep")
    a.sll("$t4", "$s6", 8)
    ready()
    a.sll("$t1", "$t4", 10)
    a.lui("$t2", 0xE300)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1810, io)
    a.addiu("$t1", "$t4", h - 1)
    a.sll("$t1", "$t1", 10)
    a.ori("$t1", "$t1", w - 1)
    a.lui("$t2", 0xE400)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1810, io)
    a.sll("$t1", "$t4", 11)
    a.lui("$t2", 0xE500)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1810, io)
    ready()
    a.sw("$s2", 0x1810, io)
    a.sll("$t1", "$t4", 16)
    a.sw("$t1", 0x1810, io)
    _li(a, "$t1", h << 16 | w)
    a.sw("$t1", 0x1810, io)
    a.addiu("$t5", "$s4", 4)
    a.or_("$t6", "$s0", "$zero")
    a.label("ent")
    a.beq("$t6", "$zero", "ents_done")
    a.nop()
    a.lw("$t7", 0, "$t5")
    a.lw("$t8", 4, "$t5")                # colour
    a.addiu("$t5", "$t5", 8)
    a.addiu("$t6", "$t6", -1)
    a.srl("$t3", "$t7", 24)
    a.ori("$t1", "$zero", FADE_ID)
    a.beq("$t3", "$t1", "fade")
    a.sll("$t1", "$t3", 3)
    a.sll("$t2", "$t3", 2)
    a.addu("$t1", "$t1", "$t2")
    a.addu("$t1", "$t1", "$s5")
    ready()
    a.lw("$t2", 0, "$t1")
    a.nop()
    a.sw("$t2", 0x1810, io)
    ready()
    a.lui("$t2", 0x6400)                 # textured rectangle, modulated by the colour
    a.or_("$t2", "$t2", "$t8")
    a.sw("$t2", 0x1810, io)
    a.lui("$t2", 0x00FF)
    a.ori("$t2", "$t2", 0xFFFF)
    a.and_("$t2", "$t7", "$t2")
    a.sw("$t2", 0x1810, io)
    a.lw("$t2", 4, "$t1")
    a.nop()
    a.sw("$t2", 0x1810, io)
    a.lw("$t2", 8, "$t1")
    a.nop()
    a.sw("$t2", 0x1810, io)
    a.b("ent")
    a.nop()
    a.label("fade")
    ready()
    _li(a, "$t2", 0xE1000000 | 1 << 10 | 2 << 5)
    a.sw("$t2", 0x1810, io)
    ready()
    a.andi("$t2", "$t8", 0xFF)
    a.sll("$t1", "$t2", 8)
    a.or_("$t2", "$t2", "$t1")
    a.sll("$t1", "$t1", 8)
    a.or_("$t2", "$t2", "$t1")
    a.lui("$t1", 0x6200)
    a.or_("$t2", "$t2", "$t1")
    a.sw("$t2", 0x1810, io)
    a.sw("$zero", 0x1810, io)
    _li(a, "$t2", h << 16 | w)
    a.sw("$t2", 0x1810, io)
    a.b("ent")
    a.nop()
    a.label("ents_done")
    a.label("vb")
    a.lhu("$t3", 0x1110, io)
    a.nop()
    a.sltiu("$t1", "$t3", LINES_PER_FRAME)
    a.bne("$t1", "$zero", "vb")
    a.nop()
    a.addiu("$t3", "$t3", -LINES_PER_FRAME)
    a.sw("$t3", 0x1110, io)
    a.sll("$t1", "$s6", 18)              # GP1 05: display start (0, 256 * buffer)
    a.lui("$t2", 0x0500)
    a.or_("$t1", "$t1", "$t2")
    a.sw("$t1", 0x1814, io)
    a.lui("$t1", 0x0300)                 # display on
    a.sw("$t1", 0x1814, io)
    a.xori("$s6", "$s6", 1)
    a.jal(readpad)                       # a newly pressed button skips the scene
    a.nop()
    a.xori("$t1", "$s1", 0xFFFF)
    a.and_("$t1", "$t1", "$v0")
    a.bne("$t1", "$zero", "skip")
    a.addu("$s1", "$v0", "$zero")
    a.addiu("$s7", "$s7", -1)
    a.bne("$s7", "$zero", "rep")
    a.nop()
    a.sll("$t1", "$s0", 3)
    a.addiu("$t1", "$t1", 4)
    a.b("frame")
    a.addu("$s4", "$s4", "$t1")
    a.label("skip")
    a.lw("$v0", 0, "$s4")
    a.addiu("$t1", "$zero", -1)
    a.beq("$v0", "$t1", "done")
    a.addiu("$t1", "$zero", -2)
    a.beq("$v0", "$t1", "frame")
    a.andi("$t1", "$v0", 0xFFFF)
    a.sll("$t1", "$t1", 3)
    a.addiu("$t1", "$t1", 4)
    a.b("skip")
    a.addu("$s4", "$s4", "$t1")
    a.label("done")
    a.lui("$t1", 0x0300)                 # display off
    a.ori("$t1", "$t1", 1)
    a.sw("$t1", 0x1814, io)
    a.lw("$ra", 0, "$sp")
    a.nop()
    a.jr("$ra")
    a.addiu("$sp", "$sp", 16)
    return a


def encode_scenes(ids: dict, scenes) -> bytes:
    """scenes = [(bg GP0(02) fill word, [(entries, fade)])], entries = [(name, x, y, colour)]."""
    out = bytearray()
    for bg, frames in scenes:
        out += struct.pack("<II", 0xFFFFFFFE, bg)
        prev, rep = None, 0

        def flush():
            if prev is None:
                return
            ents, fade = prev
            words = []
            for n, x, y, col in ents:
                words += [ids[n] << 24 | (y & 0xFF) << 16 | (x & 0xFFFF), col]
            if fade:
                words += [FADE_ID << 24, fade]
            out.extend(struct.pack("<I", len(words) // 2 | rep << 16))
            out.extend(struct.pack(f"<{len(words)}I", *words))
        for fr in frames:
            if fr == prev and rep < 0xFFFF:
                rep += 1
            else:
                flush()
                prev, rep = fr, 1
        flush()
    return bytes(out + struct.pack("<I", 0xFFFFFFFF))


# --- tail layout ------------------------------------------------------------------------------

def layout_tail(make_player, org, uploads, sprite_table: bytes, timeline: bytes) -> bytes:
    """make_player(uploads_at, n_uploads, sprites_at, timeline_at) -> Asm, placed at org.
    uploads = [(x, y, halfword array (h, w))]. Lays out code, the {xy, wh, src, nwords}
    upload table, sprites, timeline and pixels; returns the word-aligned block."""
    size = make_player(0, len(uploads), 0, 0).size()
    tab_at = org + size
    spr_at = tab_at + 16 * len(uploads)
    tl_at = spr_at + len(sprite_table)
    pix_at = tl_at + len(timeline)
    table, pix = bytearray(), bytearray()
    for x, y, hw in uploads:
        hh, ww = hw.shape
        raw = hw.astype("<u2").tobytes()
        assert len(raw) % 4 == 0, f"upload at ({x},{y}) {ww}x{hh} is an odd number of pixels"
        table += struct.pack("<IIII", y << 16 | x, hh << 16 | ww, pix_at + len(pix), len(raw) // 4)
        pix += raw
    code = make_player(tab_at, len(uploads), spr_at, tl_at).assemble()
    out = code + table + sprite_table + timeline + pix
    return out + b"\0" * (-len(out) % 4)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bootsplash", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("card-preview")
    p.add_argument("out")
    p.add_argument("title", nargs="?", default="", help="omit for the pepasoft logo card")
    p.add_argument("sub", nargs="?", default="")
    p = sub.add_parser("disclaimer-preview")
    p.add_argument("out")
    p.add_argument("title")
    p.add_argument("sub", nargs="?", default="FAN PATCH")
    p.add_argument("--url", default="")
    p.add_argument("--follow", default=None)
    p.add_argument("--line", action="append", default=None, help="override body lines (repeatable)")
    p.add_argument("--panels", action="store_true", help="draw empty slanted top portrait panels")
    p = sub.add_parser("install")
    p.add_argument("exe")
    p.add_argument("out")
    p.add_argument("title", nargs="?", default="", help="omit for the pepasoft logo card")
    p.add_argument("sub", nargs="?", default="")
    p.add_argument("--hold", type=float, default=3.0)
    p.add_argument("--rounds", type=int, default=2)
    a = ap.parse_args(argv)
    if a.cmd == "disclaimer-preview":
        lines = tuple(a.line) if a.line else DEFAULT_DISCLAIMER_LINES
        kw = {"panels": DEFAULT_PANELS} if a.panels else {"panels": ()}
        disclaimer_image(a.title, a.sub, lines, url=a.url, follow=a.follow, **kw).save(a.out)
        print(a.out)
        return 0
    im = card_image(a.title, a.sub)
    if a.cmd == "card-preview":
        bits_image(card_bits(im)).save(a.out)
        print(a.out)
        return 0
    new, info = install(open(a.exe, "rb").read(), card_bits(im), hold_s=a.hold, rounds=a.rounds)
    open(a.out, "wb").write(new)
    print(f"entry {info['orig_pc']:#x} -> {info['org']:#x}, tail {info['tail']} B (stub {info['stub']} B, "
          f"card {info['card']} B); the exe is now {len(new) // 2048} sectors - relocate it on the disc "
          "if it no longer fits its extent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
