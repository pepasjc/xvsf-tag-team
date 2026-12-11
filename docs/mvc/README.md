# Marvel vs. Capcom: Tag Team Hack (PlayStation)

**Version 1.1**, 2026, by pepa

[![Marvel vs. Capcom Tag Hack trailer](https://img.youtube.com/vi/Rak99vGtD7g/maxresdefault.jpg)](https://youtu.be/Rak99vGtD7g)

The PlayStation port of Marvel vs. Capcom: Clash of Super Heroes only keeps the arcade's tag battles in CROSS OVER
mode; in Arcade and Versus the partner is a special partner (assist) only. This hack makes every Arcade and Versus
match a 2-on-2 tag battle with four different, complete characters plus a special partner, on a stock 2 MB
PlayStation.

How to build the image: the web patcher at <https://pepasjc.github.io/xvsf-tag-team/> or the command line, see the
[README](../../README.md#how-to-patch). Other pages: [changelog](CHANGELOG.md),
[achievements](achievements.md), [ARCADE BALANCE](balance.md), [how the patch works](architecture.md),
[engine reference](engine.md). How it was made: [Making of the Tag Team Hacks](https://youtu.be/MMOk-eOUVok).

## What it does

- Tag battles in every Arcade and Versus match. Tag with **HP + HK** (R1 + R2 by default), one life bar per
  character, red-life recovery on the bench, a knocked-out character is replaced by the partner. The CPU tags at
  about the arcade's rate (the PlayStation CPU almost never did).
- Special partners (assists) in every tag battle. EX OPTIONS **ASSISTS**: **ROULETTE** (default: the arcade's
  roulette, button codes included), **NORMAL** (pick from the grid) or **OFF** (fastest for heavy teams). In
  ARCADE, NORMAL shows the SPECIAL PARTNER picker before every fight, starting on your current assist, and ROULETTE
  runs before every fight. Shadow and Sentinel: press DOWN on Iceman or Colossus, as in the EX Edition. TRAINING:
  unlimited assists, and pad 1 picks the dummy's assist too.
- Onslaught is playable in Versus and Arcade, with his own ending. In Arcade you fight on the normal stage
  rotation, the select screen shows him on his secret cell, his damage is scaled for a playable fighter (the CPU
  boss is unchanged), and the stage music comes back after a knock-out.
- **Variable Cross** (Duo Team Attack): quarter-circle back + HP + HK at super level 2 or more, and your tag
  partner joins the attack. The cut-in screen is skipped; the attack starts after the super flash. It plays its
  own theme, then the joining partner's theme.
- **Music:** a match always ends on the winner's theme.
- **TEAM VERSUS** in the main menu, below VERSUS (it replaces VERSUS CPU). With one pad it plays like VERSUS CPU:
  the player who confirms it picks both teams and fights the CPU, at the OPTION difficulty.
  - **L2** on the character select opens **TEAM SETUP**: four seats (1ST and 2ND of each team), each taken by a
    controller or left to the CPU. Up to four players with a multitap in port 1 (found by itself), or two pads.
  - Control follows the character on point. The waiting player tags in with **R1 + R2**; a 1P-4P marker shows
    who controls the character on screen.
  - When no seat is left to a human, the CPU plays all four characters. START on any pad pauses.
  - START after a match (quick continue) keeps both teams' assists.
  - Achievements do not count in TEAM VERSUS. ARCADE and VERSUS are unchanged.
- **RANDOM stage** on the VERSUS stage select, one step past the last stage: a new stage for every fight.
  **Random character**: hold START on the character select, release to stop, then confirm.
- **EX OPTIONS** in the main menu, saved with the game's memory card save:
  - **STAGE ANIM** ON / OFF;
  - **INTRO** SIMPLE / STOCK (SIMPLE skips the slow character intro animations; default on 2 MB);
  - **ACHIEVEMENT POPUP** ON / OFF;
  - **ASSISTS** ROULETTE / NORMAL / OFF;
  - **ARCADE BALANCE** OFF / ON, default OFF: ON = the arcade's meter gain when blocking, its red-life minimum and
    its yellow life bars, and in-fight transformations (Mech-Zangief, Onslaught) no longer carry into the next
    match ([details](balance.md)); OFF keeps the PlayStation's hyper-into-hyper (EX super) cancels;
  - **INFINITE SUPER METER** OFF / ON (default OFF): the meter drains as you use it, then refills to full
    (achievements do not unlock while it is ON).
- Achievements built in: 75 achievements adapted from the RetroAchievements set by SherryBirkin, an
  ACHIEVEMENTS page in the main menu, popups, progress in a separate memory card file.
- Voices: every partner and assist plays its sound bank; voices get a clarity and loudness correction where
  four banks share the sound memory.
- Speed: a rewritten sprite decoder, decode-ahead and a VRAM tile cache keep typical teams at full speed in
  normal play.
- **Faster loading** (2 MB): each character is one disc read instead of several, about 17.2 s per VERSUS load
  instead of 21.1 s in 1.0 (SwanStation, real CD timing).
- **Boot cards:** the pepasoft logo (START or X skips it), then a notice that this is a free fan patch. The main menu shows the version, "TAG HACK 1.1".

## 8 MB

Give the patcher your arcade ROM set too (`mvsc`) and the image carries the 8 MB loader. On a machine with 8 MB
of RAM (emulator option, MiSTer, modified console) it then uses the extra memory, with every 1.1 feature of the
2 MB image:

- arcade animation frames: frames the port cut, converted at build time from the ROM set and checked against
  the arcade data animation by animation (EX OPTIONS > **ARCADE FRAMES** ON / OFF; the INTRO row becomes this row,
  intros are always full on 8 MB);
- full-resolution effects (the 2 MB image draws some, such as Spider-Man's web, at half resolution) and full
  character intros; characters cached between fights;
- arcade voices: voices are streamed from the extra memory, and where an arcade recording matches a PlayStation
  sample, the arcade recording is used, converted at build time from the ROM set;
- **faster loading**: the select music plays from memory, so the drive reads your characters while you are still
  on the select screen, and the files every fight needs stay in memory: a first VERSUS fight in about 13.0 s
  instead of 28.5 s, a rematch in 6.1 s instead of 13.3 s;
- "8MB" before the version line on the main menu.

On a 2 MB console the same image plays exactly like the 2 MB image (it carries both; the 8 MB parts only switch on
when 8 MB of RAM is found).

Turning on 8 MB: "Enable 8MB RAM" in DuckStation or SwanStation, the 8 MB RAM option of the MiSTer PSX core, or a
hardware RAM mod on a console. Beetle PSX has no 8 MB mode.

## Input disc

*Marvel vs. Capcom: Clash of Super Heroes (USA)* (SLUS-01059) as BIN/CUE, matching redump.org:

```
Marvel vs. Capcom - Clash of Super Heroes (USA).bin
Size   428212176
SHA1   b0301419874638bd86689cfbbde6a901585587d0
```

CHD, PBP, ECM and ISO must be converted back to BIN/CUE first. Other regions are refused.

The result is larger than the original disc (about 691 MB; about 764 MB with an arcade set): character data is
appended after the original data. It still fits an 80-minute CD-R.

## Expected results

```
Marvel vs. Capcom (USA) [Tag Hack 1.1].bin                    SHA1  9f239eedcb83f8ee13a9a28524a9ada37579bc87
Marvel vs. Capcom (USA) [Tag Hack 1.1 8MB].bin   with mvsc   SHA1  87d31b1a399d5395b21cdb6f9108f02ee2eaadb1
```

## Compatibility

Tested on a real PlayStation (PSIO), MiSTer and in emulators (Beetle PSX, SwanStation 2 MB and 8 MB). PS3 / PS2:
achievements and assists switch off automatically and EX OPTIONS hides ASSISTS; TEAM VERSUS shows on the main
menu. PS2 with OPL / POPStarter (tested): achievements switch off, EX OPTIONS hides INFINITE SUPER METER and
ACHIEVEMENT POPUP and keeps ASSISTS. PS2 also tested in emulation with a PS2 BIOS.
