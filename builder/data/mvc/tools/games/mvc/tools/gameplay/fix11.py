"""MvC 1.1 fixes for GitHub #25 (audio / assist items; investigations games/mvc/work/i25_av/NOTES.md and
games/mvc/work/i25_assist/NOTES.md).  EXE words only; each fix has its own mktag.py flag.  Space: docs/CODESPACE.md.

--trainas  (i25_assist item 4) TRAINING has infinite assists, as on the stock PS1.  The assist call decrements the
           stock (object +0x2ea, copied to the partner +0x2a8) at 0x80052c10..0x80052c1c unless the versus flag
           0x8007b75d is set; stock TRAINING runs with flag 1 (never counted), the hack's TRAINING with flag 0.  The flag
           read 0x80052c00 itself is not touched (arcbal's select hook rewrites that word, its gate G5): the count load
           0x80052c10 `lbu v0,0x2ea(s0)` -> `jal TRAINAS`, which returns the count + 1 in TRAINING (mode 0x8007b740
           == 3), so the stock `addiu v0,v0,-1` stores it unchanged.  Always on in TRAINING (no option row).  Modes
           with flag 1 skip the code as before; ARCADE / VERSUS still count.
--vcmusic  (i25_av item 2) Variable Cross end: 0x80031e7c `jal 0x800867f4` (fade + restart of the SAME track) ->
           `j VCMUS`: the KO hand-over switch to the new point character's theme (the leaving character s0's partner
           id +0x2a4): task 0x80086078(0x80086754, 180 f, id) + fade 0x80086a00(0x16c), the same two calls and gate
           (0x800887c4 == 0: no time-low track) as the KO path 0x80036d2c; then `j 0x80031e84` (the function's
           epilogue reloads ra from its stack, so the stub may use jal).
--winmusic (i25_av item 1) Victory music.  A KO hands the point over with a 180 f BGM fade (mode 3 at 0x8008a0b8) and
           a 180 f task that starts the incoming character's theme.  When the match ends inside that window the
           result phases drop the task, and the stock end-of-match call 0x8004becc `0x8008697c(0xb6)` (fade mode 4:
           360 f from full volume to 0, then stop) raises the theme that was fading out (often the loser's) back up.
           Stock end of match: the track that is playing goes on at full volume and fades out over 360 f through
           phases 10-14, stopped before the tally (phase 18).
           0x8004becc -> `jal WINMUS`: only when fade mode 3 (KO hand-over) is running and the battle state byte
           0x8007b82d (s4 + 5) names a winner (1 = P1, 2 = P2): the winner's point object (0x8007b8c8 / 0x8007b8d0)
           -> its character id +0x4e, or, when that point is the KO'd one (life <= 0), its incoming partner +0x2a4;
           0x80086754(id) starts that theme (stop + play, BGM id 0x80088760); then the stock 0x8008697c(0xb6) as
           before (every XA command clears the fade, so it comes second): the same 360 f fade-out and stop as stock.
           No hand-over pending, a draw or the time-low track: only the stock call.
"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools"))
import mipsasm
from mipsasm import Asm
mipsasm.REG.setdefault("$s4", 20)                    # (mipsasm lists s0-s3 only)
STOCK_EXE = os.path.join(HERE, "..", "..", "disc", "SLUS_010.59")


def jal_(t): return 0x0C000000 | (t >> 2 & 0x03FFFFFF)
def j_(t): return 0x08000000 | (t >> 2 & 0x03FFFFFF)


# --trainas: 7 words = the tail of the fnscan-dead function 0x8002550c-0x80025540, after tag-loader glue .g1
# (g1 ends at 0x80025524 in the 1.x builds; mktag asserts g1_end <= 0x80025540 and the patch overlap assert catches a
# longer .g1)
TA_SITE, TA_SITE_OLD = 0x80052c10, 0x920202ea           # lbu v0,0x2ea(s0)   (delay slot 0x80052c14 = nop)
TA_AT, TA_END = 0x80025524, 0x80025540


def trainas():
    a = Asm(TA_AT)
    a.lui("$t0", 0x8008)
    a.lb("$t1", -0x48c0, "$t0")                      # mode 0x8007b740 (3 = TRAINING)
    a.lbu("$v0", 0x2ea, "$s0")                       # assist stock (the replaced load)
    a.xori("$t1", "$t1", 3)
    a.sltiu("$t1", "$t1", 1)
    a.jr("$ra")
    a.addu("$v0", "$v0", "$t1")                      # + 1 in TRAINING: the stock -1 leaves it unchanged
    c = a.assemble(); assert TA_AT + len(c) <= TA_END
    return c


# --vcmusic (r8): the stock Variable Cross theme.  Stock CROSS OVER (Beetle, games/mvc/work/i25vc): the VC start plays
# XA track 30 (0x80086668, gated by 0x8007bdc8: fade 0x444 + task(0x800865f4 stop + play, 1 f, 30)), called by the
# Duo cut-in object (0x80066108) that the tag build removes (--duonocutstatic); the VC end (0x800867f4) fades it and
# restarts the BGM id.  r5: no VC theme (no cut-in object), the KO-style switch ~170 f after the end; r6/r7: the joining
# partner's theme from the VC start (tester on r7: "Variable Cross has its own theme music").
#   VCS  0x8003359c `lui a0,0x8008` (Duo start state: s0 = the starter, the joining partner's id at its +0x2a4 (as the KO
#        path), timer +0x3a / +0x3c just written, the VC bit 0x8007b866 not yet set) -> `jal VCS` (its delay slot
#        0x800335a0 `addiu a0,a0,-0x47d8` runs first and is harmless: VCS returns a0 = 0x8007b828).  BGM id 0x80088760 =
#        the joining partner's theme (table 0x8008849c[id]) unless gated as the KO path 0x80036cf0 / 0x80086754 (time-low
#        track 0x800887c4, the Onslaught stage 9), then the stock 0x80086668 (track 30).  The VC end stays stock: fade +
#        restart of the BGM id = the new point's theme (r7's VCE at 0x80032830 and the VCS tail 0x8005f824 are gone).
VC_SITE, VC_SITE_OLD = 0x80031e7c, jal_(0x800867f4)     # delay slot 0x80031e80 = nop
VC_AT, VC_END = 0x80032830, 0x80032864                  # VCE + VCTRK (stageanim chunk B, fnscan dead; r5's VCMUS span)
VS_SITE, VS_SITE_OLD = 0x8003359c, 0x3C048008           # lui a0,0x8008 (also the target of `j` 0x80033588)
VS_AT, VS_END = 0x8001797c, 0x80017a04                  # VCS (TEAM VERSUS class-N span, never used: mvcmtap.FIX11_SPANS)
VS2_AT, VS2_END = 0x8005f824, 0x8005f83c                # its task call (free tail of excard span C; r5's WINMUS part 2)
VCTRK = VC_END - 4


def _hi(a): return (a + 0x8000) >> 16 & 0xFFFF
def _lo(a): return a & 0xFFFF


def vcend():
    a = Asm(VC_AT)
    a.lui("$t0", _hi(VCTRK))
    a.lb("$t1", _lo(VCTRK) - 0x10000 if _lo(VCTRK) >= 0x8000 else _lo(VCTRK), "$t0")
    a.lui("$v0", 0x8009)
    a.lb("$v0", -0x78a0, "$v0")                      # BGM id 0x80088760
    a.addiu("$t2", "$zero", -1)
    a.sb("$t2", _lo(VCTRK) - 0x10000 if _lo(VCTRK) >= 0x8000 else _lo(VCTRK), "$t0")   # VCTRK = -1
    a.bne("$t1", "$v0", "stock")
    a.nop()
    a.jr("$ra")                                      # the partner's theme is on: no restart
    a.nop()
    a.label("stock")
    a.j(0x800867f4)                                  # stock: fade + restart of the BGM id (returns to 0x80031e84)
    a.nop()
    a.word(0xFFFFFFFF)                               # VCTRK (byte 0)
    c = a.assemble(); assert VC_AT + len(c) == VC_END and a.labels()["stock"] < VCTRK
    return c


def vcstart():
    """(r8) VCS at VS_AT: BGM id = the joining partner's theme, then the stock Variable Cross theme call 0x80086668"""
    lo = lambda x: x - 0x10000 if x >= 0x8000 else x
    a = Asm(VS_AT)                                   # s0 = the starter (0x80033564 loaded +0x2a8), ra = 0x800335a4
    a.addiu("$sp", "$sp", -24)
    a.sw("$ra", 16, "$sp")
    a.lui("$t0", 0x8009)
    a.lb("$t1", -0x783c, "$t0")                      # 0x800887c4 time-low track
    a.lui("$t2", 0x8008)
    a.lbu("$t4", -0x4227, "$t2")                     # stage 0x8007bdd9
    a.lhu("$t6", 0x2a4, "$s0")                       # its partner's id * 2 (the joining fighter)
    a.xori("$t4", "$t4", 9)
    a.sltiu("$t4", "$t4", 1)
    a.or_("$t1", "$t1", "$t4")                       # gated: time-low track or the Onslaught stage -> BGM id kept
    a.srl("$t6", "$t6", 1)
    a.addu("$t6", "$t6", "$t0")
    a.bne("$t1", "$zero", "vc")
    a.nop()
    a.lb("$t5", -0x7b64, "$t6")                      # its theme 0x8008849c[id]
    a.nop()
    a.sb("$t5", -0x78a0, "$t0")                      # BGM id: the stock VC end (0x800867f4) restarts this one
    a.label("vc")
    a.jal(0x80086668)                                # stock VC theme: fade 0x444 + task(stop + play track 30)
    a.nop()
    a.lw("$ra", 16, "$sp")
    a.addiu("$sp", "$sp", 24)
    a.lui("$a0", 0x8008)
    a.jr("$ra")
    a.addiu("$a0", "$a0", -0x47d8)                   # a0 = 0x8007b828, as the replaced pair leaves it
    c = a.assemble(); assert VS_AT + len(c) <= VS_END, len(c)
    return c


