"""Card 1, the pepasoft logo boot card:  python tools/mktagdisc.py NAME --logo      (also tools/mkap8disc.py ... --logo)

Off by default, so the reference images stay reproducible.  Same card and same method as the user's other PS1
hacks (pepa-tools: pepa.gfx.splash.logo, pepa.systems.ps1.bootsplash): the card is drawn by a bare-metal stub that
runs at the executable's entry point - after the BIOS license screen, before any game code - and then jumps on
(to card 2, tools/card2patch.py, which jumps to the original entry).

Why this way and not a separate boot EXE behind SYSTEM.CNF: nothing on the disc moves and no file is added
(no directory change, no extra BIOS LoadExec with its own stack/argument/event state, nothing new at the end of
the disc); the game's executable is loaded by the BIOS exactly as before - same file, same position, same size,
same load address and stack - and only its entry point differs.

The card (2026-12-06, pepa v0.4.0): the pepasoft logo - "pepa" gold, "soft" teal, 5x7 pixel letters with a drop
shadow, centred on black, no other text (pepa.gfx.splash.logo(320, 240)).  The colours need 15 bits, but a whole
320x240 15-bit picture (153,600 bytes, pepa's card15_stub) does not fit card 1's room in MvC and MSHvSF; the logo
covers only LOGO_RECT (192 x 32 pixels, 12,288 bytes), so the stub blacks the whole VRAM and uploads that rectangle.

    PS-EXE header 0x10 (pc0): 0x800108fc -> LOGO_AT
    LOGO_AT (0x800e8000, file offset 0xd8800): stub + the logo rectangle, 15 bits per pixel
        The executable image is all zeros from 0x80099000 to 0x800f0000 (the run-time heap; checked here), so the
        stub needs no dead-code range and the file does not grow.  Its last act is to zero itself and the picture
        again (from a copy of its 6-instruction wipe loop at 0x801ff000, below the stack top) and to clear the VRAM,
        so the game starts with the memory image and a black screen as on the original disc.
    logo_stub(): only t0-t9, no BIOS call, no stack; the interrupt, event, CD and SPU state are left alone.
        GPU reset + 320x240 NTSC 15-bit, VRAM filled black, the rectangle uploaded by CPU writes to GP0, display on.
        Hold = HOLD_S seconds as whole frames of 263 h-blanks on free-running timer 1, from frame SKIP_AFTER on pad 1
        is read once per frame (bare-metal SIO, as card 2) and START or X ends the card early; then VRAM black, timer 1
        mode 0, pad port deselected.  The hold, the pad read and the self-wipe are pepa's own code
        (bootsplash._emit_skippable_hold / _emit_pad_skip / _emit_self_wipe); only the rectangle upload is ours.
    MSHvSF and MvC (games/*/tools/logo/*cards.py) take the same card through card1(org, entry).
    Until 2026-12-06 card 1 was the white PEPA SOFT HOUSE card (tools/logo/card.bin, 1 bit per pixel, stub
    tools/logo/logo.S, fixed hold).  --nospeed (the 1.0.1 configuration) keeps that house card with its sub line
    (card_101.bin), drawn by pepa's 1-bpp card_stub (stub()), skippable as well.

    python tools/logopatch.py preview      -> build/logo_preview.png  (the logo card as the stub shows it)
    python tools/logopatch.py render       draw the house card again with the fonts below (Windows: Impact, Arial Bold)
                                           and write tools/logo/card.bin (only the 1-bpp house card reads it)
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
CARD = os.path.join(HERE, "logo", "card.bin")       # the card, 320 x 240, 1 bit per pixel (our own art, made by render())
EXE_BASE, EXE_HDR = 0x80010000, 0x800
LOGO_AT = 0x800e8000
ZERO = (0x80099000, 0x800f0000)          # all zeros in the stock executable image
ENTRY = 0x800108fc
W, H = 320, 240
HOLD_S = 2.6                             # -> 156 frames of 263 h-blanks (logo.S held 2 x 20454 h-blanks = 155.5 frames)
SKIP_AFTER = 30                          # START / X on pad 1 ends the card from its 30th frame (pepa's default)
LOGO_RECT = (64, 104, 192, 32)          # x, y, w, h: the logo's pixels (x 66..251, y 106..135) on the 320 x 240 card
TITLE = "PEPA SOFT HOUSE"
SUB_101 = "X-MEN VS. STREET FIGHTER  ·  TAG HACK 1.0"     # 1.0 / 1.0.1 card (tools/logo/card_101.bin, used with --nospeed)
SUB = ""                                                      # 1.1 and later: the title only (tools/logo/card.bin)
CARD_101 = os.path.join(HERE, "logo", "card_101.bin")
FONT, SUBFONT = ("impact.ttf", 26), ("arialbd.ttf", 11)


def card(sub=SUB):
    """the card of the other projects (their splash.card()): black title between two bars on white, small grey line below"""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(*FONT)
    bb = d.textbbox((0, 0), TITLE, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cx, cy = W // 2, (H // 2 - 6 if sub else H // 2)
    bar_w = tw + 24
    d.rectangle([cx - bar_w // 2, cy - th // 2 - 14, cx + bar_w // 2, cy - th // 2 - 10], fill=(0, 0, 0))
    d.rectangle([cx - bar_w // 2, cy + th // 2 + 10, cx + bar_w // 2, cy + th // 2 + 14], fill=(0, 0, 0))
    d.text((cx - tw // 2 - bb[0], cy - th // 2 - bb[1]), TITLE, font=f, fill=(0, 0, 0))
    if sub:
        fs = ImageFont.truetype(*SUBFONT)
        sb = d.textbbox((0, 0), sub, font=fs)
        d.text((cx - (sb[2] - sb[0]) // 2 - sb[0], cy + th // 2 + 22 - sb[1]), sub, font=fs, fill=(90, 90, 90))
    return im


def card_bits(sub=SUB):
    """the card the build uses: tools/logo/card.bin (rendered with other text only on request)"""
    if sub == SUB: return open(CARD, "rb").read()
    if sub == SUB_101: return open(CARD_101, "rb").read()
    return render_bits(sub)


def render_bits(sub=SUB):
    """draw the card: 1 bit per pixel, rows top to bottom, MSB first, 1 = ink (needs the fonts)"""
    px = card(sub).convert("L").load()
    out = bytearray()
    for y in range(H):
        acc = 0
        for x in range(W):
            acc = (acc << 1) | (1 if px[x, y] < 128 else 0)
            if x % 8 == 7: out.append(acc); acc = 0
    return bytes(out)


def stub(org, entry, bits):
    """the 1-bpp house card at `org` (--nospeed): pepa's bare-metal card stub (bootsplash.card_stub, skippable hold), then the bitmap; it wipes
    org..end of the bitmap back to zero and jumps to `entry` (its `lui/ori $t7, entry` is unique: card 2 re-points it)"""
    from pepa.systems.ps1 import bootsplash               # (imported here: the release builder runs without pepa, on baked blobs)
    kw = dict(hold_s=HOLD_S, clear_vram=True, skip_after=SKIP_AFTER)
    n = len(bootsplash.card_stub(org, entry, org, len(bits), self_wipe=(org, org + 4), **kw))     # its size: fixed-width code
    end = org + n + (len(bits) + 3) // 4 * 4
    code = bootsplash.card_stub(org, entry, org + n, len(bits), self_wipe=(org, end), **kw)
    assert len(code) == n and n % 4 == 0
    return code + bits + bytes(end - org - n - len(bits))


def logo_pixels(rect=LOGO_RECT):
    """the logo card's LOGO_RECT as 15-bit BGR words, rows top to bottom (pepa.gfx.splash.logo); asserts that nothing of
    the logo lies outside the rectangle"""
    import numpy as np
    from pepa.gfx import splash
    from pepa.systems.ps1 import bootsplash
    x, y, w, h = rect
    full = np.frombuffer(bootsplash.rgb_to_bgr15(splash.logo(W, H)), "<u2").reshape(H, W)
    inside = np.zeros_like(full, bool); inside[y:y + h, x:x + w] = True
    assert not full[~inside].any(), "the logo does not fit LOGO_RECT"
    return full[y:y + h, x:x + w].astype("<u2").tobytes()


def logo_stub(org, entry, rect=LOGO_RECT):
    """card 1 at `org`: the logo card stub, then the rectangle's pixels; it wipes org..the end of the pixels back to zero
    and jumps to `entry` (its `lui/ori $t7, entry` is unique: card 2 re-points it).  The stub's size does not depend on
    the addresses (every constant is a lui/ori pair)."""
    from pepa.systems.ps1 import bootsplash as bs          # (imported here: the release builder runs without pepa, on baked blobs)
    x, y, w, h = rect
    assert w % 2 == 0 and w * h * 2 % 4 == 0
    pix = logo_pixels(rect)
    frames = round(HOLD_S * bs.HBLANK_HZ / bs.LINES_PER_FRAME)

    def li(a, reg, v):
        a.lui(reg, v >> 16 & 0xFFFF); a.ori(reg, reg, v & 0xFFFF)

    def ready(a, lab, bits=0x1000):                       # GPUSTAT bit 28 (ready for a command) [+ 26 (idle)]
        a.lui("$t1", bits)
        a.label(lab)
        a.lw("$t9", 0x1814, "$t0")
        a.nop()
        a.and_("$t9", "$t9", "$t1")
        a.bne("$t9", "$t1", lab)
        a.nop()

    def fill_black(a):                                    # GP0(02): (0,0) 1008 x 511 black
        a.lui("$t1", 0x0200); a.sw("$t1", 0x1810, "$t0")
        a.sw("$zero", 0x1810, "$t0")
        li(a, "$t1", 0x01FF03F0); a.sw("$t1", 0x1810, "$t0")

    def asm(data_at, end):
        a = bs._asm()(org)
        a.lui("$t0", bs.IO)
        a.sw("$zero", 0x1814, "$t0")                      # GP1(00): reset (display off)
        for v in (0x08000001, 0x05000000, 0x06C60260, 0x07040010):   # 320x240 NTSC 15-bit, start (0,0), h / v range
            li(a, "$t1", v); a.sw("$t1", 0x1814, "$t0")
        ready(a, "rdy0")
        fill_black(a)
        ready(a, "idle0", 0x1400)                         # the fill is done before the transfer starts
        a.lui("$t1", 0xA000); a.sw("$t1", 0x1810, "$t0")  # GP0(A0): CPU -> VRAM (x, y) w x h
        li(a, "$t1", y << 16 | x); a.sw("$t1", 0x1810, "$t0")
        li(a, "$t1", h << 16 | w); a.sw("$t1", 0x1810, "$t0")
        li(a, "$t2", data_at)
        li(a, "$t3", data_at + len(pix))
        a.label("up")
        a.lw("$t4", 0, "$t2")
        a.addiu("$t2", "$t2", 4)
        a.nop(); a.nop(); a.nop(); a.nop()                # (card 2's pace: a CPU store cannot outrun the transfer)
        a.sw("$t4", 0x1810, "$t0")
        a.bne("$t2", "$t3", "up")
        a.nop()
        ready(a, "rdy1")
        a.lui("$t1", 0x0300); a.sw("$t1", 0x1814, "$t0")  # GP1(03): display on
        bs._emit_skippable_hold(a, "c1_", frames, SKIP_AFTER)
        ready(a, "rdy2")
        fill_black(a)
        a.sw("$zero", 0x1114, "$t0")                      # timer 1 mode back to 0
        bs._emit_self_wipe(a, org, end, entry)
        return a.assemble()
    n = len(asm(org, org + 4))
    code = asm(org + n, org + n + len(pix))
    assert len(code) == n and n % 4 == 0
    return code + pix


def card1(org, entry, sub=SUB):
    """card 1 placed at `org`, continuing at `entry`: the logo card; the house card with a sub line (--nospeed)"""
    return logo_stub(org, entry) if sub == SUB else stub(org, entry, card_bits(sub))


def build(sub=SUB):
    blob = card1(LOGO_AT, ENTRY, sub)
    assert ZERO[0] <= LOGO_AT and LOGO_AT + len(blob) <= ZERO[1] and len(blob) % 4 == 0
    return blob


def preview_image(rect=LOGO_RECT):
    """the logo card as the stub shows it: black, the rectangle's 15-bit pixels"""
    import numpy as np
    from PIL import Image
    x, y, w, h = rect
    c = np.zeros((H, W), np.uint16); c[y:y + h, x:x + w] = np.frombuffer(logo_pixels(rect), "<u2").reshape(h, w)
    rgb = np.dstack([(c & 31) << 3, (c >> 5 & 31) << 3, (c >> 10 & 31) << 3]).astype(np.uint8)
    return Image.fromarray(rgb, "RGB")


