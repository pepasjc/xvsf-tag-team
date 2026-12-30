"""Fit non-looping MvC voices to existing ADPCM blocks, offline."""
import argparse
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "work/snd/voicefit"


def same_layout(old, new):
    return (len(old) == len(new) and old[:16] == new[:16] == bytes(16)
            and old[1::16] == new[1::16])


def rms(x):
    return np.sqrt(np.mean(np.square(x, dtype=np.float64)))


def align(ref, take, lag=0):
    """Find clock drift and lag near a known QSound match, in PS1 samples."""
    from scipy.signal import correlate
    n = len(ref)
    if n < 768 or len(take) < n * .85:
        return None
    y = np.pad(take, (96, 96+max(0, n-len(take))))
    pos, shift = [], []
    threshold = rms(ref)*.12
    for start in range(0, n-191, 192):
        part = ref[start:start+192]
        i = start + 64 + round(lag)
        if i < 0 or i+256 > len(y) or rms(part) <= threshold:
            continue
        win = y[i:i+256]
        c = correlate(win, part, mode="valid")
        k = int(np.argmax(c))
        if 0 < k < 64 and c[k] > .65*192*rms(part)*rms(win[k:k+192]):
            curvature = c[k-1]+c[k+1]-2*c[k]
            if curvature >= 0:
                continue
            pos.append(start+96)
            shift.append(i+k-96-start + .5*(c[k-1]-c[k+1])/curvature)
    if len(pos) < 4:
        return None
    # Reject isolated periodic peaks before estimating the recording clock.
    keep = np.abs(shift-np.median(shift)) < 4
    if keep.sum() < 4:
        return None
    slope, offset = np.polyfit(np.array(pos)[keep], np.array(shift)[keep], 1)
    if abs(slope) > .002 or abs(offset-lag) > 6:
        return None
    up = resize(take, 4)
    grid = 4*((1+slope)*np.arange(n)+offset)
    aligned = np.interp(grid, np.arange(len(up)), up, left=0, right=0)
    if np.mean(ref*aligned) <= .85*rms(ref)*rms(aligned):
        return None
    return slope, offset


def quality(ref, old, new, rate):
    """Require lower playback error, stable loudness and no worse band error."""
    level = rms(old)
    if level < 1 or not .99*level <= rms(new) <= 1.01*level:
        return None
    if np.max(np.abs(new)) >= 32767:
        return None
    before, after = old-ref, new-ref
    a, b = rms(before), rms(after)
    if a == 0 or b >= a*.98:
        return None
    from scipy.fft import rfft
    diff = np.abs(rfft(np.stack([before, after])))**2
    bands = np.searchsorted(np.fft.rfftfreq(len(ref), 1/44100), (rate*.15, rate*.35, rate*.5))
    # Include stopband images in the measurement.
    for pair in np.split(diff, bands, axis=1):
        x, y = pair.sum(axis=1)
        if y > x:
            return None
    return float(20*np.log10(a/max(b, 1e-12)))


@lru_cache(40)
def kernel(rate):
    """Integrated normal equations for the four-tap PS1 Gaussian interpolator."""
    from sndhq import G
    step = round(4096*rate/44100)
    p = np.arange(256)
    return step, np.array([G[255-p], G[511-p], G[256+p], G[p]], dtype=float)/32768


def project(ref, rate, count):
    """Find the input whose interpolated playback best fits the reference."""
    from scipy.linalg import solveh_banded
    step, taps = kernel(rate)
    pos = np.arange(len(ref))*step
    phase = (pos >> 4) & 255
    start = pos >> 12
    g = taps[:, phase]
    rhs = np.zeros(count+4)
    gram = np.zeros((4, count+4))
    for i in range(4):
        x = start+i
        rhs += np.bincount(x, g[i]*ref, minlength=count+4)
        for j in range(i, 4):
            gram[j-i] += np.bincount(x, g[i]*g[j], minlength=count+4)
    gram[0] += .002
    return solveh_banded(gram[:, 3:count+3], rhs[3:count+3], lower=True)


def resize(x, ratio):
    from fractions import Fraction
    from scipy.signal import resample_poly
    f = Fraction(float(ratio)).limit_denominator(1024)
    return resample_poly(x, f.numerator, f.denominator, window=("kaiser", 9))


def prepare_source(original, rate, match, arc):
    import sn8build as sn
    x = sn.adpcm.decode(original[16:]).astype(float)
    if match:
        idx, lag, gain, *meta = match
        freq = meta[0] if meta else sn.RA
        scale = meta[1] if len(meta) > 1 else 1.
        if scale == 1.:
            t = arc[idx].astype(float)*gain
            correction = align(x, resize(t, rate/freq), lag*rate/freq)
            if correction is not None:
                slope, offset = correction
                return resize(t, 44100/(freq*(1+slope))), 44100*offset/(rate*(1+slope)), "arcade"
    return resize(x, 44100/rate), 0., "ps1"


