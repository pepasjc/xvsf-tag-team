"""The recipe of the combined 2 MB / 8 MB image of each game: the one table for the build tools and the builder.

    python tools/recipe20.py GAME [--region us] [--name NAME] [--steps a,b] [--from STEP] [--workers N] [--show]

GAME = xvsf, mshvsf, mvc.  A recipe is a list of steps.  A step is one tool with its arguments, its environment, the steps
it needs and the folders it writes.  Everything a step reads is a file of the repository, the user's disc, the user's
arcade set or the output of an earlier step.  Two programs run the steps:

    this file          in the repository, one process per step (development; tools/build.py --combined calls it)
    builder/tag20      in a folder of its own, with the recorded machine code and the C kernels (command line and page)

Placeholders in arguments and environment: {name} the image, {arcade} the arcade set (one argument per zip), {workers},
{root} the folder that holds tools/, common/ and games/.  Paths are relative to {root}; `cwd` is where the tool starts.

REGIONS: the disc of each region.  `ready` = the recipe of that region builds a finished image.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
from collections import namedtuple

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_spec = importlib.util.spec_from_file_location("recipe20_hackver", os.path.join(ROOT, "tools", "hackver.py"))
_hackver = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_hackver)
TITLE = _hackver.TITLE                                              # the version line of the main menu, {version} in the flags
Step = namedtuple("Step", "key title script args env needs out cwd")
BLAS = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}        # numpy's sums do not depend on the machine's core count

REGIONS = {
    "xvsf": {
        "us": dict(title="X-Men vs. Street Fighter (USA)", serial="SLUS-00627", exe="SLUS_006.27", size=392393568,
                   sha1="c04bf74422c7e1cbb3b961528c38cd67b656856a", ready=True),
        "jp": dict(title="X-Men vs. Street Fighter - EX Edition (Japan)", serial="SLPS-01284", exe="SLPS_012.84", size=392762832,
                   sha1="3a5d5503a9a92a01fddb7be55b8e3aee0b636692", ready=True),
    },
    "mshvsf": {
        "us": dict(title="Marvel Super Heroes vs. Street Fighter (USA)", serial="SLUS-00793", exe="SLUS_007.93", size=552894048,
                   sha1="6e50ac0d4dfc5eaf2ddd0da3cabde19e0ec3721a", ready=True),
        "jp": dict(title="Marvel Super Heroes vs. Street Fighter - EX Edition (Japan)", serial="SLPS-01915", exe="SLPS_019.15", size=552910512,
                   sha1="e1860afd5b4eea3041fd4ae7764586f5e5b8962d", ready=True),
    },
    "mvc": {
        "us": dict(title="Marvel vs. Capcom - Clash of Super Heroes (USA)", serial="SLUS-01059", exe="SLUS_010.59", size=428212176,
                   sha1="b0301419874638bd86689cfbbde6a901585587d0", ready=True),
        "jp": dict(title="Marvel vs. Capcom - Clash of Super Heroes - EX Edition (Japan)", serial="SLPS-02368", exe="SLPS_023.68", size=428503824,
                   sha1="354f2b5b074c306738fd407e9e7dff80e062fe92", ready=True),
    },
}
DISC = {"xvsf": "disc/xvsf.bin", "mshvsf": "games/mshvsf/disc/mshvsf.bin", "mvc": "games/mvc/disc/mvc.bin"}     # the user's image, where the tools read it
BUILD = {"xvsf": "build", "mshvsf": "games/mshvsf/build", "mvc": "games/mvc/build"}
FOLDER = {"xvsf": "", "mshvsf": "games/mshvsf/", "mvc": "games/mvc/"}
SETS = {"xvsf": "xmvsfu", "mshvsf": "mshvsf", "mvc": "mvsc"}                                                  # the arcade set a native build takes from ARCADE_DIR
NAME = {"xvsf": "xvsf_tag20", "mshvsf": "mshvsf_ap8_tag20", "mvc": "mvc_tag20"}                               # default image names

# The achievement module behind a menu file and the entry of the file table that loads both.  Its first word is `magic`; XvSF has
# that word at both ends (tools/ach/xvach.py), the other two a sum over the words 4 .. count in word 2 (`count`: the word that
# holds the count, and its unit in bytes; `size`: the word with the length of the module, instead of `sectors`;
# games/mshvsf/tools/ach/mshach.py, games/mvc/tools/ach/core/corebuild.py).  The builder refuses an image that has a module without
# the entry or the other way round: such an image stops when the page opens.
SYNC = {("xvsf", "us"): dict(file="P/P4/OPDEMO.BIN", entry=0x8003d92c, sectors=2, magic=0x434e5953),
        ("mshvsf", "us"): dict(file="DAT/OPE.ARC", entry=0x80024ecc, sectors=5, magic=0x4d484341, count=(1, 4)),
        ("mvc", "us"): dict(file="DAT/OPDEMO.ARC", entry=0x80026094, size=1, magic=0x4d484341, count=(3, 1))}
SYNC.update({(g, "jp"): dict(SYNC[g, "us"], entry=a) for g, a in (("xvsf", 0x8003d7e4), ("mshvsf", 0x80024e60), ("mvc", 0x80026094))})      # (the file table: tools/regiongame.py)

# ---------------------------------------------------------------- the discs of another region
# The recipe is the US one.  It works on a disc that tools/regionprep.py makes of the user's: with the US code files, themselves
# made of that disc.  The compiled code goes through tools/regioncc.py on its way to the compiler (the environment below turns it
# on), and tools/regionfinish.py carries every change of the US code files over to the disc's own at the end.  Each step has
# a log of its own; the end needs them all.
PORT = "work/port/"
MOUNT = {("xvsf", "jp"): "disc/jap/X-Men vs. Street Fighter - EX Edition (Japan).bin"}      # (tools/region.py knows it there)


def source(game, region):
    """where the tools read the user's disc"""
    return DISC[game] if region == "us" else MOUNT.get((game, region), PORT + "disc.bin")


