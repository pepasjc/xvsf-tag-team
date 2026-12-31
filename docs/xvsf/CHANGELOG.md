# X-Men vs. Street Fighter Tag Team Hack: changelog

## 2.0 (2026)

One disc image for 2 MB and 8 MB, one-on-one fights with arcade frames, a training mode, command lists, shorter
loading, and fixes for the bugs reported on 1.5.

- **One disc image.** The 2 MB and the 8 MB image are now one. EX OPTIONS has a row **8MB MODE** on a machine with 8 MB: OFF
  plays the 2 MB game from the next fight on, without a reset.
- **The arcade ROM set is required** to build the image, also for a console with 2 MB.
- **TAG OFF** (EX OPTIONS): the rules of the original disc. Each side picks two fighters, the second one only assists, and a
  match has the rounds set in OPTION. The fighters on point have the arcade's animation frames on 2 MB and 8 MB: the eleven
  the port cut show 6,430 of the arcade's 7,114; the original disc has 2,907. On 2 MB a few teams have room for fewer.
- **ARCADE FRAMES** ON / OFF is now in EX OPTIONS on 2 MB as well, with TAG OFF.
- **TRAINING** has a new menu on START: dummy stance, guard, throw escape, recovery roll and stun, reversals with a chosen move,
  five recording slots, health and power, input display, damage, frame data, stun gauges, hitboxes, and shortcuts with SELECT
  for the position. [Overview](README.md#what-it-does).
- **Command list** of every fighter: a new row in the pause menu (START, then SELECT), between CONTINUE and KEY CONFIG, and
  the first row of the TRAINING menu. The PAUSE screen now says SELECT: MENU.
- **Loading** on 2 MB: 7.9 s instead of 12.9 s for a VERSUS fight. With 8 MB: about 12 s for the first fight and 5 to
  6.5 s for a rematch, instead of 18.7 s and 8 s. (SwanStation, real CD timing.)
- **Fewer slowdowns** on 2 MB: every fighter uses the sprite codec DSM5, and finished sprites go to the graphics chip while
  the CPU works on the rest. A scene full of supers runs at 53 frames per second on average and 37 in its slowest second
  (1.5: 47 and 25). It is still not 60 everywhere.
- The effects of supers have the disc's full detail in 92 % of all team pairings on 2 MB (1.5: 58 %).
- Voices on 2 MB: each sample has a sample rate of its own, instead of one limit for the whole sound bank.
- **Achievements**: a black strip under the life bars with a cup, the title and the points replaces the old popup. Titles have
  only letters and digits now, so number 22 is called "Tag You Are It". Goals and points did not change, and unlocks on the
  memory card are kept.
- **Achievement sync**: SQUARE on the ACHIEVEMENTS page shows a QR code that opens pepasoft.com on a phone, where the unlocks
  can be added to an account. The game asks once for the ID of the account and keeps it on the memory card.
- **The Japanese disc** (EX Edition, SLPS-01284) works too, with its own win quotes and endings.
- All EX OPTIONS rows are saved on the memory card.
- TEAM VERSUS: the win counter counts every match, also against the CPU, and START on the SHORT CUT notice gives a rematch with
  the same teams on the same stage (#34).
- Changed: a disc read that starts again no longer spoils the file it loads, and the wait before a sound bank has a limit
  (#24). One freeze at NOW LOADING is still open: see the known issue in [README](README.md#known-issue).
- Fixed: Cyclops lost his Saturn colours during Optic Blast (#32).
- Fixed: the sound of Akuma's Raging Demon repeated, and the game could stop (#33).
- Fixed: Code Red's sky and Mall Mayhem's stand with STAGE ANIM OFF (#34).
- Fixed: the bang of the NOW LOADING doors was cut off (#34).
- Fixed: Code Red's sky broke up when the ship had left the hangar and flew for a while. 1.5 had this too.
- Fixed, 8 MB: Rogue's POWER DRAIN. With the move she takes from M. Bison the game stopped for good, and Chun-Li's and Dhalsim's
  showed wrong frames (found in 1.4 while testing 2.0).
- Fixed: a memory card with achievements that was put in after power-on was not read, and the next unlock replaced the
  unlocks on it. The main menu now finds such a card within about 8 seconds and joins both.
- Version line TAG HACK 2.0.

## 1.5 (2026)

TEAM VERSUS with up to four players, faster loading, fewer slowdowns, the Sega Saturn's extra colours, and fixes for
the bugs reported on 1.4.

- Main menu: **TEAM VERSUS** replaces VERSUS CPU (same row, right below VERSUS MODE). Entered and played with one pad,
  it is the old VERSUS CPU: the player who confirms it picks both teams, the CPU plays the other side at the OPTION MODE
  difficulty.
  - **L2** on the character select opens **TEAM SETUP**: four seats (1ST and 2ND of each team), each taken by a
    controller or left to the CPU. Every pad has its own cursor and takes or leaves a seat with CROSS; L2 closes the
    panel. A multitap in port 1 is found by itself (up to four players); without one, two pads work.
  - In the fight the controller follows the character on point (tag, KO hand-over, variable counter). The waiting
    player tags in with R1 + R2; a 1P-4P marker shows who controls the character on screen.
  - When the last human leaves their seat, all four seats are CPU: pick the four characters and watch an AI-vs-AI
    match. START on any pad pauses.
  - Achievements do not count in TEAM VERSUS. ARCADE and VERSUS MODE are unchanged.
- **RANDOM stage**: on the VERSUS stage select, one step past the last stage (a "?" picture). It picks a new stage for
  every fight and stays selected. **Random character**: hold START on the character select; the cursor cycles through
  the characters while you hold it, release to stop, then confirm as usual. Secret characters are in the pool,
  bosses are not.
- **Sega Saturn extra colours**: the Saturn version's two extra colours for every character. On the character select
  hold SELECT and confirm with HP (R1) for the first, HK (R2) for the second. In TEAM VERSUS use SELECT + R2 for the
  second (L2 opens TEAM SETUP there). Apocalypse and Chun-Li's alternate costume have none. When the other side already
  plays the same character in that colour you get the next one, as on the Saturn.
- **Faster loading.** 2 MB: a VERSUS fight loads in about 12.9 s instead of 17.9 s (1.4); the game reads compressed
  copies of the stage, VS screen, effects and character code, and reads the battle's first files while the VS
  animation plays (the animation is unchanged; the jingle plays from sound memory). 8 MB: the files every fight needs
  stay in memory; a rematch takes about 8.0 s, then 5.4 s, instead of about 12.6 s. (SwanStation, real CD timing.)
- **Fewer slowdowns**: sprite decoding that used to block a frame now runs in the idle time before the screen refresh
  (first stage of the new speed engine).
- **INFINITE SUPER METER** works like the game's own option: the meter drains as you use it, then refills to full.
  Not in TRAINING, as in the original.
- **ARCADE BALANCE ON**: the team super only with QCF + HP + HK and the Variable Counter only with HP + HK, as on the
  arcade. OFF keeps the PlayStation inputs.
- Fixed: the stage name lost letters when the stage was confirmed on the VERSUS stage select (#11).
- Fixed: M. Bison's team super graphics glitch as the second character (#24).
- Fixed: a life bar glow that stayed on screen (#10).
- Fixed: a white loading screen after a fast SHORT CUT (#7).
- Fixed: the main menu ran slowly and the intro (Ryu / Cyclops) stopped animating after a battle, TRAINING, an ARCADE
  run or the attract demo (#24, #8; also in 1.4).
- Fixed: the title screen and the intro stalled every few seconds while the achievements looked for a memory card;
  the card is only read on the main menu now.
- PS2 (OPL / POPStarter): achievements switch themselves off, as on the PS2 / PS3 BIOS; EX OPTIONS hides INFINITE
  SUPER METER there.
- Boot card: the new pepasoft logo; START or X skips it.
- One or two players in ARCADE and VERSUS MODE, as in the original game; up to four in TEAM VERSUS with a multitap.
- Version line TAG HACK 1.5.
- 8 MB: every 1.5 feature, plus a per-match file cache and the battle's files read during the VS animation.

## 1.4 (2026)

A VERSUS CPU mode, an EX OPTIONS menu, cut arcade content restored, and fixes.

- Main menu: **VERSUS CPU**, right below VERSUS MODE. The player who confirms it (controller 1 or 2) picks both
  teams; the other side is played by the CPU, at the difficulty set in OPTION MODE. VERSUS MODE itself is
  unchanged (two players). Achievements do not count in VERSUS CPU.
- Main menu: **EX OPTIONS** (not saved, reset at power-on):
  - ARCADE BALANCE OFF / ON (moved here from OPTION MODE; still saved with the OPTION MODE memory-card save).
  - STAGE ANIM FULL / OFF: OFF stops the animated stage objects, which saves time in heavy scenes.
  - ACHIEVEMENT POPUP ON / OFF.
  - INFINITE SUPER METER OFF / ON (default OFF): every fighter's meter stays full, both teams; achievements do not
    unlock while it is ON.
  - 8 MB: ARCADE FRAMES ON / OFF is an EX OPTIONS row now; OPTION MODE is the stock screen again.
- Apocalypse's pre-fight dialogue from the Japanese arcade version is back, with an English text we wrote
  (drawn with the game's font, taken from your disc).
- The chemical plant explodes on the first knock-out, as in the arcade (the stage changes in the middle of the
  fight).
- PERFECT needs the whole team undamaged, as in the arcade (it was given when only the last character standing
  was undamaged).
- 8 MB: Storm, Gambit and Juggernaut no longer stand still in their idle pose; Juggernaut's walk forward is
  animated again. Every restored animation is now checked against the arcade data and restored completely or not at
  all (Gambit, Magneto and two of Storm's animations mixed arcade and PlayStation frames in 1.3).
- Achievement "Last One Standing" now needs the win to come from your second character after your first pick was
  knocked out (it also unlocked when the second pick had been knocked out).
- Removed the 1.1 decode-ahead predictor routine: it had nothing left to predict since 1.2 and could in rare
  cases jump into memory that another part of the game had reused.
- One or two players, as in the original game: there is no multitap support.
- Version line TAG HACK 1.4.

## 1.3 (2026)

Fixes for the bugs reported on 1.2, a faster after-match flow, an ARCADE BALANCE option and built-in achievements.

- A team super or variable counter with HP + HK held no longer tags the incoming character back out when the
  buttons are released: a tag needs a new press.
- The life-bar portrait follows the character on point after a tag.
- Arcade played from controller 2: the Apocalypse fight loads both of your characters in full, and tagging works.
  With 8 MB this one fight uses the 2 MB loader (the port's frames).
- START after a won match skips the win quote, the grid and the VS screen and loads the next fight (Arcade), or
  goes back to the select screen sooner (Versus). The free movement after the KO moved from START to SELECT.
- OPTION MODE: ARCADE BALANCE (default OFF, saved on the memory card). OFF = the PlayStation rules as before; ON =
  the arcade's rules: half the super meter gain, no super chaining. See [balance.md](balance.md).
- Built-in achievements: 28 achievements, an ACHIEVEMENTS page in the main menu, popups, their own memory card
  file, and notices when the card is missing or full. They switch themselves off on a PS2 or PS3 and wherever
  something else uses their memory. See [achievements.md](achievements.md).
- Boot card: "Follow me @pepasjc". Version line TAG HACK 1.3 (on 8 MB, "8MB" on the line below).
- Web patcher: no options any more (disc, optionally the arcade ROM set, build); English and Brazilian Portuguese.
  The command-line builder keeps the advanced options.

## 1.2 (2026)

- Partners load their full sound bank: a tagged-in or replacement character has all its voices and
  sound effects (before, most were silent).
- The tag voices play (they were silent on the PS1 for every character), as do Juggernaut's KO scream,
  Wolverine's throw sound and an Akuma voice that were missing from the fight banks.
- 2 MB: teams of four different characters fit by lowering some sample rates, never below the port's
  lowest. 8 MB: the disc's sample rates for almost every team, and Wolverine's tag voice from the arcade set.
- 8 MB: the menu could show the version of a previously played build after a MiSTer core reload; the
  8 MB module is now always read from the disc at boot.
- The builder and web patcher contain no code from the game: the few original instructions the patch
  keeps are taken from the disc at build time.

## 1.1 (2026)

- Much faster on a stock 2 MB console: the sprite engine is rewritten in optimised MIPS. Walking, normals
  and most specials run at full speed with four characters loaded; supers slow down far less.
- 8 MB: characters are decoded during loading, so supers with restored frames are much smoother.
- After a team super or a variable counter, the partner who came in stays on point, as in the arcade.
- Fixed: specials and supers did not work after a variable counter.
- The fight against your partner after Apocalypse is one on one: one life bar per side, no tag,
  one round (issue #1).
- New boot card: a notice that this is a free fan patch. The first card shows only PEPA SOFT HOUSE.
- The builder and web patcher no longer need a compiler.

## 1.0.1 (2026)

- Fixes a freeze on real PlayStation hardware: with the image built with restored frames, a stock 2 MB
  console could hang while loading the character select screen. The check for 8 MB of RAM no longer
  writes anything when the memory is mirrored 2 MB. Emulators and the MiSTer were not affected.
- Version line reads TAG HACK 1.0.1.

## 1.0 (2026)

First release.

- Tag team on a stock 2 MB console: four full characters, tag with HP + HK, two life bars per side,
  regeneration on the bench only, KO replacement, single-round matches, the CPU tags, tag against
  Apocalypse, the incoming character's theme after a KO, arcade difficulty ramp and timer speed,
  modern default buttons.
- Restored animation frames for 8 MB machines, built from the user's arcade ROM set: eleven characters,
  the select screen, some common effects; ARCADE FRAMES ON / OFF in OPTION MODE.
- Shorter loading with 8 MB: characters and the select-screen files stay in memory between fights.
- Builder (command line) and web patcher with reproducible results.