# --winmusic (r6): every KO victory ends on the winner's theme.  r5 switched only while the KO hand-over fade (mode 3)
# was running; a final KO that came later than ~164 f after the LOSER's hand-over left the loser's incoming partner's
# theme playing over the victory pose (every ARCADE win that took a few seconds on the CPU's last character:
# "victory music sometimes wrong", tester on 1.1 r5).
# 0x8004becc `jal 0x8008697c` (a0 = 0xb6 in the delay slot) -> `jal WM` (s4 = 0x8007b828, ra = 0x8004bed4):
#   stock call only, when: time-low track (0x800887c4), Onslaught stage 9, no winner (+5 <= 0), or the loser's point
#   still alive (time over: the stock rules keep the track).
#   Else the winner's point (0x8007b8c8 P1 / 0x8007b8d0 P2; its incoming partner +0x2a4 when the point itself is KO'd)
#   -> theme track 0x8008849c[id]; play it (BGM id 0x80088760 = track, 0x800865f4 stop + play: not gated by the VC bit,
#   so a KO during a Variable Cross works too) when the KO hand-over fade is running (fade mode 0x8008a0b8 == 3: the track
#   is fading out, whichever it is) or the BGM id is another track.  The stock fade (0x8008697c(0xb6): mode 4, 360 f,
#   then stop) is re-armed by a task WM_DELAY frames later (every XA command clears the fade).
WM_SITE, WM_SITE_OLD = 0x8004becc, jal_(0x8008697c)     # delay slot 0x8004bed0 `addiu a0,zero,0xb6` stays
WM_AT, WM_END = 0x80011d50, 0x80011dd4                  # TEAM VERSUS class-N span, never used (mvcmtap.FIX11_SPANS)
WM2_AT, WM2_END = 0x80014774, 0x800147dc                # glue .rh / frameskip chunk F span (fnscan dead; r5's WINMUS)
WM_DELAY = int(os.environ.get("WM_DELAY", "30"))        # frames from the play command to the re-armed fade
WM_TASK = int(os.environ.get("WM_TASK", "0x8008685c"), 0)   # task type 6 (the one the stock code at this site uses, 0x800868bc)


