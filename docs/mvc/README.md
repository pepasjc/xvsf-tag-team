# Marvel vs. Capcom: Tag Team Hack (PlayStation)

**Version 2.0**, 2026, by pepa

[![Marvel vs. Capcom Tag Hack trailer](https://img.youtube.com/vi/Rak99vGtD7g/maxresdefault.jpg)](https://youtu.be/Rak99vGtD7g)

The PlayStation port of Marvel vs. Capcom: Clash of Super Heroes only keeps the arcade's tag battles in CROSS OVER
mode; in Arcade and Versus the partner is a special partner (assist) only. This hack makes every Arcade and Versus
match a 2-on-2 tag battle with four different, complete characters plus a special partner, on a stock 2 MB
PlayStation. The same disc image uses 8 MB of RAM where a machine has it.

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
  unlimited assists.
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
- **TRAINING**: START opens a new menu. 1P has both fighters and a special partner, the dummy one fighter and a special
  partner.
  - The dummy stands, crouches, jumps, fights as the CPU at a chosen level or takes the second pad. It can guard, escape
    throws, roll out of a fall and answer with a chosen move after a guard, a hit or a knockdown.
  - Five recording slots. SELECT + SQUARE records, SELECT + CROSS plays back.
  - Displays: inputs, damage, frame data, hitboxes; COCKPIT hides the life bars.
  - SELECT + DOWN goes back to the start positions, SELECT + LEFT / RIGHT puts the dummy at the wall, SELECT + UP swaps
    sides.
  - The settings last until the console is reset. TRAINING earns no achievements.
- **Command list**: START pauses a fight, SELECT opens the pause menu, and COMMAND LIST is its second row. In TRAINING it
  is the first row of the menu. LEFT and RIGHT go through the fighters of the fight, UP and DOWN scroll.
- **EX OPTIONS** in the main menu, saved with the game's memory card save:
  - **STAGE ANIM** FULL / REDUCED / OFF;
  - **INTRO** SIMPLE / STOCK (SIMPLE skips the slow character intro animations). The row is not there with 8 MB, where the
    intros are always complete;
  - **ACHIEVEMENT POPUP** ON / OFF;
  - **ASSISTS** ROULETTE / NORMAL / OFF;
  - **ARCADE BALANCE** OFF / ON, default OFF: ON = the arcade's meter gain when blocking, its red-life minimum and
    its yellow life bars, and in-fight transformations (Mech-Zangief, Onslaught) no longer carry into the next
    match ([details](balance.md)); OFF keeps the PlayStation's hyper-into-hyper (EX super) cancels;
  - **INFINITE SUPER METER** OFF / ON (default OFF): the meter drains as you use it, then refills to full
    (achievements do not unlock while it is ON);
  - **TAG** ON / OFF: OFF plays by the original disc's rules, with a partner to call ([below](#tag-off));
  - **ARCADE FRAMES** ON / OFF: OFF shows the disc's own animations. On 2 MB the row is there with TAG OFF;
  - **CAMERA ZOOM** OFF / ON (default OFF): ON brings back the original game's camera zoom on throws and strong hits, with
    TAG ON and TAG OFF. DYNAMIC MODE in OPTION has to be ON too, as it is by default;
  - **8MB MODE** ON / OFF, only on a machine with 8 MB of RAM: OFF plays the 2 MB game from the next fight on, without a
    reset. The "8MB" next to the version on the main menu follows it.
- Achievements built in: 75 achievements adapted from the RetroAchievements set by SherryBirkin, an
  ACHIEVEMENTS page in the main menu, a strip under the life bars when one unlocks, progress in a separate memory card
  file. [The list](achievements.md).
- SQUARE on the ACHIEVEMENTS page shows a QR code. A phone that reads it opens pepasoft.com, where the unlocks can be added
  to an account.
- Voices: every partner and assist plays its sound bank. To fit them into sound memory on 2 MB, each sample has a rate of its
  own, chosen by how much of its sound a lower rate would lose.
- Speed: a rewritten sprite decoder, decode-ahead and a VRAM tile cache. Every fighter uses the same sprite codec, DSM5. In a
  scene where both sides fire hypers in turn, 2.0 runs at 58 frames per second on average and 54 in its slowest second; 1.1
  and 1.0 ran at 54 and 47 (Beetle PSX, 2 MB, the same inputs in all three).
- **Loading** (2 MB): a VERSUS fight in about 9.9 s instead of 17.2 s in 1.1, a rematch in 10.3 s (SwanStation, real CD
  timing, from the last button press to the fight). The files are read compressed, partly while the VS screen shows, and
  the partners' files during the fight's intro.
- **Boot cards:** the pepasoft logo (START or X skips it), then a notice that this is a free fan patch. The main menu shows the version, "TAG HACK 2.0".

## TAG OFF

With EX OPTIONS > TAG OFF the character select asks the original game's question after each pick: normal partner or special
partner. A normal partner is a second fighter who comes in for assists and team attacks, as on the original disc. There is no
question with ASSISTS OFF or for Onslaught. A CPU team in ARCADE has either kind, chosen as on the disc.

The two fighters on point have animation of the arcade game that the port cut, 14,442 steps in all:

| Battle | Steps back |
|---|---|
| 8 MB | 12,440 |
| 2 MB, special partner on both sides | 12,440 |
| 2 MB, a second fighter on either side | 4,648 or 1,291, depending on the team |

A normal partner shows the disc's own animation, and so does a fight against Onslaught with a second fighter on 2 MB. The
camera zoom on throws and strong hits is off unless CAMERA ZOOM in EX OPTIONS is ON.

## Effects on 2 MB

The 2 MB game stores some effects, such as Spider-Man's web, at half resolution to fit four fighters. 2.0 loads a fighter's
effects at full resolution where a team leaves room; with most teams there is none. With 8 MB they always are at full
resolution.

## 8 MB

On a machine with 8 MB of RAM (emulator option, MiSTer, modified console) the image uses the extra memory:

- arcade animation frames in tag battles too, converted at build time from the ROM set and checked against the arcade data
  animation by animation;
- all effects at full resolution and complete character intros; characters kept loaded between fights;
- voices streamed from the extra memory. Where an arcade recording matches a PlayStation sample, the arcade recording is
  used;
- the select music plays from memory, so the drive reads the characters while the select screen is still up: a first VERSUS
  fight loads in about 10 s, a rematch in about 5.5 s;
- "8MB" before the version line on the main menu.

Turning on 8 MB: "Enable 8MB RAM" in DuckStation or SwanStation, the 8 MB RAM option of the MiSTer PSX core, or a
hardware RAM mod on a console. Beetle PSX has no 8 MB mode.

Short stops of the whole picture on MiSTer: the PSX core halts the console while the SD card is late with disc data. The core's
option "Pause when CD slow" set to Off prevents it.

## Input files

The arcade ROM set `mvsc`, or one of its clones together with `mvsc`. All of them give the same image.

*Marvel vs. Capcom: Clash of Super Heroes (USA)* (SLUS-01059) as BIN/CUE, matching redump.org:

```
Marvel vs. Capcom - Clash of Super Heroes (USA).bin
Size   428212176
SHA1   b0301419874638bd86689cfbbde6a901585587d0
```

Or *Marvel vs. Capcom: Clash of Super Heroes: EX Edition (Japan)* (SLPS-02368), 428503824 bytes, SHA-1
`354f2b5b074c306738fd407e9e7dff80e062fe92`. The menus confirm with CIRCLE, and the win quotes and endings stay in Japanese.

CHD, PBP, ECM and ISO must be converted back to BIN/CUE first. Other versions of the disc are refused.

The result is larger than the original disc (about 766 MB): character data is appended after the original data. It still
fits an 80-minute CD-R.

## Expected results

One image for 2 MB and 8 MB, the same with every arcade set:

| File | SHA-1 |
|---|---|
| `Marvel vs. Capcom - Clash of Super Heroes (USA) [Tag Hack 2.0].bin` | `50148879a3632712965dae763f023d9e4fc5925e` |
| `Marvel vs. Capcom - Clash of Super Heroes - EX Edition (Japan) [Tag Hack 2.0].bin` | `9c120d3e9296374f18ed3790c06b11cfbf684a36` |

Both the web patcher and the command line check the result.

## Compatibility

<!-- BLOCK HW-MVC begin -->
2.0 was tested in emulators (Beetle PSX with 2 MB, SwanStation with 2 MB and 8 MB) and on MiSTer (2 MB and 8 MB). 1.1 was
also tested on a real PlayStation (PSIO), PS3 and a PS2 with OPL / POPStarter; those tests have not been repeated with 2.0.

<!-- BLOCK HW-MVC end -->
On a PS2 or PS3 the achievements switch off by themselves. On the PS1 BIOS of a PS2 or PS3 the assists are off too, and EX
OPTIONS hides ASSISTS. With OPL / POPStarter the assists stay, and EX OPTIONS hides INFINITE SUPER METER and ACHIEVEMENT
POPUP.
