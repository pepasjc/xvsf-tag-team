"""The scipy functions the voice tools use, on the builder's kernels (builder/xvb/ckernels/t20.c) and numpy.

kernels.install() puts these modules in place of scipy: neither the command line nor the page needs that package.  The
functions take what the tools give them and nothing else; tests/test_ckernels.py compares them with scipy."""
import math
import sys
import types

import numpy as np

F64 = np.float64


def c(x): return np.ascontiguousarray(x, F64)


def modules(raw):
    """-> {name: module}"""
    def correlate(x, y, mode="full"):
        assert mode == "valid" and len(x) >= len(y)
        out = np.zeros(len(x) - len(y) + 1); raw("t20_correlate", [4], c(x), len(x), c(y), len(y), out); return out

    def kaiser_lowpass(n, cutoff, beta):
        """firwin(n, cutoff, window=("kaiser", beta))"""
        alpha = (n - 1) / 2; k = np.arange(0, n, dtype=F64)
        win = np.i0(beta * np.sqrt(1 - ((k - alpha) / alpha) ** 2.0)) / np.i0(np.float64(beta))
        h = cutoff * np.sinc(cutoff * (k - alpha)) * win
        return h / np.sum(h)

    def resample_poly(x, up, down, window=None):
        assert isinstance(window, tuple) and window[0] == "kaiser"
        g = math.gcd(up, down); up //= g; down //= g; x = c(x)
        if up == down == 1: return x.copy()
        n = len(x); nout = -(-n * up // down); m = max(up, down); half = 10 * m
        pre = down - half % down
        h = np.concatenate((np.zeros(pre), kaiser_lowpass(2 * half + 1, 1.0 / m, window[1]) * up)); out = np.zeros(nout)
        raw("t20_upfirdn", [8], h, len(h), x, n, up, down, (half + pre) // down, nout, out)
        return out

    def solveh_banded(ab, b, lower=False):
        assert lower and ab.shape[0] == 4
        a = np.array(ab, F64, order="C"); x = np.array(b, F64); r = raw("t20_band_solve", [0, 2], a, a.shape[1], x)
        if r: raise np.linalg.LinAlgError("%d-th leading minor not positive definite" % r)
        return x

    def minimum_filter1d(x, size, mode="reflect"):
        assert mode == "nearest"
        out = np.zeros(len(x)); raw("t20_min_filter", [3], c(x), len(x), size, out); return out

    def uniform_filter1d(x, size, mode="reflect"):
        assert mode == "nearest"
        out = np.zeros(len(x)); raw("t20_uniform_filter", [3], c(x), len(x), size, out); return out

    top = types.ModuleType("scipy"); top._tag20 = True; top.__path__ = []; out = {"scipy": top}
    for name, fs in dict(signal=(correlate, resample_poly), linalg=(solveh_banded,), ndimage=(minimum_filter1d, uniform_filter1d), fft=()).items():
        m = types.ModuleType("scipy." + name); out["scipy." + name] = m; setattr(top, name, m)
        for f in fs: setattr(m, f.__name__, f)
    out["scipy.fft"].rfft, out["scipy.fft"].irfft = np.fft.rfft, np.fft.irfft
    return out


def install(raw): sys.modules.update(modules(raw))


def uninstall():
    if getattr(sys.modules.get("scipy"), "_tag20", False):
        for n in [n for n in sys.modules if n.split(".")[0] == "scipy"]: del sys.modules[n]
