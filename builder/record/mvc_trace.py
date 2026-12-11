"""run a tool script with an audit hook: log every file opened + every subprocess -> $TRACE_OUT (json lines)
    python trace.py SCRIPT ARGS..."""
import sys, os, json, runpy, time
out = open(os.environ["TRACE_OUT"], "w", encoding="utf-8")
seen = set()


def hook(ev, args):
    if ev == "open":
        p, mode = args[0], args[1]
        if isinstance(p, (str, bytes)):
            p = os.fsdecode(p); k = (p, mode)
            if k not in seen:
                seen.add(k); out.write(json.dumps(["open", os.path.abspath(p), mode if isinstance(mode, str) else "r", time.time()]) + "\n")
    elif ev == "subprocess.Popen":
        out.write(json.dumps(["popen", [str(a) for a in args[1]] if isinstance(args[1], (list, tuple)) else str(args[1]),
                              os.path.abspath(str(args[2])) if args[2] else os.getcwd()]) + "\n"); out.flush()
    elif ev in ("os.listdir", "os.scandir"):
        p = args[0]
        if isinstance(p, (str, bytes)):
            k = ("ls", os.fsdecode(p))
            if k not in seen: seen.add(k); out.write(json.dumps(["ls", os.path.abspath(os.fsdecode(p))]) + "\n")


sys.addaudithook(hook)
script = sys.argv[1]; sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
t0 = time.time()
out.write(json.dumps(["start", t0]) + "\n")
try:
    runpy.run_path(script, run_name="__main__")
finally:
    out.write(json.dumps(["time", time.time() - t0]) + "\n")
    for n, m in sorted(sys.modules.items()):
        f = getattr(m, "__file__", None)
        if f: out.write(json.dumps(["mod", n, os.path.abspath(f)]) + "\n")
    out.close()