def apply(exe_read, exe_write, orig_exe, sub=None):
    """exe_read / exe_write as in mktagdisc.main (they address the executable on the disc image by RAM address)"""
    if sub is None: sub = SUB_101 if "--nospeed" in sys.argv else SUB
    blob = build(sub)
    z = orig_exe[ZERO[0] - EXE_BASE + EXE_HDR:ZERO[1] - EXE_BASE + EXE_HDR]
    assert not any(z), "the executable is not zero where the card goes"
    assert struct.unpack_from("<I", orig_exe, 0x10)[0] == ENTRY and exe_read(LOGO_AT, len(blob)) == bytes(len(blob))
    exe_write(LOGO_AT, blob)
    exe_write(EXE_BASE - EXE_HDR + 0x10, struct.pack("<I", LOGO_AT))     # header field pc0
    print(f"logo: card 1 ({'pepasoft logo' if sub == SUB else 'house card'}) {len(blob)} bytes at {LOGO_AT:08x}, entry {ENTRY:08x} -> {LOGO_AT:08x}, hold {HOLD_S} s (START / X from frame {SKIP_AFTER})")


if __name__ == "__main__":
    if sys.argv[1:] == ["render"]:
        b = render_bits(); same = os.path.exists(CARD) and open(CARD, "rb").read() == b
        open(CARD, "wb").write(b); print("tools/logo/card.bin:", "unchanged" if same else "REWRITTEN (the --logo images change)")
    if sys.argv[1:] == ["preview"]:
        preview_image().save(os.path.join(ROOT, "build", "logo_preview.png"))
        print("build/logo_preview.png")
