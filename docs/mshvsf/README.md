# Marvel Super Heroes vs. Street Fighter: Tag Team Hack (PlayStation)

**Version 1.2**, 2026, by pepa

[![Marvel Super Heroes vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/ms0N8HAE9A0/maxresdefault.jpg)](https://youtu.be/ms0N8HAE9A0)

On the PlayStation, Marvel Super Heroes vs. Street Fighter only lets you tag in CROSS OVER mode, where both teams
are the same two characters. In Arcade and Versus the partner is a cut-down assist. This hack makes every Arcade,
Versus and Training match a 2-on-2 tag battle with four different, complete characters, on a stock 2 MB
PlayStation.

How to build the image: [README](../../README.md#how-to-patch). Other pages: [changelog](CHANGELOG.md),
[achievements](achievements.md), [how the patch works](technical.md), [engine reference](engine.md).

## What it does

- 2v2 tag in every match. Four full characters are loaded for every Arcade, Versus and Training fight, with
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
  sounds, so a tagged-in character was mostly silent). Voices keep the disc's sample rate; to fit four banks into
  sound memory, some sound effects use a lower one on 2 MB.
- Speed. A rewritten sprite decoder and memory routines, plus decode-ahead: the next animation frames are
  unpacked while the game waits for the video frame. Typical teams run at full speed in normal play. On 2 MB most
  character sprites use a faster codec (DSM2), and the older one, still used for a few characters, decodes about
  30% faster.
- **Faster loading** (2 MB): a VERSUS fight in about 14.4 s instead of 17.0 s in 1.1, a rematch in 13.5 s instead
  of 16.1 s (SwanStation, real CD timing). Stages and the face graphics are read compressed, each character in one
  read.
- Secret characters. Hold SELECT and confirm on a character: Akuma becomes Cyber-Akuma (solo, as in the
  arcade), and Blackheart, Hulk, Dhalsim, Bison, Omega Red and Spider-Man become Mech-Zangief, Dark Sakura,
  Shadow, U.S. Agent, Mephisto and Armored Spider-Man, as main or partner. Apocalypse: tap SELECT six times on
  Akuma, then confirm. No memory-card unlock needed.
- **Training mode:** the dummy picks a partner like you do, and training uses the tag rules. The HUD shows the
  dummy's partner too.
- **START after a won match** skips the win quote and the map and loads the next fight (Arcade), or goes back to
  the select screen sooner (Versus). Opponents, stages, scores and the ending are the same as without it. "PRESS
  START BUTTON TO SHORT CUT" blinks after a win.
- **Achievements** built in: 53 achievements adapted from the RetroAchievements set by Lowsun, an ACHIEVEMENTS
  page in the main menu, popups, progress in its own memory card file. [The list](achievements.md).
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
- **EX OPTIONS** in the main menu (not saved; reset at power-on): **STAGE ANIM** ON / OFF, **ACHIEVEMENT POPUP**
  ON / OFF, **ARCADE BALANCE** OFF / ON (default OFF; ON = the arcade's super meter gain, meter when blocking,
  counter hits and per-character defence, and Cyber-Akuma without the PlayStation's extra 1.5x damage) and
  **INFINITE SUPER METER** OFF / ON (default OFF): the meter drains as you use it, then refills to full
  (achievements do not unlock while it is ON).
- **Norimaro** is selectable (he is complete on the US disc; only the links into his select-screen cell were cut),
  with an English ending text of our own. His Ultra Variety Private Memories hyper (QCF + KK) plays as in the
  Japanese game (21 hits, the bath tub, the "I WARNED YOU!" balloon), and his taunt shows the "AUTOGRAPH PLEASE!"
  balloon, in English.
- **Endings:** Mech-Zangief, Shadow and Dark Sakura play their Japanese ending scenes, with English text of our
  own.
- **Menus:** CROSS OVER is removed from the main menu (every mode is a tag mode now).
- **Boot cards:** the pepasoft logo (START or X skips it), then a notice that this is a free fan patch. The main menu shows the version, "TAG HACK 1.2".

## 8 MB

Give the patcher your arcade ROM set too (`mshvsf`, or a clone such as `mshvsfu` together with `mshvsf`;
every supported set gives the same frames) and the image carries the 8 MB loader. On a machine with 8 MB of RAM
(emulator option, MiSTer, modified console) it then uses the extra memory:

- all four characters in the stock sprite format (none of the slower encodings), kept in memory between fights for
  shorter loading, and sound effects at the disc's sample rate;
- animation frames the PlayStation port dropped, rebuilt from the arcade graphics at build time (every restored
  animation is checked against the arcade data: an animation is restored completely or not at all);
- voices: the character and announcer voices are streamed from the extra memory instead of sharing the sound
  chip's memory, and with an arcade set about two thirds of them are the arcade's recordings (12 kHz instead of 3 to 9 kHz, at full
  length), converted at build time;
- **hyper-finish name calls**: after a KO by a hyper combo the announcer calls the hyper's name again (silent since
  1.0; the 2 MB image has no sound memory left for them);
- faster loading: a first fight in about 19.6 s instead of 24.5 s, a rematch in 5.8 s instead of 8.3 s;
- "8MB" before the version line on the main menu.

The 8 MB images have every 1.2 feature (EX OPTIONS, TEAM VERSUS, RANDOM, Norimaro, the HERO BATTLE tag rules and achievements, EX super cancels, ARCADE BALANCE, INFINITE SUPER METER, the 1.2 restorations).

Restored frames by character:

- Restored: Cyclops, Captain America, Hulk, Wolverine, Shuma-Gorath, Omega Red, Spider-Man, Blackheart,
  Dhalsim, Zangief, Sakura, Norimaro, Cyber-Akuma, Mech-Zangief and Dark Sakura; a few frames for Ryu and Ken.
- Not restored: Apocalypse, Chun-Li, M. Bison, Akuma, Dan, Shadow.

On a 2 MB console the same image plays as the normal tag hack. The image built from the disc alone always plays as
the 2 MB hack. The command-line builder can also make an image with the 8 MB loader but without an arcade set
(`--ram8`).

Turning on 8 MB: "Enable 8MB RAM" in DuckStation or SwanStation, the 8 MB RAM option of the MiSTer PSX core, or a
hardware RAM mod on a console. Beetle PSX has no 8 MB mode.

## Input disc

*Marvel Super Heroes vs. Street Fighter (USA)* (SLUS-00793) as BIN/CUE, matching redump.org:

```
Marvel Super Heroes vs. Street Fighter (USA).bin
Size   552894048
SHA1   6e50ac0d4dfc5eaf2ddd0da3cabde19e0ec3721a
```

CHD, PBP, ECM and ISO must be converted back to BIN/CUE first. Japanese and European discs are refused.

The result is larger than the original disc (about 671 MB, 64 minutes; a little more with restored frames):
character data is appended after the original data. It still fits an 80-minute CD-R.

## Expected results

With the default options (the web patcher's result):

```
Marvel Super Heroes vs. Street Fighter (USA) [Tag Hack 1.2].bin    SHA1  e50ade3665e4930302160f7ca6c16030648dac3a
Marvel Super Heroes vs. Street Fighter (USA) [Tag Hack 1.2 + Restored Frames].bin
  with mshvsf                                                       SHA1  04751ce66e1108a048aa3f27482dc9808739d6d4
```

Command line: the 8 MB loader without an arcade set (`--ram8`, "[Tag Hack 1.2 8 MB]"; stock voices, streamed) `1f4d9208433ccc5d77bf5bea290986d8e009de58`.

## Compatibility

Tested on a real PlayStation (PSIO), MiSTer (2 MB and 8 MB), PSP / PS Vita (Adrenaline) and in emulators
(Beetle PSX, SwanStation). PS3 (tested): runs, achievements switch off automatically; PS2: tested with OPL /
POPStarter and in emulation with a PS2 BIOS (same behaviour, and EX OPTIONS hides INFINITE SUPER METER and
ACHIEVEMENT POPUP).