def winmusic():
    """-> (main, cont): main at WM_AT, cont at WM2_AT"""
    a = Asm(WM_AT)
    a.lui("$v0", 0x8009)
    a.lb("$t2", -0x783c, "$v0")                      # time-low track
    a.lb("$t1", 5, "$s4")                            # 0x8007b82d: odd = P1 won, even > 0 = P2 won, <= 0 draw
    a.bne("$t2", "$zero", "tail")
    a.lui("$t0", 0x8008)
    a.addiu("$t3", "$t1", -1)
    a.bltz("$t3", "tail")                            # no winner
    a.lbu("$t3", -0x4227, "$t0")                     # stage 0x8007bdd9
    a.addiu("$t4", "$zero", 9)
    a.beq("$t3", "$t4", "tail")                      # Onslaught stage: its own track
    a.andi("$t1", "$t1", 1)
    a.sll("$t1", "$t1", 3)
    a.subu("$t0", "$t0", "$t1")
    a.addiu("$t0", "$t0", -0x4730)                   # &winner point: 0x8007b8d0 - 8 * odd
    a.lw("$t5", 0, "$t0")
    a.xori("$t0", "$t0", 0x18)                       # &loser point (0x8007b8c8 <-> 0x8007b8d0)
    a.lw("$t6", 0, "$t0")
    a.lh("$t7", 0x294, "$t5")                        # winner point's life
    a.lh("$t8", 0x294, "$t6")                        # loser point's life
    a.lh("$a1", 0x4e, "$t5")                         # winner point id * 2
    a.addiu("$t8", "$t8", -1)
    a.bgez("$t8", "tail")                            # loser alive: time over, stock
    a.addiu("$t7", "$t7", -1)
    a.bgez("$t7", "id")
    a.nop()
    a.lh("$a1", 0x2a4, "$t5")                        # KO'd winner point: its incoming partner
    a.label("id")
    a.j(WM2_AT)
    a.srl("$a1", "$a1", 1)
    a.label("tail")
    a.j(0x8008697c)                                  # the stock end-of-match fade (mode 4, 360 f, then stop)
    a.addiu("$a0", "$zero", 0xb6)
    c = a.assemble(); L = a.labels()
    assert WM_AT + len(c) <= WM_END, len(c)
    b = Asm(WM2_AT)                                  # v0 = 0x80090000, a1 = id
    b.addu("$a1", "$a1", "$v0")
    b.lb("$a1", -0x7b64, "$a1")                      # track 0x8008849c[id]
    b.lh("$v1", -0x5f48, "$v0")                      # fade mode 0x8008a0b8
    b.lb("$t9", -0x78a0, "$v0")                      # BGM id 0x80088760
    b.addiu("$v1", "$v1", -3)
    b.beq("$v1", "$zero", "play")                    # KO hand-over fade running: play whatever the track
    b.nop()
    b.beq("$t9", "$a1", "tail")                      # the winner's theme is on: stock
    b.nop()
    b.label("play")
    b.sb("$a1", -0x78a0, "$v0")                      # BGM id = the winner's theme
    b.addiu("$sp", "$sp", -24)
    b.sw("$ra", 16, "$sp")
    b.jal(0x800865f4)                                # stop + play
    b.addu("$a0", "$a1", "$zero")
    b.lw("$ra", 16, "$sp")
    b.lui("$a0", 0x8008)                             # the play command clears the fade when the XA starts (0x80087650 on
    b.addiu("$a0", "$a0", 0x697c)                    # every (re)issue), so the stock fade is re-armed by a task:
    b.addiu("$a1", "$zero", WM_DELAY)                # 0x800860d8(fn 0x8008697c, delay, arg 0xb6) = 0x8008697c(0xb6) later
    b.addiu("$a2", "$zero", 0xb6)
    b.j(WM_TASK)
    b.addiu("$sp", "$sp", 24)
    b.label("tail")
    b.j(0x8008697c)
    b.addiu("$a0", "$zero", 0xb6)
    c2 = b.assemble(); assert WM2_AT + len(c2) <= WM2_END, len(c2)
    return bytes(c), c2


