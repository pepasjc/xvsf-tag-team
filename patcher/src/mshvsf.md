# Side panel of the patcher page (patcher/make.py reads the sections below; "## " = heading, "- " = item)

## intro: Which games
- **X-Men vs. Street Fighter** (USA, SLUS-00627): tag hack 1.5.
- **Marvel Super Heroes vs. Street Fighter** (USA, SLUS-00793): tag hack 1.2.
- **Marvel vs. Capcom** (USA, SLUS-01059): tag hack 1.1.
- The page recognises the game from the files on your disc and checks the exact dump by its SHA-1. Other releases (Japan, Europe), already patched images and altered dumps are refused, with the reason.

## mshvsf: What this does
- Arcade and Versus play as a tag-team game: two full characters per side, with the arcade tag rules of the game's Cross Over mode.
- Tag with **HP + HK** (R1 + R2 by default). A life bar per character; regeneration on the bench only; a knocked-out character is replaced by the partner and the round ends when both are down.
- Every character in a battle plays its complete sound bank (partners included), rebuilt from your disc.
- Training mode uses the tag rules too, and its HUD shows the dummy's partner. The secret characters are picked by holding SELECT (Apocalypse: SELECT six times on Akuma).
- **HERO BATTLE** fights are tag battles too (one round, tags, team supers, the CPU tags); the mode's own flow is unchanged. Its third line, **NORIMARO**, is on the US disc but could never be selected; now it can.
- START after a won match skips the win quote and the map.
- **TEAM VERSUS** in the main menu (below VERSUS), in place of VERSUS CPU. With one pad it plays like VERSUS CPU: the player who picks it chooses both teams and fights the CPU. **L2** on the character select opens TEAM SETUP: four seats, each taken by a controller or left to the CPU. Up to four players with a multitap in port 1, or two with two pads. Control follows the character on point, and the waiting player tags in with R1 + R2. START on the SHORT CUT notice after a match gives a rematch with the same teams.
- **EX super cancels**: with ARCADE BALANCE OFF (the default) tag battles chain a super into a different super, as the PlayStation game's own VERSUS did.
- **RANDOM stage** ("?" on the VERSUS stage select, a new stage every fight) and a **random character** (hold START on the character select).
- **EX OPTIONS** in the main menu: STAGE ANIM, ACHIEVEMENT POPUP, ARCADE BALANCE (the arcade's meter and defence rules, default OFF; ON also drops the PlayStation's extra damage on Cyber-Akuma) and INFINITE SUPER METER (default OFF; the meter drains as you use it, then refills; achievements do not unlock while it is ON).
- **Norimaro** is selectable, with an English ending text we wrote, and has his Ultra Variety Private Memories hyper and his "AUTOGRAPH PLEASE!" taunt balloon as in the Japanese game.
- Mech-Zangief, Shadow and Dark Sakura play their Japanese ending scenes, with English text we wrote.
- Faster loading: a VERSUS fight loads in about 14.4 s instead of 17.0 s, a rematch in 13.5 s instead of 16.1 s.
- Most character sprites use a new codec (DSM2) that decodes faster.
- The CROSS OVER entry of the main menu is gone (this mode replaces it); the version line on the main menu shows the build. Boot cards: the pepasoft logo (START or X skips it), then a notice that this is a free fan patch.

## mshvsf: Restored frames (optional, 8 MB)
- With an arcade ROM set, the image also carries animation frames the PlayStation port dropped, rebuilt from the arcade sprites at build time.
- The 8 MB image has every 1.2 feature. Its voices are streamed from the extra memory, and about two thirds of them are the arcade's recordings (12 kHz instead of 3 to 9 kHz, at full length), converted at build time from the ROM set. Every restored animation is checked against the arcade data (restored completely or not at all).
- After a KO by a hyper combo the announcer calls the hyper's name again (only on 8 MB: the 2 MB image has no sound memory left for it).
- Faster loading on 8 MB: a first fight in about 19.6 s instead of 24.5 s, a rematch in 5.8 s instead of 8.3 s.
- They are used only when the machine has 8 MB of RAM (DuckStation / SwanStation: Settings → Console → Enable 8MB RAM). The main menu then shows “8MB”. On a 2 MB console the same image plays as the normal tag hack.

## mshvsf: Achievements
- Built in: 53 achievements, adapted from the RetroAchievements set by Lowsun, seven of them for HERO BATTLE. An ACHIEVEMENTS page in the main menu, unlock popups, progress saved on the memory card. Unlocks already on your card are kept.
- Achievements do not count in TEAM VERSUS.
- On a PS2 (also with OPL / POPStarter) or PS3 they switch themselves off and the game runs as usual.