def improve(original, rate, source):
    import sn8build as sn
    import sndhq as hq
    wave, offset, kind = source
    old_pcm = sn.adpcm.decode(original[16:]).astype(np.int64)
    old = hq.play_pcm(old_pcm, rate).astype(float)
    if len(old) < 128 or rms(old) < 1:
        return original, None
    step, _ = kernel(rate)
    # Account for the two-sample interpolation delay and the SPU pitch rounding.
    time = (np.arange(len(old))*step/4096 - 2)*44100/rate + offset
    ref = np.interp(time, np.arange(len(wave)), wave, left=0, right=0)
    if rms(ref) < 1:
        return original, None
    ref *= rms(old)/rms(ref)
    # Match playback energy in the representable subspace.
    fit = project(ref, rate, len(old_pcm))
    played = hq.play_pcm(np.rint(fit), rate)
    if rms(played) < 1:
        return original, None
    # Normalize by the energy the hardware can reproduce. Including the
    # missing upper octaves here would depress the speech band.
    gain = rms(old)/rms(played)
    ref *= gain
    target = fit*gain
    best = None
    # Interpolation aliases the upper band into the stopband. Vary how
    # strongly to correct it and keep the original envelope at peaks.
    from scipy.fft import rfft, irfft
    n = len(target)
    freq = np.fft.rfftfreq(n)
    delta = rfft(target-old_pcm)
    level = rms(old)
    for hf in (1., .5, 0., -.25):
        correction = irfft(delta * (1+(hf-1)*np.clip((freq-.26)/.18, 0, 1)), n)
        for mix in (1., .65, .35):
            candidate = old_pcm+mix*correction
            for _ in range(3):
                candidate = np.clip(candidate, -30000, 30000)
                predicted = hq.play_pcm(np.rint(candidate), rate).astype(float)
                ratio = level/max(1., rms(predicted))
                if abs(1-ratio) < .0005:
                    break
                candidate *= ratio
            if abs(ratio-1) > .005:
                continue
            score = quality(ref, old, predicted, rate)
            if score and (best is None or score > best[0]):
                best = score, candidate
    if best is None:
        return original, None
    data = sn.blocks(np.rint(np.clip(best[1], -30000, 30000)).astype(np.int64))
    if not same_layout(original, data):
        raise ValueError("voice block layout")
    decoded = sn.adpcm.decode(data[16:]).astype(np.int64)
    if np.max(np.abs(decoded)) >= 32767:
        return original, None
    new = hq.play_pcm(decoded, rate).astype(float)
    gain = quality(ref, old, new, rate)
    if gain is None:
        return original, None
    return data, (kind, round(gain, 4))



def fingerprint(banks):
    h = hashlib.sha256(Path(__file__).read_text().encode())
    h.update((HERE / "arcvox.json").read_text().encode())
    for bank in banks:
        h.update(bank.data)
    return h.hexdigest()


def prepare(name):
    import sn8build as sn
    from pepa.core import config
    s = sn.S
    banks = s.levels(name)
    entries, samples = s.parse(s.se_source(name))
    matches = json.loads(Path(sn.MATCH).read_text())["voices"]
    arc = sn.arcade_samples([config.get("MVC_ARCADE_ZIP")])
    groups = {}
    for i, e in enumerate(entries):
        groups.setdefault(e["off"], []).append(i)
    source, fitted, report = {}, {}, []
    folder = OUT/name
    folder.mkdir(parents=True, exist_ok=True)
    hashes = []
    for level, bank in enumerate(banks):
        result = bytearray(bank.data)
        head = 20*(bank.n+1)
        for o, indices in groups.items():
            if bank.cls[o][0] != "V":
                continue
            raw = s.sample_blocks(samples, o*8)
            if s.is_loop(raw):
                continue
            tones = {bank.ents[i]["snote"] - bank.ents[i]["note"] for i in indices}
            if len(tones) != 1:
                continue
            index = indices[0]
            rate = 44100*2**(-next(iter(tones))/12)
            pos = head + bank.ents[index]["off"]*8
            old = bank.data[pos:pos+bank.cls[o][1]]
            if o not in source:
                e = entries[index]
                fs = 44100*2**((e["note"]-e["snote"])/12)
                source[o] = prepare_source(raw, fs, matches.get(f"{name}:{o:x}"), arc)
            key = o, rate, old
            if key not in fitted:
                fitted[key] = improve(old, rate, source[o])
            new, score = fitted[key]
            result[pos:pos+len(old)] = new
            report.append([level, o, pos, len(old), source[o][2], score[1] if score else 0])
        (folder/f"{level}.se").write_bytes(result)
        hashes.append(hashlib.sha256(result).hexdigest())
    (folder/"report.json").write_text(json.dumps(dict(source=fingerprint(banks), hashes=hashes, rows=report)))
    return name, len(source), len(fitted), len(report), sum(bool(r[-1]) for r in report)


def load(name, banks):
    from copy import copy
    folder = OUT/name
    meta = json.loads((folder/"report.json").read_text())
    if meta["source"] != fingerprint(banks):
        raise ValueError(f"stale voicefit data for {name}")
    result = []
    for i, bank in enumerate(banks):
        data = (folder/f"{i}.se").read_bytes()
        head = 20*(bank.n+1)
        if (hashlib.sha256(data).hexdigest() != meta["hashes"][i]
                or len(data) != len(bank.data) or data[:head] != bank.data[:head]
                or data[head+1::16] != bank.data[head+1::16]):
            raise ValueError(f"invalid voicefit bank {name} {i}")
        if i and (data == result[-1].data) != (bank.data == banks[i-1].data):
            raise ValueError(f"changed bank sharing {name} {i}")
        b = copy(bank)
        b.data = data
        result.append(b)
    return result


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    os.environ["VOICEHQ"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    import sn8build
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="*")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if set(args.banks) - set(sn8build.S.bank_names()):
        parser.error("unknown bank")
    with ProcessPoolExecutor(args.workers) as pool:
        for summary in pool.map(prepare, args.banks or sn8build.S.bank_names()):
            print(*summary, flush=True)
