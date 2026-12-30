"""Length-limited canonical codes, context clustering and 4bpp run parsing."""
import heapq

import numba as nb
import numpy as np

RUNS = np.array(list(range(1, 17)) + [24, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024, 2048, 4096], dtype=np.int64)
NR = len(RUNS)
LIMIT = 12          # max Huffman code length


def hufflens(counts, limit=LIMIT):
    counts = np.asarray(counts)
    idx = np.nonzero(counts)[0]
    lens = np.zeros(len(counts), np.uint8)
    if len(idx) == 0: return lens
    if len(idx) == 1:
        lens[idx[0]] = 1; return lens
    h = [(int(counts[i]), int(i), None, None) for i in idx]
    heapq.heapify(h); uid = len(counts)
    while len(h) > 1:
        a = heapq.heappop(h); b = heapq.heappop(h)
        heapq.heappush(h, (a[0] + b[0], uid, a, b)); uid += 1
    stack = [(h[0], 0)]
    while stack:
        (c, i, l, r), d = stack.pop()
        if l is None: lens[i] = d
        else: stack.append((l, d + 1)); stack.append((r, d + 1))
    if lens.max() > limit:
        lens[idx] = np.minimum(lens[idx], limit)
        K = int((1 << (limit - lens[idx].astype(np.int64))).sum())
        order = sorted(idx, key=lambda i: (-int(lens[i]), int(counts[i])))   # longest, rarest first
        while K > (1 << limit):
            for i in order:
                if lens[i] < limit:
                    K -= 1 << (limit - int(lens[i]) - 1); lens[i] += 1     # int(): numpy 2 keeps uint8 and 1 << 11 wraps
                    if K <= (1 << limit): break
            order = sorted(idx, key=lambda i: (-int(lens[i]), int(counts[i])))
        for i in sorted(idx, key=lambda i: -int(counts[i])):                 # use slack
            while lens[i] > 1 and K + (1 << (limit - int(lens[i]))) <= (1 << limit):
                K += 1 << (limit - int(lens[i])); lens[i] -= 1
    return lens


def canon(lens):
    """lens[K, NS] -> codes, first, cnt, offs, sorted_syms for canonical decoding."""
    K, NS = lens.shape
    codes = np.zeros((K, NS), np.int64)
    first = np.zeros((K, 17), np.int64); cnt = np.zeros((K, 17), np.int64); offs = np.zeros((K, 17), np.int64)
    ss = np.zeros((K, NS), np.int32)
    for k in range(K):
        code = 0; pos = 0
        for l in range(1, 16):
            syms = np.nonzero(lens[k] == l)[0]
            first[k, l] = code; cnt[k, l] = len(syms); offs[k, l] = pos
            for s in syms:
                codes[k, s] = code; code += 1; ss[k, pos] = s; pos += 1
            code <<= 1
    return codes, first, cnt, offs, ss


def cluster(hist, K, iters=12, limit=LIMIT):
    """Group raw contexts into K Huffman tables minimising coded bits. Returns tmap, lens."""
    nctx, NS = hist.shape
    tot = hist.sum(1)
    used = np.nonzero(tot)[0]
    if K >= len(used):
        tmap = np.zeros(nctx, np.int32); tmap[used] = np.arange(len(used))
        K = max(1, len(used))
    else:
        # stable: equal counts keep index order on every CPU (numpy's AVX-512 sort orders ties differently)
        order = used[np.argsort(-tot[used], kind="stable")]
        tmap = np.full(nctx, K - 1, np.int32)
        tmap[order[:K - 1]] = np.arange(K - 1)
    H = hist.astype(np.float64)
    lens = None
    for it in range(iters + 1):
        th = np.zeros((K, NS), np.int64)
        np.add.at(th, tmap[used], hist[used])
        lens = np.stack([hufflens(th[k], limit) for k in range(K)])
        if it == iters or K >= len(used): break
        L = lens.astype(np.float64); L[L == 0] = 20.0
        cost = H[used] @ L.T                      # [nused, K]
        new = cost.argmin(1).astype(np.int32)
        # reseed empty tables with the contexts that are worst served
        cur = cost[np.arange(len(used)), new]
        present = np.zeros(K, bool); present[new] = True
        if not present.all():
            ideal = np.array([float((hist[c] * np.log2(np.maximum(tot[c], 1) / np.maximum(hist[c], 1))).sum()) for c in used])
            worst = np.argsort(-(cur - ideal), kind="stable")
            wi = 0
            for k in np.nonzero(~present)[0]:
                new[worst[wi]] = k; wi += 1
        if (new == tmap[used]).all():
            tmap[used] = new; continue
        tmap[used] = new
    return tmap, lens


@nb.njit
def parse2(S, W, tab, lens, RUNS, choice, NL):
    """Optimal parse (literal vs up-run) for the given per-pixel table index and code lengths."""
    n = len(S)
    runlen = np.zeros(n + 1, np.int32)
    for i in range(n - 1, -1, -1):
        up = S[i - W] if i >= W else 15
        runlen[i] = runlen[i + 1] + 1 if S[i] == up else 0
    lrun = np.zeros(n + 1, np.int32)        # pixels from i on equal to the pixel left of i (15 at row start)
    eq = np.zeros(n + 1, np.int32)          # run of equal pixels starting at i
    for i in range(n - 1, -1, -1):
        eq[i] = eq[i + 1] + 1 if (i + 1 < n and S[i + 1] == S[i]) else 1
    for i in range(n):
        lv = S[i - 1] if (i % W) else 15
        lrun[i] = eq[i] if S[i] == lv else 0
    cost = np.zeros(n + 1, np.int64)
    for i in range(n - 1, -1, -1):
        t = tab[i]
        l = lens[t, S[i]]
        if l == 0: l = 30
        best = cost[i + 1] + l; bc = 0
        rl = runlen[i]
        for r in range(len(RUNS)):
            if RUNS[r] > rl: break
            l = lens[t, 16 + r]
            if l == 0: l = 30
            c = cost[i + RUNS[r]] + l
            if c < best:
                best = c; bc = r + 1
        rl = lrun[i]
        if NL:
            for r in range(1, len(RUNS)):
                if RUNS[r] > rl: break
                l = lens[t, 16 + len(RUNS) + r]
                if l == 0: l = 30
                c = cost[i + RUNS[r]] + l
                if c < best:
                    best = c; bc = len(RUNS) + r + 1
        cost[i] = best; choice[i] = bc


@nb.njit
def acc_hist(S, c12, q, choice, RUNS, hist1):
    """hist1[c12, q, sym] += 1 for every coded symbol."""
    n = len(S); i = 0
    while i < n:
        c = choice[i]
        if c == 0:
            hist1[c12[i], q[i], S[i]] += 1; i += 1
        else:
            hist1[c12[i], q[i], 16 + c - 1] += 1; i += RUNS[(c - 1) % len(RUNS)]
