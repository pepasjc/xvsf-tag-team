# Marvel Super Heroes vs. Street Fighter Tag Team Hack: changelog

## 2.0 (2026)

One disc image for 2 MB and 8 MB, one-on-one fights with arcade frames, a training mode, command lists, shorter loading, and
fixes for the bugs reported on 1.2.

- **One disc image.** The 2 MB and the 8 MB image are now one. EX OPTIONS has a row **8MB MODE** on a machine with 8 MB: OFF
  plays the 2 MB game from the next fight on, without a reset.
- **The arcade ROM set is required** to build the image, also for a console with 2 MB.
- **TAG OFF** (EX OPTIONS): the rules of the original disc. Each side picks two fighters, the second one assists, and a match
  has the rounds set in OPTION. The fighters on point have the arcade's animation frames on 2 MB and 8 MB: 9,126 of the
  arcade's 9,890 over 23 fighters, where the original disc has 6,675. On 2 MB a few teams have room for fewer.
- **Arcade frames on 2 MB in tag battles**, where a team leaves room: about half of the fighters that have restored animations
  get a part of them. **ARCADE FRAMES** ON / OFF is in EX OPTIONS on 2 MB as well, with TAG OFF.
<!-- BLOCK MSH-TRAINING begin -->
- **TRAINING** has a new menu on START: dummy stance, guard, throw escape and recovery roll, reversals with a chosen move, five
  recording slots, health and power, input display, damage, frame data, hitboxes, and shortcuts with SELECT for the position.
  [Overview](README.md#what-it-does). It earns no achievements any more; up to 1.2 the combo ones could be earned there. The dummy
  has no partner, so the second pick, whose cursor was missing (#36), is gone.
- **Command list** of every fighter: TRIANGLE while a fight is paused, or the first row of the TRAINING menu. SELECT in the
  pause still opens the game's own choices.
<!-- BLOCK MSH-TRAINING end -->
<!-- BLOCK MSH-CALLS begin -->
- **Hyper-finish name calls on 2 MB**: after a KO by a hyper combo the announcer calls the hyper's name again. Silent on 2 MB
  since 1.0. Exceptions are listed in the [README](README.md#what-it-does).
<!-- BLOCK MSH-CALLS end -->
- **Loading** on 2 MB: 8.3 s instead of 14.4 s for a VERSUS fight, 7.3 s instead of 13.5 s for a rematch. (SwanStation, real CD
  timing.)
- **Fewer slowdowns** on 2 MB: every fighter uses the sprite codec DSM5, and finished sprites go to the graphics chip while
  the CPU works on the rest. Two team hypers at once run at 56 frames per second on average and 38 in the slowest second (1.2:
  53 and 29). It is still not 60 everywhere.
- Voices on 2 MB: each sample has a sample rate of its own, instead of one limit for the whole sound bank.
- **Achievements**: a black strip under the life bars with a cup, the title and the points replaces the old popup. Titles have
  only letters and digits now, so many changed: see [the list](achievements.md). Goals and points did not change, and unlocks
  on the memory card are kept.
<!-- BLOCK QR-SYNC begin -->
- **Achievement sync**: SQUARE on the ACHIEVEMENTS page shows a QR code that opens pepasoft.com on a phone, where the unlocks
  can be added to an account. The game asks once for the ID of the account and keeps it on the memory card.
<!-- BLOCK QR-SYNC end -->
<!-- BLOCK JP-MSHVSF begin -->
- **The Japanese disc** (EX Edition, SLPS-01915) works too, with its own win quotes and endings.
<!-- BLOCK JP-MSHVSF end -->
- All EX OPTIONS rows are saved on the memory card.
- Changed: a disc read that starts again no longer spoils the file it loads.
- Fixed: with STAGE ANIM OFF the hit flashes of three level 3 supers (Dark Sakura, Cyber-Akuma, Shadow) stayed on the screen
  for the rest of the round (#35).
- Fixed: after a battle and a return to the main menu, the closing sound of NOW LOADING was noise or silent (#36).
- Fixed: a memory card with achievements that was put in after power-on was not read, and the next unlock replaced the
  unlocks on it. The main menu now finds such a card within about 8 seconds and joins both.
- Version line TAG HACK 2.0.

## 1.2 (2026)

TEAM VERSUS with up to four players, EX super cancels back, HERO BATTLE as tag battles, Norimaro's hyper and three
Japanese endings restored, faster loading, and fixes for the bugs reported on 1.1.

- Main menu: **TEAM VERSUS** replaces VERSUS CPU (same row, right below VERSUS). Entered and played with one pad, it is
  the old VERSUS CPU: the player who confirms it picks both teams, the CPU plays the other side at the OPTION
  difficulty.
  - **L2** on the character select opens **TEAM SETUP**: four seats (1ST and 2ND of each team), each taken by a
    controller or left to the CPU. Every pad has its own cursor and takes or leaves a seat with CROSS; L2 closes the
    panel. A multitap in port 1 is found by itself (up to four players); without one, two pads work.
  - In the fight the controller follows the character on point (tag, KO hand-over, variable counter). The waiting
    player tags in with R1 + R2; a 1P-4P marker shows who controls the character on screen.
  - When the last human leaves their seat, all four seats are CPU: pick the four characters and watch an AI-vs-AI
    match. START on any pad pauses.
  - START on the SHORT CUT notice after a TEAM VERSUS match starts a rematch with the same teams (#26).
  - On Apocalypse's stage the music switches to the incoming character's theme after a KO, as on every other stage.
  - Achievements do not count in TEAM VERSUS. ARCADE and VERSUS are unchanged.
- **EX super cancels** (#26): with ARCADE BALANCE OFF (the default) tag battles chain a super into a different super
  as the PlayStation game's own VERSUS did (two levels, the green background). ARCADE BALANCE ON follows the arcade, as
  before.
- **HERO BATTLE** fights are tag battles: one round, tag with HP + HK, team supers, KO hand-over, the CPU tags. The
  mode's own flow (team selection, elimination, the bosses) is unchanged. Its third line, **NORIMARO**, is on the US
  disc but could never be selected; now it can.
- **Achievements**: seven new ones for HERO BATTLE (53 in all). Unlocks already on your memory card are kept.
- **Norimaro**: his Ultra Variety Private Memories hyper (QCF + KK) as in the Japanese game (21 hits, the bath tub,
  the "I WARNED YOU!" balloon) and his taunt's "AUTOGRAPH PLEASE!" balloon, in English.
- **Endings**: Mech-Zangief, Shadow and Dark Sakura play their Japanese ending scenes, with English text of our own.
- **RANDOM stage**: on the VERSUS stage select, one step past the last stage (a "?" picture). It picks a new stage for
  every fight and stays selected. **Random character**: hold START on the character select; the cursor cycles through
  the characters while you hold it, release to stop, then confirm as usual.
- **INFINITE SUPER METER** works like the game's own option: the meter drains as you use it, then refills to full.
- **ARCADE BALANCE ON**: Cyber-Akuma no longer takes the PlayStation's extra 1.5x damage (the arcade has none).
- TRAINING: the HUD shows the dummy's partner too (#26).
- **Faster loading** (2 MB): a VERSUS fight loads in about 14.4 s instead of 17.0 s, a rematch in 13.5 s instead of
  16.1 s: stages and the face graphics are read compressed, each character in one read. (SwanStation, real CD timing.)
- PS2 (OPL / POPStarter): fixed the freeze at the fight intro. Achievements switch themselves off there, as on the
  PS2 / PS3 BIOS, and EX OPTIONS hides INFINITE SUPER METER and ACHIEVEMENT POPUP.
- Boot card: the new pepasoft logo; START or X skips it.
- One or two players in ARCADE and VERSUS, as in the original game; up to four in TEAM VERSUS with a multitap.
- Version line TAG HACK 1.2.
- **8 MB** (with an arcade set, or `--ram8`): every 1.2 feature above (TEAM VERSUS, RANDOM, the HERO BATTLE tag rules
  and achievements, EX super cancels, the restored Norimaro hyper and taunt, the three endings), plus
  - **hyper-finish name calls**: after a KO by a hyper combo the announcer calls the hyper's name again (silent since
    1.0; streamed from the extra memory; the 2 MB image has no sound memory left for them);
  - faster loading: a first fight in about 19.6 s instead of 24.5 s, a rematch in 5.8 s instead of 8.3 s.

## 1.1 (2026)

A VERSUS CPU mode, an EX OPTIONS menu, Norimaro, the arcade's balance as an option, and fixes for the bugs reported
on 1.0. The 8 MB images get the same, plus streamed voices, about two thirds of them the arcade's recordings.

- Main menu: **VERSUS CPU**, right below VERSUS. The player who confirms it (controller 1 or 2) picks both
  teams; the other side is played by the CPU, at the difficulty set in OPTION. VERSUS itself is unchanged (two
  players). Achievements do not count in VERSUS CPU.
- Main menu: **EX OPTIONS** (not saved, reset at power-on):
  - STAGE ANIM ON / OFF: OFF stops the animated stage objects, which saves time in heavy scenes.
  - ACHIEVEMENT POPUP ON / OFF.
  - **ARCADE BALANCE** OFF / ON, default OFF. OFF keeps the PlayStation rules; ON plays by the arcade's rules for
    super meter gain, the meter gained when blocking, counter hits and each character's defence.
  - **INFINITE SUPER METER** OFF / ON, default OFF: ON keeps every fighter's super meter full (both teams, CPU
    included). Achievements do not unlock while it is ON.
- **Norimaro** is selectable: he is complete on the US disc, only the links into his select-screen cell were cut.
  His ending gets an English text we wrote (the US disc has a copy of Dan's line there).
- The SPEED METER is no longer an option (OPTION and the pause menu are the stock screens again).
- Fixed: a freeze after beating the final boss in Arcade when the partner was on point at the knock-out (2 MB and
  8 MB). The main character is now put back on point before the ending scene loads; in that case only the partner
  appears in the post-fight dialogue.
- Sprite data packed by frame group: a little less slowdown in heavy scenes.
- Loader: a latent issue found in the Marvel vs. Capcom port (stale data copied at battle start) is fixed here too.
- One or two players, as in the original game: there is no multitap support.
- Version line TAG HACK 1.1.
- **8 MB** (with an arcade set, or `--ram8`): the same 1.1 game, plus
  - streamed voices: voices are streamed from the extra memory into the sound chip as they play, so they no
    longer compete with the effects for its memory; with an arcade set about two thirds of the voice samples
    (all that match an arcade sample) are the arcade's recordings (12 kHz instead of 3 to 9 kHz, at their full length), converted at build time;
  - restored frames as in 1.0, now checked against the arcade data animation by animation (fixed: Blackheart's walk
    forward and back mixed arcade and PlayStation frames); ARCADE FRAMES is no longer an option (always on with
    8 MB);
  - fixed: losing to the final boss, continuing and picking a team again hung on the loading screen (8 MB only).
- 8 MB: fixed a freeze when loading the next fight in emulators using a recompiler (SwanStation/DuckStation),
  GitHub #23.

## 1.0 (2026)

First release.

- Every Arcade, Versus and Training match is a 2-on-2 tag battle with four full characters on a stock 2 MB
  PlayStation; every team fits on every stage, with no fallback to the cut-down partner.
- The arcade tag rules of the game's Cross Over mode: tag with HP + HK, a life bar per character, red-life
  recovery on the bench only, KO hand-over, one round, Variable Counter and Variable Combination, a CPU that tags,
  the incoming character's theme after a KO.
- Every character plays its full sound bank, partners included; voices at the disc's sample rate.
- Rewritten sprite decoder and memory routines, decode-ahead; SPEED METER option.
- Secret characters by holding SELECT (Apocalypse: SELECT six times on Akuma); no unlock needed.
- Training mode with tag teams on both sides.
- START after a won match skips the win quote and the map.
- Built-in achievements: 46, adapted from the RetroAchievements set by Lowsun.
- CROSS OVER removed from the main menu; boot cards; version line TAG HACK 1.0.
- Built with an arcade ROM set, on 8 MB: all characters in the stock sprite format, kept in memory between fights,
  sound effects at the disc's sample rate, restored animation frames and ARCADE FRAMES ON / OFF.
- Built by the same web patcher and command-line builder as the X-Men vs. Street Fighter hack.
