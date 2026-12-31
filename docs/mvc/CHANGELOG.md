# Marvel vs. Capcom Tag Team Hack: changelog

## 2.0 (2026)

One disc image for 2 MB and 8 MB, one-on-one fights with arcade frames, a training mode, command lists, shorter loading, and
fixes for the bugs reported on 1.1.

- **One disc image.** The 2 MB and the 8 MB image are now one. EX OPTIONS has a row **8MB MODE** on a machine with 8 MB: OFF
  plays the 2 MB game from the next fight on, without a reset.
- **The arcade ROM set is required** to build the image, also for a console with 2 MB.
- **TAG OFF** (EX OPTIONS): the rules of the original disc. The select screen asks for a normal or a special partner, and a
  second fighter only comes in for assists and team attacks. In ARCADE the CPU has second fighters again, and the Duo team
  attack has its portraits and music back.
- **Arcade frames with TAG OFF**: 12,440 of the 14,442 animation steps the port cut are back with 8 MB, and on 2 MB when both
  sides take a special partner. On 2 MB with a second fighter it is 4,648 or 1,291, depending on the team. **ARCADE FRAMES**
  ON / OFF is in EX OPTIONS on 2 MB as well, with TAG OFF.
- **CAMERA ZOOM** in EX OPTIONS, default OFF: ON brings back the original game's zoom on throws and strong hits. DYNAMIC MODE
  in OPTION has to be ON too, as it is by default.
