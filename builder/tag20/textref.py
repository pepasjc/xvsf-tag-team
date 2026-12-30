"""Game words inside the frozen tool sources, stored as references to the user's disc.

Some MvC tool sources carry words of the game as text: the stock instructions a patch checks before it writes
(`0x27bdffe8, 0xafbf0010, ...`) or copies, and hex strings of stock bytes.  builder/data/tag20/root must not carry them,
so snapshot() replaces every such run (the Option A rule: two consecutive non-trivial words equal to two aligned words
of a file of the disc, work/release12/optA_scan.py) by placeholders of the same length ("0x~~~~~~~~", "~~~~"), and
data/tag20/textref.json says where each run came from on the disc.  fill() writes the original text back from the user's
own files when the tool root is made, so the tools run byte for byte as they are in the repository.

    runs(text, corpus)          -> [run, ...]: what the text has of one disc; run = [kind, [token offsets], case, gameref segments]
    strip(text, runs)           -> the text without them
    fill(stripped, runs, read)  -> the text with them again
    blank(text, runs)           -> placeholders of these runs that are still there become zeros

One tool file serves several games.  The file in data/tag20/root is stripped of the words of every disc (the runs may overlap);
textref.json keeps the runs per disc.  Building a game fills in its own runs.  A run that only another disc has can still be
one the tools of this game need: two common instructions of ours next to each other.  singles()
takes those words one by one from this game's disc.  Three or more words in a row that only another disc has become zeros;
no tool of this game uses them (the image would differ from the recorded one).

Binary tool files (assembled patches, tables) are treated the same way: kind "b", a place in the file and its bytes.  The places
are the same for every disc: all bytes that are words of any of them.  What a run keeps as text (words its own disc does not have)
can still be words of another disc: clean() takes them out.  A disc without a recorded build that uses the file keeps the places only
(unused()).
"""
import re
import numpy as np
LIT = re.compile(rb"0x([0-9a-fA-F]{8})\b")
HEX = re.compile(rb"[0-9a-fA-F]{16,}")
GAP = re.compile(rb"[\s,()\[\]]*")


def _lit_runs(text):
    """runs of >= 2 consecutive 0xXXXXXXXX literals (optA_scan.literal_runs) -> [[match, ...], ...]"""
    out = []; cur = []; last = None
    for m in LIT.finditer(text):
        if last is not None and GAP.fullmatch(text[last:m.start()]): cur.append(m)
        else:
            if len(cur) >= 2: out.append(cur)
            cur = [m]
        last = m.end()
    if len(cur) >= 2: out.append(cur)
    return out


def _case(s):
    lo = s.lower() == s; up = s.upper() == s
    return "l" if lo else "u" if up else None


