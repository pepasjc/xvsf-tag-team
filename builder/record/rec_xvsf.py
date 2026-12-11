"""XvSF record step: bake our MIPS code into builder/data/blobs with record-mode builds (the tools' own code generation,
MIPS compiler) of the release images.  Skipped when nothing the blobs are made from changed (pipeline.stale_sources():
the SHA-1 of every tools/ source at bake time) and every release image's calls are in the manifest (--force: always).

The bake is additive: the manifest keeps the entries of earlier bakes (the 1.0.1 / 1.1 configurations use them), a
new entry replaces one with the same key.  The record builds (2 MB, 8 MB) run one after the other (the tools compile into
object folders under tools/, e.g. tools/mtap/objtv: two at once collide), each with its own work folder (the same one
the verify step uses, so the encoded sprites are made once) and its own manifest copy (BUILDER_MANIFEST_OUT), merged
only when every one made its release image.
"""
import os, shutil
from common import WORK, images, arcade_zips, run_cli, parallel, merge_manifests, mark_unrecorded


def stale():
    from xvb import pipeline
    return pipeline.stale_sources()


def record(log, force=False, jobs=6):
    """-> list of result dicts"""
    st = stale()
    if st or force:
        log.say("xvsf: %s" % ("forced" if not st else "%d sources changed since the bake, e.g. %s" % (len(st), ", ".join(st[:5]))))
    else:
        log.say("xvsf: blobs current (no tools/ source changed): record skipped"); return []
    from xvb import pipeline
    man = os.path.join(pipeline.BLOBS, "manifest.json")

    def one(r):
        args = list(r["args"]) + ["--record-blobs"]
        if r["arcade"]:
            zs = arcade_zips(r["arcade"])
            if not zs: raise SystemExit("xvsf record: the 8 MB image needs the arcade set %s (local_paths ARCADE_DIR)" % r["arcade"])
            args += ["--arcade"] + zs
        w = os.path.join(WORK, "xvsf_%s" % r["image"])
        env = dict(os.environ, BUILDER_MANIFEST_OUT=os.path.join(w, "manifest.json"))
        with log.step("xvsf record %s" % r["image"], game="xvsf", kind="record"):
            res = run_cli("xvsf", args, os.path.join(w, "work"), os.path.join(w, "out_rec"), env=env, jobs=jobs, log=log)
        shutil.rmtree(os.path.join(w, "out_rec"), ignore_errors=True)
        res.update(id="xvsf/%s" % r["image"], expected=r["sha1"], status="PASS" if res["sha1"] == r["sha1"] else "FAIL", manifest=env["BUILDER_MANIFEST_OUT"])
        if res["status"] == "FAIL": log.say("  *** record-mode xvsf %s %s != %s %s\n%s" % (r["image"], res["sha1"], r["ref"], r["sha1"], res["tail"]))
        return res
    rows = images("xvsf")
    with log.step("xvsf record: %d builds" % len(rows), game="xvsf", kind="record"):
        out = parallel([lambda r=r: one(r) for r in rows], 1)       # one after the other: the tools compile into tools/
    out = [x if not isinstance(x, BaseException) else dict(id="xvsf/record", status="FAIL", why=str(x)) for x in out]
    if any(x["status"] != "PASS" for x in out):
        for x in out:
            if x.get("manifest") and os.path.exists(x["manifest"]): os.remove(x["manifest"])
        log.say("  *** a record build failed: nothing merged"); mark_unrecorded(man, log); return out
    merge_manifests(man, [x["manifest"] for x in out if x.get("manifest")], log)
    if pipeline.stale_sources(): log.say("  *** tools/ sources changed during the bake: re-run")
    return out
