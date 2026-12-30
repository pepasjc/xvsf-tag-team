# Marvel Super Heroes vs. Street Fighter: Tag Team Hack (PlayStation)

**Version 2.0**, 2026, by pepa

[![Marvel Super Heroes vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/ms0N8HAE9A0/maxresdefault.jpg)](https://youtu.be/ms0N8HAE9A0)

On the PlayStation, Marvel Super Heroes vs. Street Fighter only lets you tag in CROSS OVER mode, where both teams
are the same two characters. In Arcade and Versus the partner is a cut-down assist. This hack makes every Arcade
and Versus match a 2-on-2 tag battle with four different, complete characters, on a stock 2 MB PlayStation. The same
disc image uses 8 MB of RAM where a machine has it.

How to build the image: [README](../../README.md#how-to-patch). Other pages: [changelog](CHANGELOG.md),
[achievements](achievements.md), [how the patch works](technical.md), [engine reference](engine.md).

## What it does

- 2v2 tag in every match. Four full characters are loaded for every Arcade and Versus fight, with
  no disc access during the fight. There is no fallback to the cut-down partner: every team fits on every stage
  (checked for every team and stage combination, secret characters included).
- The arcade tag rules, taken from the game's Cross Over mode: tag with **HP + HK** (R1 + R2 by
  default), one life bar per character, only the benched character recovers red life, a knocked-out character is
  replaced by the partner, one round that ends when both characters of a team are down; time over goes to the
  team with more life. The CPU tags. Variable Counter and Variable Combination (team super) work as in the arcade.
  After a knock-out the music switches to the incoming character's theme.
- **EX super cancels**: with ARCADE BALANCE OFF (the default) tag battles chain a super into a different super, as
  the PlayStation game's own VERSUS did (two levels, the green background). ARCADE BALANCE ON follows the arcade.
- Sound for every character. Partners play their complete sound bank (in the original they only had a few assist
  sounds, so a tagged-in character was mostly silent). To fit four banks into sound memory on 2 MB, each sample has a rate
  of its own, chosen by how much of its sound a lower rate would lose.
<!-- BLOCK MSH-CALLS begin -->
- **Hyper-finish name calls**: after a KO by a hyper combo the announcer calls the hyper's name, on 2 MB too (1.2: only on
  8 MB). The call can stay silent when a team has a fighter who is also on the other side, or when the first KO falls in the last
  ten counts of the timer.
<!-- BLOCK MSH-CALLS end -->
- Speed. A rewritten sprite decoder and memory routines, plus decode-ahead: the next animation frames are
  unpacked while the game waits for the video frame. Every fighter uses the same sprite codec, DSM5. In a scene where both
  sides start their team hyper at once, 2.0 runs at 56 frames per second on average and 38 in its slowest second; 1.2 ran at 53
  and 29, 1.0 at 48 and 23 (Beetle PSX, 2 MB, the same inputs in all three).
- **Loading** (2 MB): a VERSUS fight in about 8.3 s instead of 14.4 s in 1.2, a rematch in 7.3 s instead of 13.5 s
  (SwanStation, real CD timing, from the last button press to the fight). Four large characters take about 2 s more. The game
  reads the first files while the VS animation plays and the partners' files during the fight's intro.
- Secret characters. Hold SELECT and confirm on a character: Akuma becomes Cyber-Akuma (solo, as in the
  arcade), and Blackheart, Hulk, Dhalsim, Bison, Omega Red and Spider-Man become Mech-Zangief, Dark Sakura,
  Shadow, U.S. Agent, Mephisto and Armored Spider-Man, as main or partner. Apocalypse: tap SELECT six times on
  Akuma, then confirm. No memory-card unlock needed.
<!-- BLOCK MSH-TRAINING begin -->
- **TRAINING**: START opens a new menu. 1P has both fighters, the dummy is alone.
  - The dummy stands, crouches, jumps, fights as the CPU or takes the second pad. It can guard, escape throws, roll out of a
    fall and answer with a chosen move after a guard, a hit or a knockdown.
  - Five recording slots. SELECT + SQUARE records, SELECT + CROSS plays back.
  - Displays: inputs, damage, frame data, hitboxes.
  - SELECT + DOWN goes back to the start positions, SELECT + LEFT / RIGHT goes to a corner, SELECT + UP swaps sides. SELECT
    alone is the taunt.
  - The settings last until the console is reset. TRAINING earns no achievements.