def _candidates(text):
    """every place that could hold words of a disc -> [(kind, matches, bytes)]"""
    out = [("w", run, b"".join(int(m.group(1), 16).to_bytes(4, "little") for m in run)) for run in _lit_runs(text)]
    t = bytearray(text)
    for _, run, _ in out:
        for m in run: t[m.start(1):m.end(1)] = b"~" * 8
    return out + [("h", [m], bytes.fromhex(m.group(0)[:len(m.group(0)) // 2 * 2].decode())) for m in HEX.finditer(bytes(t))]


def runs(text, corpus):
    from xvb import gameref
    out = []
    for kind, ms, data in _candidates(bytes(text)):
        if not gameref.literal_runs(data, corpus): continue
        if kind == "w":
            c = "".join(_case(m.group(1).decode()) or "m" for m in ms)     # per token: l / u
            if "m" in c: raise ValueError("a mixed-case word literal")
            out.append(["w", [m.start(1) for m in ms], c, gameref.encode(data, corpus)])
        else:
            h = data and ms[0].group(0)[:2 * len(data)].decode(); c = _case(h) or [i for i, ch in enumerate(h) if ch.isupper()]   # mixed: upper positions
            out.append(["h", [ms[0].start()], c, gameref.encode(data, corpus)])
    return out


def word_places(texts, corpus):
    """{word: (file, offset)} of every word in the candidates of `texts` that is in the disc's files at an aligned offset"""
    from xvb import gameref
    q = {int.from_bytes(d[i:i + 4], "little") for t in texts for _, _, d in _candidates(bytes(t)) for i in range(0, len(d) - 3, 4)}
    q = np.array(sorted(w for w in q if not gameref._trivial_word(w)), np.uint32); out = {}
    for name in corpus.order if len(q) else ():
        d = corpus.files[name]; a = np.frombuffer(d[:len(d) // 4 * 4], "<u4"); at = np.searchsorted(q, a); at[at == len(q)] = 0
        hit = np.nonzero(q[at] == a)[0]
        for w, first in zip(*np.unique(a[hit], return_index=True)): out.setdefault(int(w), (name, 4 * int(hit[first])))
    return out


def singles(text, found, places):
    """found: {disc: runs}, places: {disc: word_places()} -> {disc: more runs}; a word the disc does not have stays text (for clean())"""
    from xvb import gameref
    text = bytes(text); more = {}; every = {run[1][0] for runs in found.values() for run in runs}
    for kind, ms, data in _candidates(text):
        if ms[0].start(1 if kind == "w" else 0) not in every: continue
        for tag, places_ in places.items():
            if any(run[1][0] == ms[0].start(1 if kind == "w" else 0) for run in found.get(tag, ())): continue
            segs = []
            for i in range(0, len(data), 4):
                w = int.from_bytes(data[i:i + 4], "little")
                if len(data) - i >= 4 and w in places_: segs.append([*places_[w], 4])
                elif segs and isinstance(segs[-1], str): segs[-1] += data[i:i + 4].hex()
                else: segs.append(data[i:i + 4].hex())
            if kind == "w": offs, case = [m.start(1) for m in ms], "".join(_case(m.group(1).decode()) or "m" for m in ms)
            else: h = ms[0].group(0)[:2 * len(data)].decode(); offs, case = [ms[0].start()], _case(h) or [i for i, ch in enumerate(h) if ch.isupper()]
            more.setdefault(tag, []).append([kind, offs, case, segs])
    return more


def is_text(b):
    try: b.decode("utf-8")
    except UnicodeDecodeError: return False
    return b"\0" not in b


def bin_hits(data, corpus):
    """a binary tool file and one disc -> (offsets of 8 bytes that are words of it, the file as gameref segments)"""
    from xvb import gameref
    at = [p for p, _, _ in gameref.literal_runs(data, corpus)]; return at, gameref.encode(data, corpus) if at else [bytes(data).hex()]


def bin_runs(hits):
    """{disc: bin_hits()} -> {disc: runs}: every disc's own references for the bytes that are words of any disc"""
    spans = []
    for p in sorted({p for at, _ in hits.values() for p in at}):
        if spans and p <= spans[-1][1]: spans[-1][1] = p + 8
        else: spans.append([p, p + 8])
    return {tag: [["b", [a], "", cut(segs, a, b)] for a, b in spans] for tag, (_, segs) in hits.items()} if spans else {}


def cut(segs, a, b):
    """the segments of the bytes a to b"""
    out = []; p = 0
    for s in segs:
        n = len(s) // 2 if isinstance(s, str) else s[2]; x, y = max(a, p), min(b, p + n)
        if x < y: out.append(s[2 * (x - p):2 * (y - p)] if isinstance(s, str) else [s[0], s[1] + x - p, y - x])
        p += n
    return out


def literals(runs):
    """[(run, index of the segment, bytes)] of what the runs keep as text"""
    return [(run, i, bytes.fromhex(s)) for run in runs for i, s in enumerate(run[3]) if isinstance(s, str) and len(s) >= 16]


def words_in(datas, corpus):
    """{word: (file, offset)} for 4 bytes at any offset of `datas` that are an aligned word of the disc's files"""
    q = [np.lib.stride_tricks.sliding_window_view(np.frombuffer(d, np.uint8), 4) for d in datas if len(d) >= 4]; out = {}
    if not q: return out
    q = np.unique(np.ascontiguousarray(np.concatenate(q)).view("<u4"))
    for name in corpus.order:
        d = corpus.files[name]; a = np.frombuffer(d[:len(d) // 4 * 4], "<u4"); at = np.searchsorted(q, a); at[at == len(q)] = 0
        hit = np.nonzero(q[at] == a)[0]
        for w, first in zip(*np.unique(a[hit], return_index=True)): out.setdefault(int(w), (name, 4 * int(hit[first])))
    return out


def clean(segs, pairs, places, exe, zeros=True):
    """segments whose text has none of `pairs` (8 bytes that are words of another disc) -> (segments, bytes that became zeros)

    Three or more words in a row are another game's code: zeros (zeros=False: treated like the others).  Two words are a
    chance match of ours: one of them comes from this disc (places = words_in()), or else the two bytes in the middle do (exe =
    (name, bytes) of its main program)."""
    out = []; lost = 0
    for s in segs:
        if not isinstance(s, str): out.append(s); continue
        d = bytes.fromhex(s); start = p = 0

        def put(a, *what):
            if a > start: out.append(d[start:a].hex())
            out.extend(what)
        while p + 8 <= len(d):
            if d[p:p + 8] not in pairs: p += 1; continue
            q = p + 8
            while d[q - 4:q + 4] in pairs: q += 4
            if zeros and q - p >= 12: put(p, "00" * (q - p)); lost += q - p; start = p = q; continue
            j = next((j for j in (4, 0, 3, 2, 1) if int.from_bytes(d[p + j:p + j + 4], "little") in places), None)
            if j is not None: put(p + j, [*places[int.from_bytes(d[p + j:p + j + 4], "little")], 4]); start = p = p + j + 4; continue
            at = exe[1].find(d[p + 3:p + 5]); assert at >= 0, d[p:p + 8].hex()
            put(p + 3, [exe[0], at, 2]); start = p = p + 5
        put(len(d))
    return out, lost


def unused(runs):
    """the places of runs without their contents: for the discs no recorded build of this file belongs to"""
    return [[kind, offs, "", [["", 0, 4 * len(offs) if kind == "w" else sum(len(x) // 2 if isinstance(x, str) else x[2] for x in segs)]]] for kind, offs, _, segs in runs]


def prime(texts, corpus):
    """one search over the disc for all of `texts`: runs() of each is quick afterwards"""
    corpus.prime([d for t in texts for _, _, d in _candidates(bytes(t))])


def _spans(run):
    kind, offs, _, segs = run
    n = 8 if kind == "w" else (1 if kind == "b" else 2) * sum(len(x) // 2 if isinstance(x, str) else x[2] for x in segs)
    return [(o, n) for o in offs]


def strip(text, runs):
    t = bytearray(text)
    for run in runs:
        for o, n in _spans(run): t[o:o + n] = b"~" * n
    return bytes(t)


def blank(text, runs):
    t = bytearray(text)
    for run in runs:
        if run[0] == "b": continue                                # every disc has a run for these bytes: filled in, not left over
        for o, n in _spans(run): t[o:o + n] = bytes(t[o:o + n]).replace(b"~", b"0")
    return bytes(t)


def fill(text, runs, read):
    from xvb import gameref
    t = bytearray(text)
    for kind, offs, case, segs in runs:
        data = gameref.resolve(segs, read)
        if kind == "w":
            for i, o in enumerate(offs):
                s = "%08x" % int.from_bytes(data[4 * i:4 * i + 4], "little")
                s = s.upper() if case[i] == "u" else s
                assert t[o:o + 8] == b"~" * 8
                t[o:o + 8] = s.encode()
        elif kind == "b":
            assert t[offs[0]:offs[0] + len(data)] == b"~" * len(data)
            t[offs[0]:offs[0] + len(data)] = data
        else:
            s = data.hex()
            if case == "u": s = s.upper()
            elif isinstance(case, list): s = "".join(ch.upper() if i in set(case) else ch for i, ch in enumerate(s))
            o = offs[0]
            assert t[o:o + len(s)] == b"~" * len(s)
            t[o:o + len(s)] = s.encode()
    return bytes(t)
