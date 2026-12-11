"""builder/data/*/known.json from the verify results: the release images' SHA-1s (what the builders and the page check
their output against, and what identify() recognises as already patched).  Entries of earlier releases move to
"previous" (still recognised as patched images); XvSF's 1.0.1 / 1.1 entries stay while --legacy does not fail them.
"""
import json, os
from common import images, recipes

POPS = "POPS_FORCE=1"


def _save(P, kn):
    json.dump(kn, open(os.path.join(P.DATA, "known.json"), "w"), indent=1)


def _move_old(kn, rel, keep=lambda e: False):
    old = [e for e in kn["expected"] if e.get("release") != rel and not keep(e)]
    have = {e["sha1"] for e in kn.get("previous", [])}
    kn.setdefault("previous", []).extend(e for e in old if e["sha1"] not in have)
    kn["expected"] = [e for e in kn["expected"] if e not in old]
    return len(old)


def write(ver, log):
    res = {r["id"]: r for r in ver}
    rel = recipes()["release"]
    from xvb import pipeline as X
    from mshb import pipeline as M
    from mvcb import pipeline as V
    legacy_bad = {r["id"] for r in ver if r["id"].startswith("xvsf/legacy") and r["status"] == "FAIL"}
    for game, P in (("xvsf", X), ("mshvsf", M), ("mvc", V)):
        rows = [(r, res.get("%s/%s" % (game, r["image"]))) for r in images(game)]
        if not any(v and v["status"] == "PASS" for r, v in rows): continue
        kn = P.known()
        keep = (lambda e: e.get("release") in ("1.0.1", "1.1") and not legacy_bad) if game == "xvsf" else (lambda e: False)
        n = _move_old(kn, rel[game], keep)
        for r, v in rows:
            if not v or v["status"] != "PASS": continue
            if game == "mvc":
                variant = {"2mb": "2mb", "8mb": "8mb"}[r["image"]]
                kn["expected"] = [e for e in kn["expected"] if not (e["variant"] == variant and e.get("arcade_set") == r["arcade"])]
                e = dict(variant=variant, arcade_set=r["arcade"], sha1=v["sha1"], size=v.get("size"), final=r["ref"], release=rel[game])
                kn.setdefault("reference", {})[r["ref"] + ".bin"] = r["sha1"]
            else:
                ap8 = r["image"] == "8mb"
                fl = list(X.tool_flags(ap8) if game == "xvsf" else M.tool_flags(ap8=ap8))
                kf = sorted(fl + ([POPS] if r["image"] == "pops" else []))
                variant = "8mb" if ap8 else "2mb"
                kn["expected"] = [e for e in kn["expected"] if not (e["variant"] == variant and (e.get("arcade_set") or None) == r["arcade"] and sorted(e.get("flags") or []) == kf)]
                e = dict(variant=variant, arcade_set=r["arcade"], flags=kf, sha1=v["sha1"], size=v.get("size"), release=rel[game], reference=r["ref"],
                         what="%s %s" % ({"2mb": "2 MB tag hack", "8mb": "tag hack + restored frames, " + str(r["arcade"])}[r["image"]], rel[game]))
                if game == "mshvsf": kn.setdefault("reference", {})[r["ref"] + ".bin"] = r["sha1"]
            kn["expected"].append(e)
        _save(P, kn)
        log.say("  %s known.json: %d expected, %d moved to previous" % (game, len(kn["expected"]), n))