- **Command list**: TRIANGLE while a fight is paused, or the first row of the TRAINING menu. LEFT and RIGHT go through the
  fighters of the fight, UP and DOWN scroll.
<!-- BLOCK MSH-TRAINING end -->
- **START after a won match** skips the win quote and the map and loads the next fight (Arcade), or goes back to
  the select screen sooner (Versus). Opponents, stages, scores and the ending are the same as without it. "PRESS
  START BUTTON TO SHORT CUT" blinks after a win.
- **Achievements** built in: 53 achievements adapted from the RetroAchievements set by Lowsun, an ACHIEVEMENTS
  page in the main menu, a strip under the life bars when one unlocks, progress in its own memory card file.
  [The list](achievements.md).
<!-- BLOCK QR-SYNC begin -->
- SQUARE on the ACHIEVEMENTS page shows a QR code. A phone that reads it opens pepasoft.com, where the unlocks can be added
  to an account.
<!-- BLOCK QR-SYNC end -->
- **TEAM VERSUS** in the main menu, below VERSUS (it replaces VERSUS CPU). With one pad it plays like VERSUS CPU:
  the player who confirms it picks both teams and fights the CPU, at the OPTION difficulty.
  - **L2** on the character select opens **TEAM SETUP**: four seats (1ST and 2ND of each team), each taken by a
    controller or left to the CPU. Up to four players with a multitap in port 1 (found by itself), or two pads.
  - Control follows the character on point. The waiting player tags in with **R1 + R2**; a 1P-4P marker shows
    who controls the character on screen.
  - When no seat is left to a human, the CPU plays all four characters. START on any pad pauses.
  - START on the SHORT CUT notice after a match starts a rematch with the same teams.
  - Achievements do not count in TEAM VERSUS. ARCADE and VERSUS are unchanged.
- **HERO BATTLE** fights are tag battles: one round, tag with HP + HK, team supers, KO hand-over, the CPU tags.
  The mode's own flow (team selection, elimination, the bosses) is unchanged. Its third line, **NORIMARO**, is on
  the US disc but could never be selected; now it can.
- **RANDOM stage** on the VERSUS stage select, one step past the last stage (a "?" picture): a new stage for every
  fight.
  **Random character**: hold START on the character select, release to stop, then confirm.
- **EX OPTIONS** in the main menu, saved with the game's memory card save:
  - **STAGE ANIM** ON / OFF;
  - **ACHIEVEMENT POPUP** ON / OFF;
  - **ARCADE BALANCE** OFF / ON (default OFF): ON = the arcade's super meter gain, meter when blocking, counter hits and
    per-character defence, and Cyber-Akuma without the PlayStation's extra 1.5x damage;
  - **INFINITE SUPER METER** OFF / ON (default OFF): the meter drains as you use it, then refills to full (achievements do
    not unlock while it is ON);
  - **TAG** ON / OFF: OFF plays by the original game's rules ([below](#tag-off));
  - **ARCADE FRAMES** ON / OFF: OFF shows the disc's own animations. On 2 MB the row is there with TAG OFF;
  - **8MB MODE** ON / OFF, only on a machine with 8 MB of RAM: OFF plays the 2 MB game from the next fight on, without a
    reset. The "8MB" next to the version on the main menu follows it.
- **Norimaro** is selectable (he is complete on the US disc; only the links into his select-screen cell were cut),
  with an English ending text of our own. His Ultra Variety Private Memories hyper (QCF + KK) plays as in the
  Japanese game (21 hits, the bath tub, the "I WARNED YOU!" balloon), and his taunt shows the "AUTOGRAPH PLEASE!"
  balloon, in English.
- **Endings:** Mech-Zangief, Shadow and Dark Sakura play their Japanese ending scenes, with English text of our
  own.
- **Menus:** CROSS OVER is removed from the main menu (every mode is a tag mode now).
- **Boot cards:** the pepasoft logo (START or X skips it), then a notice that this is a free fan patch. The main menu shows the version, "TAG HACK 2.0".

## TAG OFF

With EX OPTIONS > TAG OFF the game plays by the rules of the original disc. Each side picks two fighters; the second one comes in
for the assist, the Variable Counter and the team hyper, and cannot be tagged in. A match has the rounds set in OPTION.