FIXES = (("--trainas", TA_SITE, TA_SITE_OLD, lambda: jal_(TA_AT), TA_AT, TA_END, trainas),
         ("--vcmusic", VS_SITE, VS_SITE_OLD, lambda: jal_(VS_AT), VS_AT, VS_END, vcstart),
         ("--winmusic", WM_SITE, WM_SITE_OLD, lambda: jal_(WM_AT), (WM_AT, WM2_AT), (WM_END, WM2_END), winmusic))


def exe_patches(argv, exe_read=None):
    """[(addr, bytes)] for the flags in argv; exe_read(addr, n) of the image being built (else the stock EXE)"""
    stock = open(STOCK_EXE, "rb").read()
    st = lambda a, n: stock[a - 0x80010000 + 0x800:a - 0x80010000 + 0x800 + n]
    rd = exe_read or st
    out = []
    for flag, site, old, new, at, end, code in FIXES:
        if flag not in argv: continue
        assert struct.unpack("<I", rd(site, 4))[0] == old, "fix11 %s: %08x not stock" % (flag, site)
        cs = code(); cs = cs if isinstance(cs, tuple) else (cs,)
        ats = at if isinstance(at, tuple) else (at,)
        out.append((site, struct.pack("<I", new())))
        for at_, c in zip(ats, cs):
            assert rd(at_, len(c)) == st(at_, len(c)), "fix11 %s: %08x not stock (used by another flag)" % (flag, at_)
            out.append((at_, c))
    return out


if __name__ == "__main__":
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN)
    for a, d in exe_patches(["--trainas", "--vcmusic", "--winmusic"]):
        print("%08x %d B" % (a, len(d)))
        for i in md.disasm(d, a): print("   %08x  %s %s" % (i.address, i.mnemonic, i.op_str))