def ported(game, region, lst):
    """the steps of the US image -> those of another region's"""
    root = "{root}/" + PORT[:-1] if game == "xvsf" else "{root}"
    log = lambda key: "{root}/" + PORT + key + ".jsonl"
    env = dict(XV_PORT=region, XV_PORT_GAME=game, XV_PORT_ROOT=root, XV_PORT_DISC="{root}/" + source(game, region), XV_PORT_OUT="{root}/" + PORT + "out", XV_PORT_KEEP="1")
    exe = "%s=%s" % (REGIONS[game][region]["exe"], REGIONS[game]["us"]["exe"])                        # the US executable is there under both names
    port = lambda s: s._replace(args=s.args + [exe] * (s.script == "tools/iso.py"), env=dict(s.env, XV_PORT_LOG=log(s.key), **env), needs=s.needs or ["region"])
    last = lst[-1] if lst[-1].key == "training" else None; body = [port(s) for s in (lst[:-1] if last else lst)]
    image, = body[-1].out; name = image.split("/")[-1][:-4]; done = PORT + "out/" + image
    out = [Step("region", "Preparing the Japanese disc", "tools/regionprep.py", [game, region, source(game, region)], dict(BLAS, XV_PORT_LOG=log("region"), **env), [], [DISC[game], PORT + "names.json"], "")] + body
    out.append(Step("finish", "Carrying the changes over to the Japanese files", "tools/regionfinish.py", ["{root}", name],
                    dict(BLAS, **env, XV_PORT_LOG="|".join(log(s.key) for s in body) + "|" + log("finish")), [body[-1].key], [done], ""))
    if last:                                                    # (it works on the finished image and maps its addresses itself: no hook)
        out.append(last._replace(args=[done if a == image else a for a in last.args], env=dict(last.env, XV_PORT_GAME=game, XV_PORT_ROOT=root), needs=["finish"]))
    return out


