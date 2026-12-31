# X-Men vs. Street Fighter: Tag Team Hack (PlayStation)

**Version 2.0**, 2026, by pepa

[![X-Men vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/aVJAqBGNwyk/maxresdefault.jpg)](https://youtu.be/aVJAqBGNwyk)

Capcom's PlayStation port of X-Men vs. Street Fighter could not keep four characters in memory, so the partner
became an assist and the arcade's tag system was cut. This hack restores the full 2-on-2 tag team on a stock
console, and brings back animation frames the port cut from the arcade game. A machine with 8 MB of RAM (modded
console, MiSTer or emulator) has room for more of them. The same disc image runs on both.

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
- A rewritten sprite engine. In a scene where one side throws a super every 2.5 seconds, 2.0 runs at 53 frames per second
  on average and 37 in its slowest second; 1.5 ran at 47 and 25, 1.0 at 35 and 16 (Beetle PSX, 2 MB, the same inputs in
  all three). Every fighter uses the same sprite codec, DSM5.
- **Loading**: a VERSUS fight loads in about 7.9 s instead of 12.9 s in 1.5 (SwanStation, 2 MB, real CD timing, from the
  last button press to the fight). The game reads more files while the VS animation plays, and most of the partners' files
  during the fight's intro.
- Every character has its full set of voices and sound effects, partners included, and the tag voices play. On
  2 MB, teams of four different characters use lower sample rates to fit. Each sample has a rate of its own, chosen by how
  much of its sound a lower rate would lose.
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
  - The win counter counts every match, also against the CPU. START on the SHORT CUT notice gives a rematch with the same
    teams on the same stage.
  - Achievements do not count in TEAM VERSUS. ARCADE and VERSUS MODE are unchanged.
- **TRAINING**: START opens a new menu. 1P has both fighters, the dummy is alone.
  - The dummy stands, crouches, jumps, fights as the CPU or takes the second pad. It can guard, escape throws, roll out of a
    fall and answer with a chosen move after a guard, a hit or a knockdown.
  - Five recording slots. SELECT + SQUARE records, SELECT + CROSS plays back.
  - Displays: inputs, damage, frame data, stun gauges, hitboxes.
  - SELECT + DOWN goes back to the start positions, SELECT + LEFT / RIGHT puts the dummy at the wall, SELECT + UP swaps
    sides. SELECT alone is the taunt.
  - The settings last until the console is reset. TRAINING earns no achievements.
- **Command list**: START pauses a fight, SELECT opens the pause menu, and COMMAND LIST is its second row. In TRAINING it
  is the first row of the menu. LEFT and RIGHT go through the fighters of the fight, UP and DOWN scroll.
- **RANDOM stage** on the VERSUS stage select, one step past the last stage (a "?" picture): a new stage for every
  fight.
  **Random character**: hold START on the character select, release to stop, then confirm. Secret
  characters are in the pool, bosses are not.
- **Sega Saturn extra colours**: the Saturn version's two extra colours for every character. Hold SELECT on the
  character select and confirm with HP (R1) for the first, HK (R2) for the second; in TEAM VERSUS, SELECT + R2
  gives the second. Apocalypse and Chun-Li's alternate costume have none.
- **EX OPTIONS** in the main menu, saved on the memory card with the game's other options:
  - **ARCADE BALANCE** OFF / ON (default OFF): OFF keeps the PlayStation rules; ON plays by the arcade's rules, with half
    the super meter gain, no super chaining, the team super only with QCF + HP + HK and the Variable Counter only with
    HP + HK. [Details](balance.md).
  - **STAGE ANIM** FULL / OFF: OFF stops the animated stage objects.
  - **ACHIEVEMENT POPUP** ON / OFF.
  - **INFINITE SUPER METER** OFF / ON (default OFF): the meter drains as you use it, then refills to full (not
    in TRAINING); achievements do not unlock while it is ON.
  - **TAG** ON / OFF: OFF plays by the original game's rules ([below](#tag-off)).
  - **ARCADE FRAMES** ON / OFF: OFF shows the disc's own animations. On 2 MB the row is there with TAG OFF.
  - **8MB MODE** ON / OFF, only on a machine with 8 MB of RAM: OFF plays the 2 MB game from the next fight on, without a
    reset. The "8MB" next to the version on the main menu follows it.
- Apocalypse's pre-fight dialogue from the Japanese arcade version, with an English text we wrote.
- The chemical plant explodes on the first knock-out, as in the arcade.
- PERFECT needs the whole team undamaged, as in the arcade.
- Achievements built in: 28 achievements written for the tag hack, an ACHIEVEMENTS page in the main menu,
  a strip under the life bars when one unlocks, progress in a separate memory card file, and a notice when there is no
  usable card. [The list](achievements.md).
- SQUARE on the ACHIEVEMENTS page shows a QR code. A phone that reads it opens pepasoft.com, where the unlocks can be added
  to an account.
- **Boot cards**: the pepasoft logo (START or X skips it), then a notice that this is a free fan patch. The main menu shows the version, "TAG HACK 2.0".

## TAG OFF

With EX OPTIONS > TAG OFF the game plays by the rules of the original disc. Each side picks two fighters; the second one comes in
for the Variable Counter and the team super, and cannot be tagged in. Life recovers as on the original disc, and a match has the
rounds set in OPTION.

The fighters on point have the arcade's animation, on 2 MB too. The port cut frames of eleven fighters: Wolverine, Cyclops,
Storm, Rogue, Gambit, Sabretooth, Juggernaut, Magneto, Dhalsim, Zangief and Cammy. The original disc has 2,907 of the
arcade's 7,114 frames for them, TAG OFF shows 6,430. Juggernaut is complete (559 frames instead of 113), Magneto has 671
of 989. On 2 MB about one team in twenty has room for fewer. The partners show the frames of the disc on 2 MB.

## Arcade frames in tag battles

- An animation is restored completely or not at all, and is checked against the arcade data.
- With 8 MB: Wolverine, Cyclops, Storm, Rogue, Gambit (partly), Sabretooth, Juggernaut, Magneto (partly), Dhalsim, Zangief,
  Cammy, three Ryu sprites, the character select screen and some common effects.
- With 2 MB four full fighters leave little room: about one fighter in 25 gets restored animations, nearly always a partner.
- Ken, Chun-Li, M. Bison, Akuma, Charlie and Apocalypse keep the port's frames.

## 8 MB

- The arcade frames above, and sound at the disc's sample rates for almost every team, plus Wolverine's tag voice from the
  arcade set.
- The files every fight needs stay in memory: a first fight loads in about 12 s and a rematch in 5 to 6.5 s. The 8 MB
  image of 1.5 took about 18.7 s and 8 s (SwanStation).
- The main menu shows "8MB".

Turning on 8 MB: "Enable 8MB RAM" in DuckStation or SwanStation, the 8 MB RAM option of the MiSTer PSX core, or a
hardware RAM mod on a console.

Short stops of the whole picture on MiSTer: the PSX core halts the console while the SD card is late with disc data. The core's
option "Pause when CD slow" set to Off prevents it.

## Known issue

On a PlayStation with PSIO and 2 MB of RAM, development builds of 2.0 stopped at NOW LOADING three times after START had left
the attract demo. The cause is not known yet, and it did not happen in emulators or on MiSTer. Press START on the title screen
instead of during the demo. If the game stops there, reset the console.

## Input files

An arcade ROM set: `xmvsf` (Euro 961004), `xmvsfu` (USA 961023) or `xmvsfu1d`. The two US sets in split form need the zip of
their parent `xmvsf` as well.

*X-Men vs. Street Fighter (USA)* (SLUS-00627) as BIN/CUE, matching redump.org:

```
X-Men vs. Street Fighter (USA).bin
Size   392393568
SHA1   c04bf74422c7e1cbb3b961528c38cd67b656856a
```

Or *X-Men vs. Street Fighter: EX Edition (Japan)* (SLPS-01284), 392762832 bytes, SHA-1
`3a5d5503a9a92a01fddb7be55b8e3aee0b636692`. The menus confirm with CIRCLE, and the win quotes and endings stay in Japanese. The
CPU is easier than in the US version, as in the Japanese arcade game. Both versions use the same achievements file on the
memory card.

Convert a `.chd` back first: `chdman extractcd -i game.chd -o game.cue`. Other versions of the disc are not supported.

## Expected results

One image for 2 MB and 8 MB, about 501 MB. The arcade sets differ a little, so there are two results for each disc:

| File | Arcade set | SHA-1 |
|---|---|---|
| `X-Men vs. Street Fighter (USA) [Tag Hack 2.0].bin` | `xmvsfu` | `9e969d6f1604f0f9a05ecf47734641ee5d8aced6` |
| `X-Men vs. Street Fighter (USA) [Tag Hack 2.0].bin` | `xmvsf` or `xmvsfu1d` | `d00485142177c5354fbf659b3ec3f86dbd09e01c` |
| `X-Men vs. Street Fighter - EX Edition (Japan) [Tag Hack 2.0].bin` | `xmvsfu` | `1f068b2fc6ba07912dd0a0cfc5f230326340694d` |
| `X-Men vs. Street Fighter - EX Edition (Japan) [Tag Hack 2.0].bin` | `xmvsf` or `xmvsfu1d` | `18399976ea3167d1711a9da505cb8f7871b4fcfb` |

Both the web patcher and the command line check the result.

## Compatibility

2.0 was tested in emulators (Beetle PSX with 2 MB, SwanStation with 2 MB and 8 MB) and on MiSTer (2 MB and 8 MB), and
development builds on a PlayStation with PSIO. 1.5 was also tested on PSP / PS Vita (Adrenaline), PS3 and a PS2 with OPL /
POPStarter; those tests have not been repeated with 2.0.

On a PS2 or PS3 the achievements switch off by themselves, and EX OPTIONS hides INFINITE SUPER METER on a PS2.