## mshvsf: Compatibility
- Tested on a real PlayStation (PSIO), MiSTer (2 MB and 8 MB), PSP / PS Vita (Adrenaline) and in emulators. PS3 (tested): runs, achievements switch off automatically.
- PS2 with OPL / POPStarter (tested): the freeze at the fight intro is fixed in 1.2. Achievements switch off, and EX OPTIONS hides INFINITE SUPER METER and ACHIEVEMENT POPUP.

## mvc: What this does
- Every Arcade and Versus match is a real 2-on-2 tag battle with four different, complete characters plus a special partner (assist), on a stock 2 MB PlayStation.
- Tag with **HP + HK** (R1 + R2 by default). One life bar per character, red-life recovery on the bench, a knocked-out character is replaced by the partner. The CPU tags at about the arcade's rate.
- **Special partners (assists)** in every tag battle: EX OPTIONS ASSISTS ROULETTE (the arcade's roulette), NORMAL (pick from the grid, offered before every ARCADE fight) or OFF. Shadow and Sentinel are picked by pressing DOWN on Iceman and Colossus. TRAINING: assists are unlimited, as in the original game.
- **Onslaught is playable** in Versus and Arcade, with his own ending.
- **Variable Cross** (Duo Team Attack): your real tag partner joins the attack. It plays its own theme, then the joining partner's; a match always ends on the winner's theme.
- Every partner and assist plays its own sound bank.
- **TEAM VERSUS** in the main menu (below VERSUS), in place of VERSUS CPU. With one pad it plays like VERSUS CPU: the player who picks it chooses both teams and fights the CPU. **L2** on the character select opens TEAM SETUP: four seats, each taken by a controller or left to the CPU. Up to four players with a multitap in port 1, or two with two pads. Control follows the character on point, and the waiting player tags in with R1 + R2.
- **RANDOM stage** on the VERSUS stage select and a **random character** (hold START on the character select).
- **EX OPTIONS** in the main menu, saved with the game's memory card save: STAGE ANIM, INTRO, ACHIEVEMENT POPUP, ASSISTS, ARCADE BALANCE (default OFF; ON: the arcade's meter gain when blocking, its red-life minimum and its yellow life bars; OFF: the PlayStation's hyper-into-hyper cancels) and INFINITE SUPER METER (default OFF; the meter drains as you use it, then refills; achievements do not unlock while it is ON).
- Faster loading: each character is one disc read, about 17.2 s per VERSUS load instead of 21.1 s.
- Fixed in 1.1: War Machine's War Destroyer freeze, Onslaught's first form freezing after the KO with SHORT CUT, a CPU Onslaught knocked out off his own stage shaking forever, the stage select locked with a playable Onslaught.
- Boot cards: the pepasoft logo (START or X skips it), then a notice that this is a free fan patch. The main menu shows the version line.

## mvc: 8 MB (optional)
- Give the page an arcade ROM set you own (`mvsc`) and the image also carries the 8 MB loader. On a machine with 8 MB of RAM it adds arcade animation frames (checked against the arcade data animation by animation), full-resolution effects and character intros, and arcade voices streamed at full quality.
- Faster loading on 8 MB: a first VERSUS fight in about 13.0 s instead of 28.5 s, a rematch in 6.1 s instead of 13.3 s.
- 8 MB of RAM: DuckStation / SwanStation: Settings → Console → Enable 8MB RAM, or the 8 MB RAM option of the MiSTer PSX core. The main menu then shows “8MB”, and EX OPTIONS has ARCADE FRAMES ON / OFF in place of INTRO. On a 2 MB console the same image plays exactly like the 2 MB image.

## mvc: Achievements
- Built in: 75 achievements adapted from the RetroAchievements set by SherryBirkin, an ACHIEVEMENTS page in the main menu, popups, progress in its own memory card file.
- Achievements do not count in TEAM VERSUS. On a PS2 (also with OPL / POPStarter) or PS3 they switch themselves off.

## mvc: Compatibility
- Tested on a real PlayStation (PSIO), MiSTer and in emulators (Beetle PSX, SwanStation 2 MB and 8 MB).
- PS2 / PS3: TEAM VERSUS shows on the main menu; on the PS2 / PS3 BIOS assists are off and EX OPTIONS hides ASSISTS. PS2 with OPL / POPStarter (tested): the freeze at the fight intro is fixed in 1.1; EX OPTIONS hides INFINITE SUPER METER and ACHIEVEMENT POPUP and keeps ASSISTS.