# ---------------------------------------------------------------- X-Men vs. Street Fighter
XVSF_EFF = "streak_burst,launch_ring,ring_in,burst_ring,dust_cloud,flame_wisps,electric_arcs,dust_lines,dark_burst"
XVSF_FLAGS = ("--logo --ach --achfix --noahead --ex --teamvs --st7ko --infmeter --apodlg --perfect --nofskip --nosmeter --excard "
              "--trsync --voldef --rdfix --pitchfix --version={version} --dq --txtcap --glowfix --bisonfx --skipblack --voxoff "
              "--mcache --vsbg --satpal --random --ram8opt --rdz --vspre --dsm5 --sprkick --ratemix --g4 --tagopt --defer --vhpack "
              "--stream --late8 --nohold --vsbank")


def xvsf(region="us"):
    W = "work/t20/"
    arc = ["--arcade", "{arcade}", "--disc", DISC["xvsf"]]

    def s(key, title, script, args, needs, out, env=None): return Step(key, title, script, args, dict(BLAS, **(env or {})), needs, out, "")
    return [
        s("extract", "Reading the game files", "tools/iso.py", ["extract"], [], ["disc/files", "work/lba_map.json"]),
        s("frames8", "Restoring the arcade frames (8 MB)", "tools/ap/build8k.py", ["--keep-file", "builder/data/keep_v6.json", *arc, "--out", W + "base", "--direct", "--shared", "--whole"], ["extract"], [W + "base"]),
        s("select", "Restoring the select screen frames", "tools/ap/sel2build.py", [*arc, "--base", W + "base", "--out", W + "content"], ["frames8"], [W + "content"]),
        s("effects", "Restoring the arcade effects", "tools/ap/eff2build.py", [*arc, "--out", W + "eff", "--keep", XVSF_EFF], ["extract"], [W + "eff"]),
        s("voices8", "Reading the arcade voices", "tools/ap/snd8build.py", ["--arcade", "{arcade}", "--out", W + "snd8"], [], [W + "snd8"]),
        s("framesolo", "Restoring the arcade frames (TAG OFF)", "tools/ap/build8.py", [*arc, "--out", "work/xaw", "--full"], ["extract"], ["work/xaw"]),
        s("frames2", "Restoring the arcade frames (2 MB)", "tools/ap/build8.py", [*arc, "--out", "work/xaf"], ["extract"], ["work/xaf"]),
        s("parts", "Choosing the frames for tag battles", "tools/ap/afparts.py", ["work/xaf", "work/xafparts", "--jobs", "{workers}"], ["frames2"], ["work/xafparts"]),
        s("sprites", "Encoding the sprites", "tools/xvsprite3.py", ["--dsm5", "--workers", "{workers}"], ["extract"], ["build/sprite5"]),
        s("partsoff", "Choosing the frames for TAG OFF", "tools/ap/offparts.py", ["--dsm5", "work/xaf", "work/xaw", "work/xoff", "--jobs", "{workers}"], ["framesolo", "frames2"], ["work/xoff"]),
        s("g4", "Packing the sprite lists", "tools/xvg4.py", ["--dsm5"], ["sprites"], ["build/sprite5/g4"]),
        s("sound", "Encoding the sound banks", "tools/snd/ratemix.py", ["--workers", "{workers}"], ["extract"], ["work/snd/ratemix"]),
        s("sets", "Encoding the arcade frames", "tools/sets20.py", ["xvsf", "--dsm5", "--tag", "work/xafparts", "--workers", "{workers}"], ["parts", "sprites"], ["work/tagframes", "build/sprite5/partner"]),
        s("image", "Assembling the patched disc", "tools/mkap8disc.py",
          ["{name}_a", "--ap8=" + W + "content", "--eff=" + W + "eff", "--snd8=" + W + "snd8", "--hot8=tools/ap8/hot8_idle6.json", *XVSF_FLAGS.split(" "),
           "--solo-frames=work/xoff", "--tag-frames=work/xafparts"],
          ["select", "effects", "voices8", "frames2", "parts", "partsoff", "g4", "sound", "sets"], ["build/{name}_a.bin"], {"XV_PITCHFIX": "1"}),
        s("training", "Finishing the patched disc", "tools/training/build.py", ["build/{name}_a.bin", "build/{name}.bin"], ["image"], ["build/{name}.bin"]),      # always last
    ]


