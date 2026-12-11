# Tag Team Hacks for Capcom's versus games (PlayStation)

by pepa, 2026

Capcom treated us PlayStation fans really poorly, releasing crippled versions of all their CPS2 fighting games. The
Saturn got a really good port, and even the N64 got a nice fan port, so I thought the PlayStation deserved better.

These patches restore the full 2-on-2 tag team to the PlayStation ports, on a stock console: four complete
characters in every match, tag at any time, the arcade rules.

How it was made (memory layout, speed work and the hardest bugs): **[Making of the Tag Team Hacks](https://youtu.be/MMOk-eOUVok)**.

## X-Men vs. Street Fighter Tag Team Hack 1.5

[![X-Men vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/aVJAqBGNwyk/maxresdefault.jpg)](https://youtu.be/aVJAqBGNwyk)

- Four full characters, tag with HP + HK, two life bars per side, KO hand-over, a CPU that tags, every character's
  voices and sound effects, full speed in normal play.
- New in 1.5: TEAM VERSUS (up to four players with a multitap, CPU partners, CPU-vs-CPU), faster loading, fewer
  slowdowns, the Sega Saturn's extra colours, RANDOM stage and random character, and fixes for the bugs reported on 1.4.
- Also: an EX OPTIONS menu (ARCADE BALANCE, STAGE ANIM, achievement popups, INFINITE SUPER METER), Apocalypse's
  pre-fight dialogue, the chemical plant exploding on the first KO, the arcade's PERFECT rule, START skips the end of a
  won match, built-in achievements.
- With 8 MB of RAM and your arcade ROM set: restored arcade animation frames.

Features and hashes: **[docs/xvsf](docs/xvsf/README.md)** ·
[changelog](docs/xvsf/CHANGELOG.md) · [achievements](docs/xvsf/achievements.md) ·
[how it works](docs/xvsf/architecture.md)

## Marvel Super Heroes vs. Street Fighter Tag Team Hack 1.2

[![Marvel Super Heroes vs Street Fighter Tag Hack trailer](https://img.youtube.com/vi/ms0N8HAE9A0/maxresdefault.jpg)](https://youtu.be/ms0N8HAE9A0)

- Every Arcade, Versus and Training match becomes a 2-on-2 tag battle with four different, full characters, with
  the tag rules of the game's Cross Over mode. Every team fits on every stage.
- Full sound banks for partners, secret characters without unlocking, START skip, built-in achievements.
- New in 1.2: TEAM VERSUS (up to four players with a multitap), EX super cancels with ARCADE BALANCE OFF, HERO BATTLE
  as tag battles with its NORIMARO line, Norimaro's Japanese hyper and taunt balloon, the Japanese endings of
  Mech-Zangief, Shadow and Dark Sakura, faster loading and sprite decoding, RANDOM stage and random character.
- Also: Norimaro selectable, an EX OPTIONS menu (STAGE ANIM, achievement popups, ARCADE BALANCE, INFINITE SUPER METER).
- With 8 MB of RAM and an arcade ROM set: every 1.2 feature, restored animation frames, characters kept loaded
  between fights, about two thirds of the voices from the arcade's recordings (12 kHz instead of 3 to 9 kHz) and the
  announcer's hyper-finish name calls.

Features and hashes: **[docs/mshvsf](docs/mshvsf/README.md)** ·
[changelog](docs/mshvsf/CHANGELOG.md) · [achievements](docs/mshvsf/achievements.md) ·
[how it works](docs/mshvsf/technical.md)

## Marvel vs. Capcom Tag Team Hack 1.1

[![Marvel vs. Capcom Tag Hack trailer](https://img.youtube.com/vi/Rak99vGtD7g/maxresdefault.jpg)](https://youtu.be/Rak99vGtD7g)

- Every Arcade and Versus match becomes a 2-on-2 tag battle with four different, full characters plus a special
  partner (assist): ROULETTE (the arcade's roulette), NORMAL or OFF.
- Onslaught playable, Variable Cross (Duo Team Attack) with your partner, a CPU that tags, full sound banks
  for partners and assists, built-in achievements.
- New in 1.1: TEAM VERSUS (up to four players with a multitap), much faster loading on 8 MB, the Variable Cross and
  victory music fixed, assist and Onslaught fixes, RANDOM stage and random character.
- An EX OPTIONS menu (STAGE ANIM, INTRO, achievement popups, ASSISTS, ARCADE BALANCE, INFINITE SUPER METER), saved
  with the game's memory card save.
- With 8 MB of RAM and your arcade ROM set: arcade animation frames, full-resolution effects, arcade voices and
  much shorter loads.

Features and hashes: **[docs/mvc](docs/mvc/README.md)** ·
[changelog](docs/mvc/CHANGELOG.md) · [achievements](docs/mvc/achievements.md) ·
[how it works](docs/mvc/architecture.md)

## How to patch

No patched game is distributed. The patcher turns your disc image (and, optionally, your arcade ROM set)
into the patched image on your computer. It recognises the game by itself.

| Game | Disc you need (redump BIN/CUE) | SHA-1 of the `.bin` |
|---|---|---|
| X-Men vs. Street Fighter (USA), SLUS-00627 | `X-Men vs. Street Fighter (USA).bin`, 392,393,568 bytes | `c04bf74422c7e1cbb3b961528c38cd67b656856a` |
| Marvel Super Heroes vs. Street Fighter (USA), SLUS-00793 | `Marvel Super Heroes vs. Street Fighter (USA).bin`, 552,894,048 bytes | `6e50ac0d4dfc5eaf2ddd0da3cabde19e0ec3721a` |
| Marvel vs. Capcom: Clash of Super Heroes (USA), SLUS-01059 | `Marvel vs. Capcom - Clash of Super Heroes (USA).bin`, 428,212,176 bytes | `b0301419874638bd86689cfbbde6a901585587d0` |

Convert a `.chd` back first: `chdman extractcd -i game.chd -o game.cue`. Other regions are not supported.

### What the patch contains

The patcher and the builder carry our code, our tools and the changes recorded against the original disc. Everything
else is read from your disc image and, for 8 MB, your arcade ROM set. Before each release the page and the builder
data are scanned against every file of the original disc (`builder/record/optA_scan.py`). Two files contain runs
that equal data on the disc:

- `builder/data/mshvsf/nori_en.json`: Norimaro's English hyper and taunt frames for MSHvSF. They are built from the
  arcade set over the disc's own frames, so parts of them equal those frames. They are included so the 2 MB image has
  them without an arcade set.
- `builder/data/mshvsf/tools/common/bossbgm.py`: short MIPS instruction sequences of the game's
  executable, which the tool searches for to find the boss-stage KO music code.

### Web patcher

Open **<https://pepasjc.github.io/xvsf-tag-team/>** in a desktop browser (Chrome or Edge). The page is available
in English and Brazilian Portuguese.

1. Choose your `.bin`.
2. Optional, for 8 MB setups: choose your arcade ROM zip (a split clone set takes its parent zip too).
3. Press **Build**, then save the zip with the `.bin` and `.cue`.

There are no other options: the page always builds the release image. Everything runs locally; your files are never
uploaded. The first run downloads about 25 MB of Python runtime. Have about 3 GB of free memory: Marvel Super Heroes vs.
Street Fighter and Marvel vs. Capcom need about that much, X-Men vs. Street Fighter with restored frames about 2.5 GB.

Offline: download the patcher `.html` from the [releases](https://github.com/pepasjc/xvsf-tag-team/releases) and
open it in the same browsers.

### Command line

```
pip install -r requirements.txt
python builder/build.py --disc "X-Men vs. Street Fighter (USA).bin" --out OUT
python builder/build.py --disc "Marvel Super Heroes vs. Street Fighter (USA).bin" --out OUT
python builder/build.py --disc "X-Men vs. Street Fighter (USA).bin" --arcade xmvsfu.zip xmvsf.zip --out OUT
python builder/build.py --disc "Marvel vs. Capcom - Clash of Super Heroes (USA).bin" --out OUT
python builder/build.py --disc "Marvel vs. Capcom - Clash of Super Heroes (USA).bin" --arcade mvsc.zip --out OUT
```

The command line gives the same images as the page, plus advanced options (no achievements, original button
layout, no boot card, earlier versions, CHD output): see [BUILDING.md](BUILDING.md).

Both the page and the command line check the result against the reference SHA-1 listed on each game's page.

## Compatibility

Tested on a real PlayStation (PSIO), MiSTer (2 MB and 8 MB), PSP / PS Vita (Adrenaline) and in emulators.
PS3 (tested): the games run, achievements switch off automatically (Marvel vs. Capcom: also its assists); PS2:
tested with OPL / POPStarter and in emulation with a PS2 BIOS (same behaviour). Details per game: [X-Men vs. Street Fighter](docs/xvsf/README.md#compatibility),
[Marvel Super Heroes vs. Street Fighter](docs/mshvsf/README.md#compatibility),
[Marvel vs. Capcom](docs/mvc/README.md#compatibility).

## Reporting bugs

Open an issue at <https://github.com/pepasjc/xvsf-tag-team/issues> with the game, the build (2 MB or 8 MB, with or
without restored frames), the system, the characters, the stage and what happened. A screenshot or video helps.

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
- [docs/mvc/](docs/mvc/README.md): Marvel vs. Capcom: features, [changelog](docs/mvc/CHANGELOG.md)
- [BUILDING.md](BUILDING.md): building from source, command-line options
- [builder/README.md](builder/README.md), [patcher/README.md](patcher/README.md)

## License

- Source code (`builder/`, `common/`, `games/`, `patcher/`, `tools/`): [MIT](LICENSE).
- Documentation: [CC BY-NC-SA 4.0](LICENSE-DATA).
- Third party: zopfli (Apache-2.0, included); Pyodide (MPL-2.0) and numpy are loaded from jsDelivr.

This is a free fan project. It must not be sold or bundled with a disc image.
X-Men vs. Street Fighter, Marvel Super Heroes vs. Street Fighter and Marvel vs. Capcom are © Capcom. Marvel characters © Marvel.
