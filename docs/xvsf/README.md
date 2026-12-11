# X-Men vs. Street Fighter: Tag Team Hack (PlayStation)

**Version 1.5**, 2026, by pepa

[![X-Men vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/aVJAqBGNwyk/maxresdefault.jpg)](https://youtu.be/aVJAqBGNwyk)

Capcom's PlayStation port of X-Men vs. Street Fighter could not keep four characters in memory, so the partner
became an assist and the arcade's tag system was cut. This hack restores the full 2-on-2 tag team on a stock
console. With 8 MB of RAM (modded console, MiSTer or emulator) and your CPS2 ROM set, it also restores the
arcade animation frames the port cut.

How to build the image: [README](../../README.md#how-to-patch). Other pages: [changelog](CHANGELOG.md),
[achievements](achievements.md), [ARCADE BALANCE](balance.md), [how the patch works](architecture.md),
[engine reference](engine.md).

## What it does

- All four characters loaded in full, no disc access during a fight.
- Tag at any time with **HP + HK**: the partner jumps in with an attack and takes over, with its full move set.
- One life bar per character; only the benched character recovers red life.
- A knocked-out character is replaced by its partner. One round; the match ends when both characters of a team
  are down.
- The CPU tags on its own, using the arcade logic. Tagging also works against Apocalypse, from either controller.
- After a team super or a variable counter, the partner who came in stays on point.
- The fight against your partner after Apocalypse is one on one.
- Music switches to the incoming character's theme after a KO.
- Arcade difficulty ramp and timer speed.
- Default buttons: HP = R1, HK = R2, three punches = L1, three kicks = L2 (tag = R1 + R2). KEY CONFIG still
  changes them.
- A rewritten sprite engine: full speed in normal play, with far less slowdown in supers. Sprite decoding that
  used to block a frame runs in the idle time before the screen refresh.
- **Faster loading**: a VERSUS fight loads in about 12.9 s instead of 17.9 s in 1.4 (SwanStation, real CD
  timing). The game reads compressed copies of the stage, VS screen, effects and character code, and reads the
  battle's first files while the VS animation plays.
- Every character has its full set of voices and sound effects, partners included, and the tag voices play. On
  2 MB, teams of four different characters use slightly lower sample rates to fit.
- START after a won match skips the win quote, the character grid and the VS screen and loads the next fight
  (Arcade), or goes back to the select screen sooner (Versus). "PRESS START BUTTON TO SHORT CUT" blinks while it
  is available. The free movement after the KO is on **SELECT** now.
- **TEAM VERSUS** in the main menu, below VERSUS MODE (it replaces VERSUS CPU). With one pad it plays like VERSUS
  CPU: the player who confirms it picks both teams and fights the CPU, at the OPTION MODE difficulty.
  - **L2** on the character select opens **TEAM SETUP**: four seats (1ST and 2ND of each team), each taken by a
    controller or left to the CPU. Up to four players with a multitap in port 1 (found by itself), or two pads.
  - Control follows the character on point. The waiting player tags in with **R1 + R2**; a 1P-4P marker shows
    who controls the character on screen.
  - When no seat is left to a human, the CPU plays all four characters. START on any pad pauses.
  - Achievements do not count in TEAM VERSUS. ARCADE and VERSUS MODE are unchanged.
- **RANDOM stage** on the VERSUS stage select, one step past the last stage (a "?" picture): a new stage for every
  fight.
  **Random character**: hold START on the character select, release to stop, then confirm. Secret
  characters are in the pool, bosses are not.
- **Sega Saturn extra colours**: the Saturn version's two extra colours for every character. Hold SELECT on the
  character select and confirm with HP (R1) for the first, HK (R2) for the second; in TEAM VERSUS, SELECT + R2
  gives the second. Apocalypse and Chun-Li's alternate costume have none.
- **EX OPTIONS** in the main menu (reset at power-on, except ARCADE BALANCE):
  - **ARCADE BALANCE** (saved with the OPTION MODE memory-card save): OFF keeps the PlayStation rules exactly as
    before; ON plays by the arcade's rules, with half the super meter gain, no super chaining, the team super
    only with QCF + HP + HK and the Variable Counter only with HP + HK.
    [Details](balance.md).
  - **STAGE ANIM** FULL / OFF: OFF stops the animated stage objects.
  - **ACHIEVEMENT POPUP** ON / OFF.
  - **INFINITE SUPER METER** OFF / ON (default OFF): the meter drains as you use it, then refills to full (not
    in TRAINING); achievements do not unlock while it is ON.
- Apocalypse's pre-fight dialogue from the Japanese arcade version, with an English text we wrote.
- The chemical plant explodes on the first knock-out, as in the arcade.
- PERFECT needs the whole team undamaged, as in the arcade.
- Achievements built in: 28 achievements written for the tag hack, an ACHIEVEMENTS page in the main menu,
  popups, progress in a separate memory card file, and a notice when there is no usable card.
  [The list](achievements.md).
- **Boot cards**: the pepasoft logo (START or X skips it), then a notice that this is a free fan patch. The main menu shows the version, "TAG HACK 1.5".

## Restored frames (8 MB)

- Every 1.5 feature of the 2 MB image.
- Restored: Wolverine, Cyclops, Storm, Rogue, Gambit (partly), Sabretooth, Juggernaut, Magneto (partly),
  Dhalsim, Zangief, Cammy, three Ryu sprites, the character select screen and some common effects.
- Not restored: Ken, Chun-Li, M. Bison, Akuma, Charlie, Apocalypse.
- Used only when 8 MB is present: the main menu shows "8MB", and EX OPTIONS gets **ARCADE FRAMES ON / OFF**. On
  a 2 MB console the same image plays as the normal tag hack.
- 1.4: Storm, Gambit and Juggernaut have their arcade standing animation again, and Juggernaut his walk forward.
  Every restored animation is checked against the arcade data: it is restored completely or not at all (animations
  that cannot be restored completely keep the PlayStation's frames).
- The files every fight needs stay in memory, and the battle's files are read during the VS animation: a rematch
  takes about 8.0 s, then 5.4 s, instead of about 12.6 s.
- Sound at the disc's sample rates for almost every team, plus Wolverine's tag voice from the arcade set.
- Supported arcade sets: `xmvsf` (Euro 961004), `xmvsfu` (USA 961023), `xmvsfu1d` (with its parent `xmvsf`).

Turning on 8 MB: "Enable 8MB RAM" in DuckStation or SwanStation, the 8 MB RAM option of the MiSTer PSX core, or a
hardware RAM mod on a console.

## Input disc

*X-Men vs. Street Fighter (USA)* (SLUS-00627) as BIN/CUE, matching redump.org:

```
X-Men vs. Street Fighter (USA).bin
Size   392393568
SHA1   c04bf74422c7e1cbb3b961528c38cd67b656856a
```

Convert a `.chd` back first: `chdman extractcd -i game.chd -o game.cue`. Other regions are not supported.

## Expected results

With the default options (the web patcher's result):

```
X-Men vs. Street Fighter (USA) [Tag Hack 1.5].bin          SHA1  8ef304de1cac2ca85a0a708cf7f68c2fd4a80433
X-Men vs. Street Fighter (USA) [Tag Hack 1.5 + Restored Frames].bin
  with xmvsfu (+ xmvsf)                                    SHA1  a83e8939799dce8cf0b73142783bad8f2fb68a55
```

Both the web patcher and the command line check the result. Other command-line options have their own reference
hashes (`builder/data/known.json`).

## Compatibility

Tested on a real PlayStation (PSIO), MiSTer (2 MB and 8 MB), PSP / PS Vita (Adrenaline) and in emulators
(Beetle PSX, SwanStation). PS3 (tested): runs, achievements switch off automatically; PS2: tested with OPL /
POPStarter and in emulation with a PS2 BIOS (same behaviour, and EX OPTIONS hides INFINITE SUPER METER).