# ---------------------------------------------------------------- Marvel Super Heroes vs. Street Fighter
MSH_FLAGS = ("--meter --ach --mcfix --stageanim --cyswap --nori --nosmrow --galfix --achpop --norijp --endjp --sn8full --work2 "
             "--achsplit --achhero --exopt --arcbal --infmeter --excard --teamvs --random --exsc --hero --heronori --title={version} "
             "--ram8opt --l2g --a0copy --dsm5 --defer --vspre --list8 --gpufast --sprkick --voicemix --g4 --setroom --tagopt --calls")
MSH_US = ("--nori", "--norijp", "--endjp")                          # what the Japanese disc has: Norimaro, his frames, the endings


def mshvsf(region="us"):
    G = "games/mshvsf/"; F = "work/t20/frames"; us = region == "us"; flags = [f for f in MSH_FLAGS.split(" ") if us or f not in MSH_US]

    def s(key, title, script, args, needs, out, cwd=""): return Step(key, title, script, args, dict(BLAS), needs, out, cwd)
    return [
        s("extract", "Reading the game files", "tools/prep20.py", ["mshvsf"], [], [G + "work/loader/files", G + "work/dsp/files", G + "work/lba_map.json"]),
        s("frames", "Restoring the arcade frames", G + "tools/ap/build8.py", ["--arcade", "{arcade}", "--out", G + F] + ["--norijp"] * us, ["extract"], [G + F]),
        s("sprites", "Encoding the sprites", "common/dsp/sprite5tiers.py", ["mshvsf", "--hot", "--workers", "{workers}"], ["extract"], [G + "work/dsp/dsm5"]),
        s("parts", "Choosing the frames for tag battles", G + "tools/ap/afparts.py", [G + F, G + "work/t20/parts", "--jobs", "{workers}"] + ["--stock11"] * (not us), ["frames"], [G + "work/t20/parts"]),
        s("sound", "Encoding the sound banks", G + "tools/snd/voicemix.py", ["--workers", "{workers}"], ["extract"], [G + "work/snd/voicemix", G + "build/snd"]),
        s("sets", "Encoding the arcade frames", "tools/sets20.py", ["mshvsf", "--solo", G + F, "--tag", G + "work/t20/parts", "--arcade", "{arcade}", "--workers", "{workers}"],
          ["sprites", "parts", "sound"], [G + "work/solo-dsm", G + "build/snd8"]),
        s("image", "Assembling the patched disc", G + "tools/ap8/mkap8.py",
          ["{name}_a", "--content", F, "--sn8arc", "{arcade}", *flags, "--solo-frames={root}/" + G + F, "--tag-frames={root}/" + G + "work/t20/parts"],
          ["sprites", "parts", "sound", "sets"], [G + "build/{name}_a.bin"], G),
        s("training", "Finishing the patched disc", G + "tools/training/build.py", [G + "build/{name}_a.bin", G + "build/{name}.bin"], ["image"], [G + "build/{name}.bin"]),      # always last
    ]


# ---------------------------------------------------------------- Marvel vs. Capcom
MVC_BASE = ("--cutpen=0,5 --arena=0x3000 --postvc --rescue --dsxhot=0.85 --wmhover --dxahead --dirx --kocache --dxdsa --share "
            "--sharex=10:08 --redcut --chk --pal8 --cpufast --vcache --spustore --dsr --dxdsrs --xplan --cutinfix --vcassoc --dxp2fix "
            "--hookgate --sndverify --l2g --xplan2 --l1b --l2pc --exopt --fpsmeter --introsimple --ach --spsfix --frameskip --fs05 "
            "--stageanim --introopt --nointro --assist --strongx --assistsel --logo --ascut --asrle --asside --ashud --asarc --asselfix "
            "--asopt --asrou --ashudpal --ldbuf --logo2 --titlefix --askeep --onslp1 --achfix --spsguard --kofix --arcbal --vscpu --onsl "
            "--voicehq --asrow1 --infmeter --nofskip --nosmrow --title={version} --modreload --modreload2 --excard --onslfix --cputag "
            "--spspost --spsrddly --galexit --asps3 --duonocutstatic --cardfix --trainas --vcmusic --winmusic --scart --asrepick --ps23 "
            "--formkeep --asdown --trpick --onslcpu --onsldeath --teamvs --random --mergeld")
