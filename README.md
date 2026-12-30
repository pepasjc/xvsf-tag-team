# Tag Team Hacks for Capcom's versus games (PlayStation)

by pepa, 2026

Capcom treated us PlayStation fans really poorly, releasing crippled versions of all their CPS2 fighting games. The
Saturn got a really good port, and even the N64 got a nice fan port, so I thought the PlayStation deserved better.

These patches restore the full 2-on-2 tag team to the PlayStation ports, on a stock console: four complete
characters in every match, tag at any time, the arcade rules.

How it was made (memory layout, speed work and the hardest bugs): **[Making of the Tag Team Hacks](https://youtu.be/MMOk-eOUVok)**.

## New in 2.0

[2.0 trailer](@@URL_TRAILER_20@@)

- **One disc image per game**, for consoles with 2 MB and with 8 MB of RAM. With 8 MB, EX OPTIONS has a row **8MB MODE**:
  OFF plays the 2 MB game from the next fight on, without a reset.
- **TAG OFF** in EX OPTIONS: the rules of the original games, with an assist partner, and animation frames of the arcade
  games that the original discs lack, on 2 MB too.
- **TRAINING** has a new menu on START: dummy behaviour, reversals, five recording slots, input display, damage, frame
  data and hitboxes.
- **Command list** of every fighter: TRIANGLE while a fight is paused, or the first row of the TRAINING menu.
- **Achievements** show as one strip under the life bars: a cup, the title and the points.
<!-- BLOCK QR-SYNC begin -->
- **Achievement sync**: SQUARE on the ACHIEVEMENTS page shows a QR code. A phone that reads it opens pepasoft.com, where
  the unlocks can be added to an account. The console itself sends nothing.
<!-- BLOCK QR-SYNC end -->
- **Shorter loading and fewer slowdowns** on 2 MB (table below). Every fighter uses the same sprite codec, DSM5.
- Every EX OPTIONS row is saved on the memory card.
- Fixes for the bugs reported on the last versions: see the changelogs.

Loading a VERSUS fight on 2 MB, from the last button press to the fight (SwanStation, real CD timing):

| Game | Last version | 2.0 |
|---|---|---|
| X-Men vs. Street Fighter | 12.9 s (1.5) | 7.9 s |
| Marvel Super Heroes vs. Street Fighter | 14.4 s (1.2) | 8.3 s |
| Marvel vs. Capcom | 17.2 s (1.1) | 9.9 s |

Frame rate on 2 MB in a scene full of supers, the same inputs in both versions (Beetle PSX, 60 is full speed):

| Game | Last version, average / slowest second | 2.0 |
|---|---|---|
| X-Men vs. Street Fighter | 47 / 25 | 53 / 37 |
| Marvel Super Heroes vs. Street Fighter | 53 / 29 | 56 / 38 |
| Marvel vs. Capcom | 54 / 47 | 58 / 54 |

## X-Men vs. Street Fighter Tag Team Hack 2.0

[![X-Men vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/aVJAqBGNwyk/maxresdefault.jpg)](https://youtu.be/aVJAqBGNwyk)

- Four full characters, tag with HP + HK, two life bars per side, KO hand-over, a CPU that tags, every character's
  voices and sound effects.
- TEAM VERSUS for up to four players with a multitap, with CPU partners or CPU against CPU.
- The Sega Saturn's extra colours, RANDOM stage and random character, Apocalypse's pre-fight dialogue, the chemical plant
  exploding on the first KO, the arcade's PERFECT rule, START skips the end of a won match, 28 achievements.
- EX OPTIONS: ARCADE BALANCE, STAGE ANIM, ACHIEVEMENT POPUP, INFINITE SUPER METER, TAG, ARCADE FRAMES, 8MB MODE.
- With 8 MB of RAM: arcade animation frames in tag battles too.

Features and hashes: **[docs/xvsf](docs/xvsf/README.md)** ·
[changelog](docs/xvsf/CHANGELOG.md) · [achievements](docs/xvsf/achievements.md) ·
[how it works](docs/xvsf/architecture.md)

## Marvel Super Heroes vs. Street Fighter Tag Team Hack 2.0

[![Marvel Super Heroes vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/ms0N8HAE9A0/maxresdefault.jpg)](https://youtu.be/ms0N8HAE9A0)

- Every Arcade and Versus match is a 2-on-2 tag battle with four different, full characters, with the tag rules of the
  game's Cross Over mode. Every team fits on every stage. HERO BATTLE is played as tag battles too.
- TEAM VERSUS for up to four players with a multitap, EX super cancels with ARCADE BALANCE OFF, RANDOM stage and random
  character, secret characters without unlocking, 53 achievements.
- Norimaro selectable, with his Japanese hyper and taunt balloon, and the Japanese endings of Mech-Zangief, Shadow and
  Dark Sakura, in English.
<!-- BLOCK MSH-CALLS begin -->
- The announcer calls the hyper's name after a KO by a hyper combo, now on 2 MB too.
<!-- BLOCK MSH-CALLS end -->
- EX OPTIONS: STAGE ANIM, ACHIEVEMENT POPUP, ARCADE BALANCE, INFINITE SUPER METER, TAG, ARCADE FRAMES, 8MB MODE.
- With 8 MB of RAM: more arcade animation frames in tag battles, characters kept loaded between fights, and about two
  thirds of the voices from the arcade's recordings (12 kHz instead of 3 to 9 kHz).

Features and hashes: **[docs/mshvsf](docs/mshvsf/README.md)** ·
[changelog](docs/mshvsf/CHANGELOG.md) · [achievements](docs/mshvsf/achievements.md) ·
[how it works](docs/mshvsf/technical.md)

## Marvel vs. Capcom Tag Team Hack 2.0

[![Marvel vs. Capcom Tag Hack trailer](https://img.youtube.com/vi/Rak99vGtD7g/maxresdefault.jpg)](https://youtu.be/Rak99vGtD7g)

- Every Arcade and Versus match is a 2-on-2 tag battle with four different, full characters plus a special
  partner (assist): ROULETTE (the arcade's roulette), NORMAL or OFF.
- Onslaught playable, Variable Cross (Duo Team Attack) with the tag partner, a CPU that tags, full sound banks
  for partners and assists, 75 achievements.
- TEAM VERSUS for up to four players with a multitap, RANDOM stage and random character.
- TAG OFF brings back the original question after each pick: normal partner or special partner.
- EX OPTIONS: STAGE ANIM, INTRO, ACHIEVEMENT POPUP, ASSISTS, ARCADE BALANCE, INFINITE SUPER METER, TAG, ARCADE FRAMES,
  8MB MODE.
- With 8 MB of RAM: arcade animation frames in tag battles too, all effects at full resolution, arcade voices.

Features and hashes: **[docs/mvc](docs/mvc/README.md)** ·
[changelog](docs/mvc/CHANGELOG.md) · [achievements](docs/mvc/achievements.md) ·
[how it works](docs/mvc/architecture.md)

## How to patch

You need two files: the **disc image** and the **arcade ROM set** of the same game. Since 2.0 the arcade set is required,
also for a console with 2 MB: animation frames, effects and voices come from it. No patched game is distributed. The
patcher makes the patched image on your computer and recognises the game by itself.

| Game | Arcade ROM set (zip) |
|---|---|
| X-Men vs. Street Fighter | `xmvsfu`, `xmvsf` or `xmvsfu1d` |
| Marvel Super Heroes vs. Street Fighter | `mshvsf` or one of its clones |
| Marvel vs. Capcom | `mvsc` or one of its clones |

A clone in split form (`xmvsfu`, `mshvsfu`, ...) needs its parent zip as well (`xmvsf`, `mshvsf`, `mvsc`). One zip that holds
all versions works too.

| Game | Disc you need (redump BIN/CUE) | SHA-1 of the `.bin` |
|---|---|---|
| X-Men vs. Street Fighter (USA), SLUS-00627 | `X-Men vs. Street Fighter (USA).bin`, 392,393,568 bytes | `c04bf74422c7e1cbb3b961528c38cd67b656856a` |
| Marvel Super Heroes vs. Street Fighter (USA), SLUS-00793 | `Marvel Super Heroes vs. Street Fighter (USA).bin`, 552,894,048 bytes | `6e50ac0d4dfc5eaf2ddd0da3cabde19e0ec3721a` |
| Marvel vs. Capcom: Clash of Super Heroes (USA), SLUS-01059 | `Marvel vs. Capcom - Clash of Super Heroes (USA).bin`, 428,212,176 bytes | `b0301419874638bd86689cfbbde6a901585587d0` |
| X-Men vs. Street Fighter: EX Edition (Japan), SLPS-01284 | 392,762,832 bytes | `3a5d5503a9a92a01fddb7be55b8e3aee0b636692` | <!-- LINE JP-XVSF -->
| Marvel Super Heroes vs. Street Fighter: EX Edition (Japan), SLPS-01915 | 552,910,512 bytes | `e1860afd5b4eea3041fd4ae7764586f5e5b8962d` | <!-- LINE JP-MSHVSF -->
| Marvel vs. Capcom: EX Edition (Japan), SLPS-02368 | 428,503,824 bytes | `354f2b5b074c306738fd407e9e7dff80e062fe92` | <!-- LINE JP-MVC -->

Convert a `.chd` back first: `chdman extractcd -i game.chd -o game.cue`. Other versions of the discs are not supported.

### Web patcher

Open **<https://pepasjc.github.io/xvsf-tag-team/>** in a desktop browser (Chrome or Edge). The page is available
in English and Brazilian Portuguese.

1. Choose your `.bin`.
2. Choose your arcade ROM zip, and the parent's zip if the set is a clone.
3. Press **Build**, then save the zip with the `.bin` and `.cue`.

There are no options, one disc gives one image. Everything runs locally; your files are never uploaded. The first run
downloads about 25 MB of Python runtime. On a computer with 16 processor threads a build took 2.5 minutes for X-Men vs. Street
Fighter, 3.5 for Marvel Super Heroes vs. Street Fighter and 5 for Marvel vs. Capcom, and used 5 to 7.5 GB of memory. The
page runs fewer steps at a time on a computer with 8 GB.

Offline: download the patcher `.html` from the [releases](https://github.com/pepasjc/xvsf-tag-team/releases) and
open it in the same browsers.

### Command line

```
pip install -r builder/requirements.txt
python builder/build.py --disc "X-Men vs. Street Fighter (USA).bin" --arcade xmvsfu.zip xmvsf.zip --out OUT
python builder/build.py --disc "Marvel Super Heroes vs. Street Fighter (USA).bin" --arcade mshvsf.zip --out OUT
python builder/build.py --disc "Marvel vs. Capcom - Clash of Super Heroes (USA).bin" --arcade mvsc.zip --out OUT
```

The command line gives the same images as the page: see [BUILDING.md](BUILDING.md). Both compare the result with the
SHA-1 listed on each game's page.

An image made with an earlier version is not accepted as input. Start from the original disc again. Memory card saves and
achievement unlocks carry over.

### What the patch contains

The patcher and the builder carry our code, our tools and the changes recorded against the original disc. Everything
else is read from your disc image and your arcade ROM set. Where a rewritten routine keeps instructions of the game, the
data has a reference to the place on your disc instead of the words. Before a release the page and the builder data are
compared with every file of the original discs.

## Compatibility

<!-- BLOCK HW-ALL begin -->
2.0 was tested in emulators (Beetle PSX, and SwanStation with 2 MB and 8 MB of RAM) and on MiSTer (2 MB and 8 MB). The last
versions (1.5, 1.2, 1.1) were also tested on a real PlayStation (PSIO), PSP / PS Vita (Adrenaline), PS3, and a PS2 with OPL /
POPStarter. Those tests have not been repeated with 2.0.
<!-- BLOCK HW-ALL end -->

On a PS2 or PS3 the achievements switch off by themselves (Marvel vs. Capcom on a PS3: also its assists). Details per game:
[X-Men vs. Street Fighter](docs/xvsf/README.md#compatibility),
[Marvel Super Heroes vs. Street Fighter](docs/mshvsf/README.md#compatibility),
[Marvel vs. Capcom](docs/mvc/README.md#compatibility).

## Reporting bugs

Open an issue at <https://github.com/pepasjc/xvsf-tag-team/issues> with the game, the version on the main menu, the
system, 2 MB or 8 MB of RAM, the EX OPTIONS you changed (TAG and 8MB MODE above all), the characters, the stage and what
happened. A screenshot or video helps.

## Credits

- Hack, tools, builder and patcher: pepa. Follow me @pepasjc.
- Marvel Super Heroes vs. Street Fighter achievements: adapted from the
  [RetroAchievements set for this game](https://retroachievements.org/game/16340) by **Lowsun**.
- Marvel vs. Capcom achievements: adapted from the RetroAchievements set for this game by **SherryBirkin**.
- X-Men vs. Street Fighter achievements: written for this hack (RetroAchievements has no set for the PlayStation
  version).
- Reverse engineering, design and testing were done by hand; AI tools were used for parts of the coding, documentation and troubleshooting.
- Thanks to everyone who reported bugs.

## About me

I'm an aerospace software engineer. I lived in Japan for four years and in Germany for five, and I'm now based in
Brazil. This is a hobby project.

## Documentation

- [docs/xvsf/](docs/xvsf/README.md): X-Men vs. Street Fighter: features, [changelog](docs/xvsf/CHANGELOG.md),
  [achievements](docs/xvsf/achievements.md), [ARCADE BALANCE](docs/xvsf/balance.md),
  [how the patch works](docs/xvsf/architecture.md), [engine reference](docs/xvsf/engine.md)
- [docs/mshvsf/](docs/mshvsf/README.md): Marvel Super Heroes vs. Street Fighter: features,
  [changelog](docs/mshvsf/CHANGELOG.md), [achievements](docs/mshvsf/achievements.md),
  [how the patch works](docs/mshvsf/technical.md)
- [docs/mvc/](docs/mvc/README.md): Marvel vs. Capcom: features, [changelog](docs/mvc/CHANGELOG.md),
  [achievements](docs/mvc/achievements.md), [ARCADE BALANCE](docs/mvc/balance.md),
  [how the patch works](docs/mvc/architecture.md), [engine reference](docs/mvc/engine.md)
- [BUILDING.md](BUILDING.md): the command-line builder
- [builder/README.md](builder/README.md), [patcher/README.md](patcher/README.md)

## License

- Source code (`builder/`, `common/`, `games/`, `patcher/`, `tools/`): [MIT](LICENSE).
- Documentation: [CC BY-NC-SA 4.0](LICENSE-DATA).
- Third party: Pyodide (MPL-2.0) and numpy are loaded from jsDelivr.

This is a free fan project. It must not be sold or bundled with a disc image.
X-Men vs. Street Fighter, Marvel Super Heroes vs. Street Fighter and Marvel vs. Capcom are © Capcom. Marvel characters © Marvel.