The fighters on point have the arcade's animation, on 2 MB too. Over the 23 fighters compared, the original disc has 6,675 of
the arcade's 9,890 frames and TAG OFF 9,126. On 2 MB a few teams with large files have room for fewer. The assist partners show
the frames of the disc on 2 MB.

## Arcade frames in tag battles

- An animation is restored completely or not at all, and is checked against the arcade data.
- With 8 MB: Cyclops, Captain America, Hulk, Wolverine, Shuma-Gorath, Omega Red, Spider-Man, Blackheart, Dhalsim, Zangief,
  Sakura, Norimaro, Cyber-Akuma, Mech-Zangief and Dark Sakura; a few frames for Ryu and Ken.
- With 2 MB there is room for a part of them, for about half of these fighters in a random team.
- Apocalypse, Chun-Li, M. Bison, Akuma, Dan and Shadow keep the port's frames.

## 8 MB

On a machine with 8 MB of RAM (emulator option, MiSTer, modified console) the image uses the extra memory:

- all four characters in the stock sprite format, kept in memory between fights, and sound effects at the disc's sample rate;
- the arcade frames above;
- voices streamed from the extra memory instead of sharing the sound chip's memory. About two thirds of them are the
  arcade's recordings (12 kHz instead of 3 to 9 kHz, at full length), converted at build time;
- the announcer's hyper-finish name calls;
- a rematch loads in about 6 s. A first fight takes about 10.5 s, 2 s longer than on 2 MB, because more data is read;
- "8MB" before the version line on the main menu.

Turning on 8 MB: "Enable 8MB RAM" in DuckStation or SwanStation, the 8 MB RAM option of the MiSTer PSX core, or a
hardware RAM mod on a console. Beetle PSX has no 8 MB mode.

## Input files

The arcade ROM set `mshvsf`, or one of its clones together with `mshvsf`. All of them give the same image.

*Marvel Super Heroes vs. Street Fighter (USA)* (SLUS-00793) as BIN/CUE, matching redump.org:

```
Marvel Super Heroes vs. Street Fighter (USA).bin
Size   552894048
SHA1   6e50ac0d4dfc5eaf2ddd0da3cabde19e0ec3721a
```

<!-- BLOCK JP-MSHVSF begin -->
Or *Marvel Super Heroes vs. Street Fighter: EX Edition (Japan)* (SLPS-01915), 552910512 bytes, SHA-1
`e1860afd5b4eea3041fd4ae7764586f5e5b8962d`. The menus confirm with CIRCLE, and the win quotes and endings stay in Japanese.
Norimaro is the disc's own. Both versions use the same achievements file on the memory card.

<!-- BLOCK JP-MSHVSF end -->
CHD, PBP, ECM and ISO must be converted back to BIN/CUE first. Other versions of the disc are refused.

The result is larger than the original disc (about 735 MB): character data is appended after the original data. It still
fits an 80-minute CD-R.

## Expected results

One image for 2 MB and 8 MB, the same with every arcade set:

| File | SHA-1 |
|---|---|
| `Marvel Super Heroes vs. Street Fighter (USA) [Tag Hack 2.0].bin` | `@@SHA1_MSHVSF@@` |
| `Marvel Super Heroes vs. Street Fighter - EX Edition (Japan) [Tag Hack 2.0].bin` | `@@SHA1_MSHVSF_JP@@` | <!-- LINE JP-MSHVSF -->

Both the web patcher and the command line check the result.

## Compatibility

<!-- BLOCK HW-MSHVSF begin -->
2.0 was tested in emulators (Beetle PSX with 2 MB, SwanStation with 2 MB and 8 MB) and on MiSTer (2 MB and 8 MB). 1.2 was
also tested on a real PlayStation (PSIO), PSP / PS Vita (Adrenaline), PS3 and a PS2 with OPL / POPStarter; those tests have
not been repeated with 2.0.

<!-- BLOCK HW-MSHVSF end -->
On a PS2 or PS3 the achievements switch off by themselves, and EX OPTIONS hides INFINITE SUPER METER and ACHIEVEMENT POPUP on
a PS2.
<!-- BLOCK MSH-CALLS begin -->
There the announcer's calls that are read during the fight stay silent.
<!-- BLOCK MSH-CALLS end -->