MVC_HEAD = ["--fx", "--nostagefrag", "--tiers=dsm5,dsm5w1,dsm5fx,rle"]
MVC_2MB = "--dsm5 --g4 --tagopt --dxfree --gpufast --typesel --defer --mghead --stagez --blkz --voicefit --voicemix --sndroom --sndshare --noslow"
MVC_8MB = "--dsm5 --g4 --tagopt --dxfree --gpufast --voicefit --voicemix --sndroom --sndshare --noslow --defer --mghead --stagez --blkz --typesel"
MVC_TREE = "games/mvc/work/fxtree"                                  # stock files with the effects at half size (tools/fxhalf)
MVC_ENV = {"L2": "1", "L1B": "1", "HIRES": "", "SPSFIX": "1", "SPSFLAGS": "--spsfix", "SPS_RELAX": "1", "FS05": "1", "STAGEANIM": "1",
           "INTRO": "--introopt --nointro", "SPS_SPIN": "2048", "MVC_FXTREE": "{root}/" + MVC_TREE,
           "MVC_FXW": "{root}/" + MVC_TREE + "/games/mvc/work/dsp", "CUT_SHADOW": "{root}/" + MVC_TREE}


def mvc(region="us"):
    G = "games/mvc/"; TL = G + "tools/tagload"; F8 = "work/t20/full8"
    solo = "--solo-frames={root}/" + G + F8

    def s(key, title, script, args, needs, out, env=None, cwd=""):
        return Step(key, title, script, args, dict(BLAS, MVC_FXTREE=MVC_ENV["MVC_FXTREE"], VOICEHQ="1", **(env or {})), needs, out, cwd)
    prep = ["sprites", "fxsprites", "fullfx", "assists", "assistmem", "partners", "voicefit", "sound", "frames", "sets", "refs"]
    return [
        s("extract", "Reading the game files", "tools/prep20.py", ["mvc"], [], [G + "work/dsp/files", G + "work/lba_map.json", MVC_TREE]),
        s("refs", "Reading the animation data", "tools/sets20.py", ["mvcrefs", "--workers", "{workers}"], ["extract"], [G + "work/sec3"]),
        s("sound8", "Encoding the sound of the 8 MB part", "tools/sets20.py", ["mvc8", "--arcade", "{arcade}", "--workers", "{workers}"], ["extract"], [G + "build/snd8v2", G + "work/ap8mus"]),
        s("frames", "Restoring the arcade frames (TAG OFF)", G + "tools/ap/full8.py", ["--arcade", "{arcade}", "--out", G + F8, "--workers", "{workers}"], ["extract"], [G + F8]),
        s("frames8", "Restoring the arcade frames (8 MB)", G + "tools/ap/build8.py", ["--arcade", "{arcade}", "--out", G + "work/t20/frames8"], ["extract"], [G + "work/t20/frames8"]),
        s("sprites", "Encoding the sprites", "common/dsp/sprite5tiers.py", ["mvc", "--weights", "0,1", "--workers", "{workers}"], ["extract"], [G + "work/dsp/dsm5", G + "work/dsp/dsm5w1"]),
        s("fxsprites", "Encoding the effects", "common/dsp/sprite5tiers.py", ["mvc", "--fx", "--weights", "0,1", "--workers", "{workers}"], ["extract"], [G + "work/dsp/fx/dsm5", G + "work/dsp/fx/dsm5w1"]),
        s("fullfx", "Encoding the effects at full size", G + "tools/fxhalf/fullfx.py", ["--dsm5", "--caps", "0", "--workers", "{workers}"], ["fxsprites"], [G + "work/dsp/fx/dsm5fx"]),
        s("assists", "Encoding the assists", G + "tools/assist/asvar_dsm5.py", [], ["extract"], [G + "work/assist/data"]),
        s("assistmem", "Laying out the assists", G + "tools/assist/asvar_rle.py", [], ["extract"], [G + "work/assist/data"]),
        s("partners", "Preparing the second fighters (TAG OFF)", G + "tools/assist/pcprep.py", [], ["extract"], [G + "work/assist/data"]),
        s("voicefit", "Fitting the arcade voices", G + "tools/snd/voicefit.py", ["--workers", "{workers}"], ["extract"], [G + "work/snd/voicefit"], {"MVC_ARCADE_ZIP": "{arcade}"}),
        s("sound", "Encoding the sound banks", G + "tools/snd/voicemix.py", ["--workers", "{workers}"], ["voicefit"], [G + "work/snd/voicemix", G + "build/snd"]),
        s("sets", "Encoding the arcade frames", "tools/sets20.py", ["mvc", "--solo", G + F8, "--sharex=10:08", "--workers", "{workers}"], ["frames"], [G + "work/solo-dsm", G + "work/pair-dsm"]),
        s("two", "Assembling the 2 MB part", TL + "/mktag.py", ["{name}_2", *MVC_HEAD, *MVC_BASE.split(" "), *MVC_2MB.split(" "), solo], prep, [G + "build/{name}_2.bin"], MVC_ENV_TWO, TL),
        s("eight", "Assembling the 8 MB part", G + "tools/ap8/mkap8.py",
          ["mvc_8_{name}", *MVC_HEAD, *MVC_BASE.split(" "), *MVC_8MB.split(" "), solo, "--arcade", "{arcade}", "--frames8", "--frames8-dir={root}/" + G + "work/t20/frames8", "--rcache", "--sel8", "--defer8", "--ram8opt"],
          prep + ["frames8", "sound8"], [G + "build/mvc_8_{name}.bin"], dict(MVC_ENV_TWO, FR8_DBG="lazy", MKTAG_LOCK="{root}/" + G + "work/mktag8.lock"), TL),
        s("image", "Joining the two parts", G + "tools/ap8/dual8.py", [G + "build/{name}_2.bin", G + "build/mvc_8_{name}.bin", "{name}_a"], ["two", "eight"], [G + "build/{name}_a.bin"]),
        s("training", "Finishing the patched disc", G + "tools/training/build.py", [G + "build/{name}_a.bin", G + "build/{name}.bin"], ["image"], [G + "build/{name}.bin"]),      # always last
    ]