- **TRAINING** has a new menu on START: dummy stance, CPU level, guard, throw escape and recovery roll, reversals with a chosen
  move, five recording slots, health and power, input display, damage, frame data, hitboxes, and shortcuts with SELECT for the
  position. [Overview](README.md#what-it-does). It earns no achievements any more; up to 1.1 the combo ones could be earned
  there.
- **Command list** of every fighter: a new row in the pause menu (START, then SELECT), between CONTINUE and KEY CONFIG, and
  the first row of the TRAINING menu. The PAUSE screen now says SELECT: MENU.
- **Loading** on 2 MB: 9.9 s instead of 17.2 s for a VERSUS fight. (SwanStation, real CD timing.)
- **Fewer slowdowns** on 2 MB: every fighter uses the sprite codec DSM5. A scene with hypers from both sides runs at 58 frames
  per second on average and 54 in its slowest second (1.1: 54 and 47). It is still not 60 everywhere.
- Effects on 2 MB: a fighter's effects are at full resolution where the team leaves room, otherwise at half as before.
- Voices on 2 MB: each sample has a sample rate of its own, instead of one limit for a whole sound level.
- **Achievements**: a black strip under the life bars with a cup, the title and the points replaces the old popup. Titles have
  only letters and digits now, so 21 of them changed: see [the list](achievements.md). Goals and points did not change, and
  unlocks on the memory card are kept.
- **Achievement sync**: SQUARE on the ACHIEVEMENTS page shows a QR code that opens pepasoft.com on a phone, where the unlocks
  can be added to an account. The game asks once for the ID of the account and keeps it on the memory card.
- **The Japanese disc** (EX Edition, SLPS-02368) works too, with its own win quotes and endings.
- Fixed: unlocked achievements were lost after a failed card read, an interrupted write, a changed card, or when a mode was
  started before the card had answered (#40).
- Fixed: a memory card that was put in after power-on was not found, so unlocks were not saved on it.
- Fixed: the console could stop in a fight or after START at the end of a match, and with 8 MB at NOW LOADING after START to
  the next opponent (#40).
- Fixed: with 8 MB the game could stop while the next fight was loading.
- Fixed: with 8 MB the game stopped after a lost ARCADE fight, on the way back to the select screen (#38).
- Fixed: the music of the win quote screen in ARCADE was wrong or silent when the match was not cut short with START (#31).
- Fixed: wrong graphics in Chun-Li's air hyper, and wrong colours of stage 8 at sunset and after a rematch with START
  (#37).
- Fixed: with Onslaught as a player character the game stopped on stage 8 when the clock reached 60.
- Fixed: the game stopped when Onslaught turned into a copy of his opponent while the opponent's partner was fighting.
- ARCADE BALANCE ON: Onslaught no longer wins back life while he fights, as on the arcade (#37).
- Version line TAG HACK 2.0.

## 1.1 (2026)

TEAM VERSUS with up to four players, much faster loading on 8 MB, the music fixed, and fixes for the bugs reported on
1.0.

- Main menu: **TEAM VERSUS** replaces VERSUS CPU (same row). Entered and played with one pad, it is the old VERSUS
  CPU: the player who confirms it picks both teams, the CPU plays the other side at the OPTION difficulty.
  - **L2** on the character select opens **TEAM SETUP**: four seats (1ST and 2ND of each team), each taken by a
    controller or left to the CPU. Every pad has its own cursor and takes or leaves a seat with CROSS; L2 closes the
    panel. A multitap in port 1 is found by itself (up to four players); without one, two pads work.
  - In the fight the controller follows the character on point (tag, KO hand-over, Variable Cross). The waiting
    player tags in with R1 + R2; a 1P-4P marker shows who controls the character on screen.
  - When the last human leaves their seat, all four seats are CPU: pick the four characters and watch an AI-vs-AI
    match. START on any pad pauses.
  - START after a match (quick continue) keeps both teams' assists (#25).
  - Achievements do not count in TEAM VERSUS. ARCADE and VERSUS are unchanged.
- **RANDOM stage**: on the VERSUS stage select, one step past the last stage. It picks a new stage for every fight and
  stays selected. **Random character**: hold START on the character select; the cursor cycles through the characters
  while you hold it, release to stop, then confirm as usual.
- **Faster loading.** 2 MB: each character is one disc read instead of several: about 17.2 s per VERSUS load instead
  of 21.1 s. 8 MB: the select music plays from memory, so the drive reads your characters while you are still on the
  select screen, and the files every fight needs stay in memory: a first VERSUS fight in about 13.0 s instead of
  28.5 s, a rematch in 6.1 s instead of 13.3 s. (SwanStation, real CD timing.)
- **Music**: Variable Cross plays its own theme, then the joining partner's theme (#25); a match always ends on the
  winner's theme (it was silent or the loser's partner's theme when the last KO came during the KO music fade).
- **Assists**: ASSISTS NORMAL shows the SPECIAL PARTNER picker before every ARCADE fight, starting on your current
  assist (#25); ROULETTE runs before every ARCADE fight. Shadow and Sentinel can be picked by pressing DOWN on Iceman
  and Colossus, as in the EX Edition. TRAINING: assists are unlimited again, as in the original game, and pad 1 picks
  the dummy's assist too.
- **ARCADE BALANCE ON**: the arcade's yellow life bars, and in-fight transformations (Mech-Zangief, Onslaught, ...) no
  longer carry into the next match (#21). **ARCADE BALANCE OFF**: the PlayStation's hyper-into-hyper (EX super) cancels
  work again.
- **INFINITE SUPER METER** works like the game's own option: the meter drains as you use it, then refills to full.
- Fixed: War Machine's War Destroyer freeze in some assist battles (#25).
- Fixed: Onslaught's first form freezing after the KO with SHORT CUT (#25).
- Fixed: playable Onslaught's hyper showing a white background on normal stages (#13).
- Fixed: the VERSUS stage select locked to Onslaught's stage with a playable Onslaught (#14).
- Fixed: a CPU Onslaught knocked out away from his own stage (VERSUS CPU / TEAM VERSUS) shook on the spot forever; he
  now goes down and the match ends (#28).
- Fixed: the Arcade card tree showed the wrong faces for some CPU teams (#20).
- SHORT CUT shows the opponent's loading art again.
- PS2 / PS3: TEAM VERSUS shows on the main menu (#18); on the PS2 / PS3 BIOS assists are off and EX OPTIONS hides
  ASSISTS (#17). PS2 (OPL / POPStarter): fixed the freeze at the fight intro; achievements switch themselves off, EX
  OPTIONS hides INFINITE SUPER METER and ACHIEVEMENT POPUP and keeps ASSISTS.
- Boot card: the new pepasoft logo; START or X skips it.
- One or two players in ARCADE and VERSUS, as in the original game; up to four in TEAM VERSUS with a multitap.
- Version line TAG HACK 1.1.
- 8 MB (with the arcade set `mvsc`): every 1.1 feature, plus the faster loading above. On a 2 MB console the same
  image plays exactly like the 2 MB image.

## 1.0 (2026)

First release.

- Tag battles in every Arcade and Versus match: four different, complete characters, tag with HP + HK, one life
  bar per character, red-life recovery on the bench, KO hand-over. The CPU tags at about the arcade's rate.
- Special partners (assists) in every tag battle; EX OPTIONS ASSISTS ROULETTE (default, with the arcade's button
  codes) / NORMAL / OFF.
- Onslaught playable in Versus and Arcade, with his own ending.
- Variable Cross (Duo Team Attack) with your tag partner; the cut-in screen is skipped.
- VERSUS CPU in the main menu.
- EX OPTIONS, saved with the game's memory card save: STAGE ANIM, INTRO, ACHIEVEMENT POPUP, ASSISTS, ARCADE BALANCE,
  INFINITE SUPER METER.
- 75 built-in achievements adapted from the RetroAchievements set by SherryBirkin.
- Full sound banks for partners and assists, with a voice clarity and loudness correction.
- PS3 / PS2: achievements, assists and the VERSUS CPU row switch off automatically.
- 8 MB (with the arcade set `mvsc`): arcade animation frames, full-resolution effects and intros, characters cached
  between fights, streamed arcade voices. On 2 MB the same image plays like the 2 MB image.
- One or two players: no multitap support. Version line TAG HACK 1.0.