MVC_ENV_TWO = {k: v for k, v in MVC_ENV.items() if k != "MVC_FXTREE"}
NO_HOOK = ("region", "finish")                                      # steps of a region that compile nothing
APART = {"mvc": ("two", "eight")}                                   # both write the generated sources in tools/: never at the same time in one folder
RECIPES = {"xvsf": xvsf, "mshvsf": mshvsf, "mvc": mvc}


class NotReady(Exception):
    def __init__(self, game, region):
        super().__init__("%s: the recipe of the %s disc is not finished" % (REGIONS[game][region]["title"], {"jp": "Japanese"}.get(region, region)))
        self.game, self.region = game, region


def steps(game, region="us"):
    """the steps of a game's image, in an order that works one after the other"""
    if not REGIONS[game][region]["ready"] and not os.environ.get("TAG20_TRIAL"): raise NotReady(game, region)
    lst = RECIPES[game](region); seen = set()
    if region != "us": lst = ported(game, region, lst)
    for s in lst:
        assert set(s.needs) <= seen, (s.key, s.needs); seen.add(s.key)
    return lst


def fill(text, root, name="", workers=1):
    """one argument or environment value -> text ({arcade} is replaced by the caller: it can be several arguments)"""
    return text.replace("{version}", TITLE).replace("{root}", root.replace("\\", "/")).replace("{name}", name).replace("{workers}", str(workers))


def argv(step, game, region, root, name, arcade, workers=1):
    out = []
    for a in step.args:
        if a == "{arcade}": out += list(arcade)
        else: out.append(fill(a, root, name, workers))
    return out


def environment(step, game, region, root, name, arcade, workers=1):
    return {k: arcade[0] if v == "{arcade}" else fill(v, root, name, workers) for k, v in step.env.items()}


def image_path(game, name, root=ROOT): return os.path.join(root, *BUILD[game].split("/"), name + ".bin")


# ---------------------------------------------------------------- the native runner
def arcade_default(game):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cfg
    return [os.path.join(cfg.get("ARCADE_DIR"), SETS[game] + ".zip")]


def run(game, region="us", name=None, arcade=None, workers=4, only=None, start=None, root=ROOT, log=print):
    """every step in its own process, in the repository -> path of the image"""
    name = name or NAME[game]; arcade = [os.path.abspath(a) for a in arcade or arcade_default(game)]
    logs = os.path.join(root, "work", "t20", "log"); os.makedirs(logs, exist_ok=True)
    lst = steps(game, region); keys = [s.key for s in lst]
    for k in (only or []) + ([start] if start else []):
        if k not in keys: raise SystemExit("%s: no step %s (%s)" % (game, k, " ".join(keys)))
    if start: lst = lst[keys.index(start):]
    if only: lst = [s for s in lst if s.key in only]
    for s in lst:
        t0 = time.time(); path = os.path.join(logs, "%s_%s_%s.log" % (game, region, s.key))
        env = dict(os.environ, **environment(s, game, region, root, name, arcade, workers))
        port = env.get("XV_PORT_LOG", "").split("|")[-1]            # a region's step: its own log starts empty
        if port and os.path.isfile(port): os.remove(port)
        if "XV_PORT" in s.env and s.key not in NO_HOOK:             # its compiler calls go through tools/regioncc.py (the builder's engine does it itself)
            env["PYTHONPATH"] = os.pathsep.join([os.path.join(root, "tools", "portsite")] + [p for p in [env.get("PYTHONPATH")] if p])
        cmd = [sys.executable, os.path.join(root, *s.script.split("/"))] + argv(s, game, region, root, name, arcade, workers)
        for o in s.out:                                             # (a tool may refuse to write over a file)
            o = os.path.join(root, *fill(o, root, name).split("/"))
            if o.endswith(".bin") and os.path.isfile(o): os.remove(o)
        with open(path, "w") as f: rc = subprocess.run(cmd, cwd=os.path.join(root, *s.cwd.split("/")) if s.cwd else root, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
        log("%-10s %-42s %7.1f s" % (s.key, s.title, time.time() - t0))
        if rc:
            raise SystemExit("%s %s failed (exit %d), %s:\n%s" % (game, s.key, rc, path, "\n".join(open(path, errors="replace").read().splitlines()[-15:])))
    return image_path(game, name, root)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game", choices=sorted(RECIPES)); ap.add_argument("--region", default="us", choices=["us", "jp"])
    ap.add_argument("--name"); ap.add_argument("--arcade", nargs="+"); ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--steps"); ap.add_argument("--from", dest="start"); ap.add_argument("--show", action="store_true", help="print the steps, run nothing")
    a = ap.parse_args()
    if a.show:
        for s in steps(a.game, a.region): print(json.dumps(s._asdict(), indent=1))
        return
    try: p = run(a.game, a.region, a.name, a.arcade, a.workers, a.steps.split(",") if a.steps else None, a.start)
    except NotReady as ex: raise SystemExit(str(ex))
    if os.path.isfile(p):
        import hashlib
        h = hashlib.sha1()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 22), b""): h.update(b)
        print(h.hexdigest(), p)


if __name__ == "__main__":
    main()
