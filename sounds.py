"""Procedural, cute sound effects for Clawd.

Every sound is synthesized with the standard library only and cached as a
16-bit mono 22050 Hz WAV in <cache_dir>/<VERSION>/<name>.wav, then played
asynchronously with winsound.

    sfx = Sfx(cache_dir)
    sfx.play("boop")
    sfx.play("typing", loop=True)   # loops until stop() or another sound
    sfx.stop()

Palette: round FM-sine "bloops" on the C-major pentatonic scale, quick pitch
scoops, soft decays, and a little high bell sparkle on happy sounds.
"""

import math
import os
import random
import sys
import time
import wave
from array import array
from itertools import accumulate, repeat
from operator import add, mul, sub

try:
    import winsound
except ImportError:  # non-Windows: everything becomes a silent no-op
    winsound = None

VERSION = "v2"          # bump whenever any recipe below changes
SR = 22050              # sample rate (Hz)
THROTTLE_S = 0.060      # same sound re-requested sooner than this is ignored
_MARKER = ".complete"   # written after a full successful build of a version

TAU = 2.0 * math.pi
_sin = math.sin
_cos = math.cos
_tanh = math.tanh
_exp = math.exp

# C-major pentatonic pitches (Hz)
C4, D4, E4, G4, A4 = 261.63, 293.66, 329.63, 392.00, 440.00
C5, D5, E5, G5, A5 = 523.25, 587.33, 659.25, 783.99, 880.00
C6, D6, E6, G6, A6 = 1046.50, 1174.66, 1318.51, 1567.98, 1760.00
C7, D7, E7, G7, A7 = 2093.00, 2349.32, 2637.02, 3135.96, 3520.00
A3, G3 = 220.00, 196.00


# --------------------------------------------------------------------------
# Synthesis building blocks (plain lists of floats, roughly [-1, 1]).
# Loops are written as comprehensions / itertools so a full build stays fast.
# --------------------------------------------------------------------------

def _n(dur):
    return max(2, int(round(dur * SR)))


def _fade_lut(n):
    """Smoothstep ramp 0 -> 1 of length n (S-curve, click-free)."""
    inv = 1.0 / n
    return [t * t * (3.0 - 2.0 * t) for t in (i * inv for i in range(n))]


def _geom(start, ratio, n):
    """[start, start*ratio, start*ratio^2, ...] of length n (works for complex)."""
    return list(accumulate(repeat(ratio, n - 1), mul, initial=start))


def _sine_const(freq, n, amp=1.0, decay=0.0):
    """amp * e^(-decay t) * sin(2 pi f t) via a rotating complex phasor (fast)."""
    w = TAU * freq / SR
    rot = _exp(-decay / SR) * complex(_cos(w), _sin(w))
    return [z.imag for z in _geom(complex(amp, 0.0), rot, n)]


def _envelope(x, attack, release, decay=0.0):
    """Apply exponential decay plus smooth fade in/out, in place."""
    n = len(x)
    if decay:
        x[:] = map(mul, x, _geom(1.0, _exp(-decay / SR), n))
    na = min(max(1, int(attack * SR)), n)
    nr = min(max(1, int(release * SR)), n)
    x[:na] = map(mul, x[:na], _fade_lut(na))
    x[n - nr:] = map(mul, x[n - nr:], reversed(_fade_lut(nr)))
    return x


def _cheb(s, base, h2, h3):
    """Add soft 2nd/3rd harmonics of `base` (a sine) via Chebyshev identities."""
    return [o + h2 * (1.0 - 2.0 * v * v) + h3 * v * (3.0 - 4.0 * v * v)
            for o, v in zip(s, base)]


def _osc(dur, freq, shape="sine", attack=0.005, release=0.03, decay=0.0,
         vib=0.0, vib_end=None, vib_rate=0.0, trem=0.0, trem_rate=0.0,
         h2=0.0, h3=0.0, drive=3.0, fm=0.0, fm_ratio=1.0, fm_decay=0.0):
    """Oscillator with pitch glide, vibrato, tremolo, FM and a soft envelope.

    freq:   number (constant), (f0, f1) exponential glide, or callable
            progress(0..1) -> Hz for custom pitch curves.
    shape:  "sine" or "soft" (tanh-rounded square).
    decay:  exponential amplitude decay rate (1/s).
    vib:    vibrato depth as a fraction of pitch, ramping to vib_end.
    trem:   tremolo depth (0..1) at trem_rate Hz.
    h2/h3:  amount of 2nd/3rd harmonic added.
    fm:     FM index (brightness), decaying at fm_decay (1/s); modulator
            runs at fm_ratio * pitch.
    """
    n = _n(dur)
    inv_n = 1.0 / n
    vib_end = vib if vib_end is None else vib_end
    steady = not (callable(freq) or isinstance(freq, tuple) or vib or vib_end or fm)

    if steady and shape == "sine":
        sn = _sine_const(freq, n)          # fast path for constant pitch
        s = _cheb(sn, sn, h2, h3) if (h2 or h3) else sn
        return _finish_osc(s, trem, trem_rate, attack, release, decay)

    # per-sample frequency
    if callable(freq):
        fl = [freq(i * inv_n) for i in range(n)]
    elif isinstance(freq, tuple):
        fl = _geom(float(freq[0]), (freq[1] / freq[0]) ** inv_n, n)
    else:
        fl = [float(freq)] * n
    if vib or vib_end:
        vw = TAU * vib_rate / SR
        dv = (vib_end - vib) * inv_n
        fl = [f * (1.0 + (vib + dv * i) * _sin(vw * i)) for i, f in enumerate(fl)]

    # integrate frequency -> phase, then waveform
    k = TAU / SR
    ps = [k * c for c in accumulate(fl)]
    if fm:
        idx = _geom(fm, _exp(-fm_decay / SR), n)
        sn = [_sin(p + m * _sin(fm_ratio * p)) for p, m in zip(ps, idx)]
    else:
        sn = [_sin(p) for p in ps]
    if shape == "soft":
        norm = 1.0 / _tanh(drive)
        s = [_tanh(drive * v) * norm for v in sn]
    else:
        s = sn
    if h2 or h3:
        s = _cheb(s, sn, h2, h3)
    return _finish_osc(s, trem, trem_rate, attack, release, decay)


def _finish_osc(s, trem, trem_rate, attack, release, decay):
    """Shared tail of _osc: optional tremolo, then the amplitude envelope."""
    if trem:
        tw = TAU * trem_rate / SR
        s = [v * (1.0 - trem * (0.5 + 0.5 * _sin(tw * i))) for i, v in enumerate(s)]
    return _envelope(s, attack, release, decay)


def _bloop(pitch, dur, bend=-0.15, bend_t=0.02, fm=0.9, fm_ratio=1.0,
           fm_decay=30.0, decay=10.0, **kw):
    """The house voice: a round FM-sine note with a quick pitch scoop.

    pitch:  Hz or callable progress -> Hz.
    bend:   starting pitch offset (fraction) that relaxes in ~bend_t seconds
            (negative = scoop up into the note, positive = fall into it).
    """
    base = pitch if callable(pitch) else (lambda x, f=pitch: f)
    kb = dur / bend_t

    def f(x):
        return base(x) * (1.0 + bend * _exp(-x * kb))

    kw.setdefault("attack", 0.003)
    kw.setdefault("release", 0.03)
    return _osc(dur, f, fm=fm, fm_ratio=fm_ratio, fm_decay=fm_decay,
                decay=decay, **kw)


def _noise(dur, rng, attack=0.002, release=0.02, decay=0.0, hold=1, levels=0):
    """White noise with envelope; hold>1 / levels>0 give a bitcrushed sound."""
    n = _n(dur)
    rnd = rng.random
    if hold > 1 or levels:
        steps = [rnd() * 2.0 - 1.0 for _ in range(n // hold + 1)]
        if levels:
            steps = [round(v * levels) / levels for v in steps]
        x = [steps[i // hold] for i in range(n)]   # sample-and-hold
    else:
        x = [rnd() * 2.0 - 1.0 for _ in range(n)]
    return _envelope(x, attack, release, decay)


def _crush(x, hold, levels):
    """Bitcrush: sample-and-hold every `hold` samples, quantize to `levels`."""
    return [round(x[i - i % hold] * levels) / levels for i in range(len(x))]


# bell partials: (frequency ratio, amplitude, decay multiplier)
_BELL = ((1.0, 1.0, 1.0), (2.76, 0.18, 2.2), (5.4, 0.05, 3.5))   # glockenspiel
_KALIMBA = ((1.0, 1.0, 1.0), (2.0, 0.12, 2.5), (6.3, 0.05, 5.0))
_PURE = ((1.0, 1.0, 1.0),)


def _bell(freq, dur, decay=8.0, partials=_BELL, attack=0.003):
    """Struck bell: sum of exponentially decaying sine partials."""
    n = _n(dur)
    out = [0.0] * n
    for ratio, amp, dk in partials:
        fr = freq * ratio
        if fr >= SR * 0.45:          # skip partials that would alias
            continue
        out = list(map(add, out, _sine_const(fr, n, amp, decay * dk)))
    return _envelope(out, attack, 0.03)


def _lowpass(x, fc):
    """One-pole low-pass filter."""
    a = 1.0 - _exp(-TAU * fc / SR)
    b = 1.0 - a
    return list(accumulate((a * v for v in x), lambda y, v: b * y + v))


def _highpass(x, fc):
    return list(map(sub, x, _lowpass(x, fc)))


def _band(x, lo, hi):
    return _highpass(_lowpass(x, hi), lo)


def _sweep_lp(x, f0, f1):
    """Low-pass whose cutoff glides exponentially from f0 to f1 Hz."""
    n = len(x)
    r = (f1 / f0) ** (1.0 / n)
    out = [0.0] * n
    y, fc = 0.0, f0
    for i, v in enumerate(x):
        a = 1.0 - _exp(-TAU * fc / SR)
        y += a * (v - y)
        out[i] = y
        fc *= r
    return out


def _scale(x, g):
    return [v * g for v in x]


def _compress(x, drive):
    """Soft-saturate to tame spiky peaks so short clicks sound louder."""
    m = max(map(abs, x), default=0.0)
    if m < 1e-9:
        return list(x)
    k = drive / m
    return [_tanh(k * v) for v in x]


def _add_into(buf, off, src, gain=1.0):
    """buf[off:] += gain * src, clipped to the buffer length."""
    end = min(len(buf), off + len(src))
    if end > off:
        buf[off:end] = map(add, buf[off:end], (gain * v for v in src[:end - off]))


def _mix(*parts):
    """Mix (offset_seconds, samples[, gain]) tuples into one buffer."""
    length = max(int(p[0] * SR) + len(p[1]) for p in parts)
    out = [0.0] * length
    for p in parts:
        _add_into(out, int(p[0] * SR), p[1], p[2] if len(p) > 2 else 1.0)
    return out


def _seq(*parts):
    """Concatenate sample lists; a number inserts that many seconds of silence."""
    out = []
    for p in parts:
        if isinstance(p, (int, float)):
            out.extend([0.0] * int(p * SR))
        else:
            out.extend(p)
    return out


def _sparkle(rng, dur, count, air=0.0):
    """A few tiny high pentatonic bell pings (+ optional airy hiss)."""
    buf = [0.0] * _n(dur)
    for _ in range(count):
        start = rng.uniform(0.0, max(0.0, dur - 0.12))
        ping = _bell(rng.choice((C7, D7, E7, G7, A7)), 0.12, decay=30,
                     partials=_PURE)
        _add_into(buf, int(start * SR), ping, rng.uniform(0.4, 1.0))
    if air:
        hiss = _highpass(_noise(dur, rng, attack=dur * 0.3, release=dur * 0.6), 5000)
        _add_into(buf, 0, hiss, air)
    return buf


def _finish(x, peak, loop=False):
    """Fade the ends (skipped for loops) and normalize to `peak`."""
    x = list(x)
    n = len(x)
    nf = min(int(0.002 * SR), n // 2)
    if nf and not loop:
        lut = _fade_lut(nf)
        x[:nf] = map(mul, x[:nf], lut)
        x[n - nf:] = map(mul, x[n - nf:], reversed(lut))
    m = max(map(abs, x), default=0.0)
    return _scale(x, peak / m) if m > 1e-9 else x


# --------------------------------------------------------------------------
# Shared sound parts
# --------------------------------------------------------------------------

def _keyclick(rng, vol=1.0, space=False):
    """One laptop key: clacky filtered-noise transient + small pitched 'tock'
    body, plus a quieter key-up click. space=True gives a deeper 'thunk'."""
    if space:
        hit = _band(_noise(0.07, rng, attack=0.001, release=0.02, decay=55), 250, 2500)
        body = _osc(0.08, rng.uniform(190, 240), decay=45, attack=0.001,
                    release=0.025, h2=0.3)
        up = _band(_noise(0.02, rng, attack=0.0005, release=0.008, decay=200), 800, 4000)
        out = _mix((0, hit, 0.7), (0, body, 0.8), (0.085, up, 0.35))
    else:
        hit = _band(_noise(0.03, rng, attack=0.0005, release=0.01,
                           decay=rng.uniform(140, 220)),
                    1200, rng.uniform(4500, 7000))
        tock = _osc(0.03, rng.uniform(1300, 2300), decay=150, attack=0.0005,
                    release=0.01)
        thock = _osc(0.04, rng.uniform(450, 700), decay=90, attack=0.001,
                     release=0.015)
        up = _band(_noise(0.015, rng, attack=0.0005, release=0.006, decay=250),
                   1500, 6000)
        out = _mix((0, hit, 0.8), (0, tock, 0.45), (0, thock, 0.5),
                   (rng.uniform(0.035, 0.05), up, 0.3))
    return _scale(out, vol)


_DATA_HI = (C6, D6, E6, G6, A6, C7)
_DATA_LO = (C5, E5, G5, A5)


def _glitch_event(rng):
    """One random digital-glitch gesture (data chirps, static, stutter, dive)."""
    k = rng.random()
    if k < 0.3:      # cute computer data-chirps
        notes = [_osc(rng.uniform(0.022, 0.035), rng.choice(_DATA_HI), shape="soft",
                      drive=2.0, attack=0.002, release=0.006)
                 for _ in range(rng.randint(3, 6))]
        ev = _scale(_lowpass(_seq(*notes), 3500), 0.6)
    elif k < 0.52:   # short bitcrushed static burst
        ev = _lowpass(_noise(rng.uniform(0.04, 0.11), rng, attack=0.003, release=0.01,
                             hold=rng.randint(2, 5), levels=6), 4000)
        ev = _scale(ev, 0.55)
    elif k < 0.8:    # stutter: a crushed blip repeated rapidly
        grain = _crush(_bloop(rng.choice(_DATA_LO), 0.03, decay=20, release=0.01),
                       rng.randint(2, 4), 5)
        grain = _envelope(grain, 0.001, 0.003)
        ev = (grain + [0.0] * int(0.012 * SR)) * rng.randint(3, 6)
    else:            # crushed pitch dive "bwoww"
        ev = _osc(rng.uniform(0.08, 0.15), (rng.uniform(700, 1100), rng.uniform(120, 200)),
                  shape="soft", drive=1.5, attack=0.003, release=0.02)
        ev = _scale(_crush(ev, rng.randint(2, 6), 8), 0.8)
    return _envelope(ev, 0.001, 0.003)


def _glitch_layer(rng, dur, margin=0.02):
    """Glitch events laid end to end, all fully inside [margin, dur - margin]."""
    buf = [0.0] * _n(dur)
    t, misses = margin, 0
    while misses < 4:
        ev = _glitch_event(rng)
        if t + len(ev) / SR > dur - margin:
            misses += 1
            continue
        _add_into(buf, int(t * SR), ev)
        t += len(ev) / SR + rng.uniform(0.0, 0.06)
    return buf


# --------------------------------------------------------------------------
# Recipes: each takes a seeded RNG and returns (samples, peak_amplitude)
# --------------------------------------------------------------------------

def _boop(rng):
    return _bloop(lambda x: C5 * 1.5 ** min(1.0, x * 2.5), 0.14, bend=-0.08,
                  fm=1.0, decay=14, h2=0.08), 0.35


def _squeak(rng):
    return _bloop(lambda x: A5 * 1.5 ** min(1.0, x * 3.0), 0.12, bend=-0.15,
                  bend_t=0.01, fm=0.6, fm_ratio=2.0, vib=0.02, vib_rate=28,
                  decay=10), 0.32


def _pop(rng):  # bubble "plip": fast upward chirp
    return _osc(0.06, lambda x: 500 * 2.8 ** (x ** 0.5), fm=0.5, fm_decay=80,
                decay=45, attack=0.002, release=0.02), 0.33


def _boing(rng):
    return _osc(0.38, (G4, D5), vib=0.2, vib_end=0.01, vib_rate=14, fm=1.4,
                fm_decay=8, decay=5, h2=0.1, attack=0.003, release=0.08), 0.35


def _bwip(rng):
    return _bloop(lambda x: C5 * 2.0 ** (x ** 0.5), 0.10, bend=0.0, fm=0.7,
                  decay=12), 0.33


def _thud(rng):  # soft cartoon "bumf" with a tiny bounce
    body = _osc(0.2, lambda x: 70 + 150 * (1 - x) ** 3, fm=0.6, fm_decay=40,
                decay=16, h2=0.3, attack=0.002, release=0.06)
    puff = _lowpass(_noise(0.06, rng, decay=70), 600)
    bounce = _bloop(G4, 0.06, decay=30)
    return _mix((0, body), (0, puff, 0.8), (0.09, bounce, 0.25)), 0.35


def _chirp(rng):
    return _mix((0.0, _bloop(G5, 0.09, decay=18)),
                (0.075, _bloop(C6, 0.14, decay=12)),
                (0.07, _sparkle(rng, 0.2, 2), 0.4)), 0.33


def _giggle(rng):  # "hee-hee-hee": little falling blips
    parts = [(i * 0.075, _bloop(f, 0.055, bend=0.12, bend_t=0.03, vib=0.03,
                                vib_rate=35, decay=14))
             for i, f in enumerate((A5, E5, A5, E5, C6, A5))]
    return _mix(*parts), 0.32


def _tada(rng):  # C5 E5 G5 -> C6 with sparkle
    return _mix(
        (0.00, _bloop(C5, 0.22, decay=14)),
        (0.07, _bloop(E5, 0.22, decay=14)),
        (0.14, _bloop(G5, 0.22, decay=14)),
        (0.21, _bloop(C6, 0.5, decay=5, vib=0.006, vib_rate=6)),
        (0.21, _bell(E6, 0.4, decay=7), 0.3),
        (0.20, _sparkle(rng, 0.6, 5, air=0.05), 0.5),
    ), 0.35


def _grumble(rng):  # cute "hmph... grrr"
    hmph = _osc(0.14, lambda x: D4 * (1 - 0.25 * x), fm=1.2, fm_decay=15, h2=0.25,
                attack=0.01, release=0.04, decay=6)
    grr = _osc(0.32, lambda x: G3 * (1 + 0.08 * _sin(math.pi * x)), shape="soft",
               drive=1.6, trem=0.75, trem_rate=26, vib=0.03, vib_rate=5,
               attack=0.03, release=0.1)
    return _lowpass(_seq(hmph, 0.03, grr), 1400), 0.32


def _rage(rng):  # cute "grrRRR-hmph!" with a tiny stomp
    grr = _osc(0.42, lambda x: 180 * (1 + 0.5 * x ** 1.5), shape="soft", drive=2.2,
               trem=0.8, trem_rate=30, vib=0.04, vib_rate=7, attack=0.02, release=0.05)
    hmph = _bloop(lambda x: D4 * (1 - 0.3 * x), 0.12, bend=0.1, fm=1.5,
                  fm_decay=20, decay=8, h2=0.2)
    stomp = _osc(0.12, (120, 60), decay=30, attack=0.002, release=0.04, h2=0.3)
    return _mix((0, _lowpass(grr, 2000)), (0.45, hmph), (0.45, stomp, 0.5)), 0.35


def _key(rng):
    return _compress(_keyclick(rng), 2.5), 0.30


def _glitch(rng):
    return _lowpass(_glitch_layer(rng, 0.9), 6000), 0.30


def _snore(rng):  # breathy inhale with a soft rattle, then a little whistle
    inhale = _lowpass(_noise(0.42, rng, attack=0.25, release=0.12), 700)
    rattle = _osc(0.42, 70, shape="soft", drive=1.5, trem=0.6, trem_rate=18,
                  attack=0.25, release=0.12)
    whistle = _osc(0.32, lambda x: E5 * (1 + 0.1 * _sin(math.pi * x)) * (1 - 0.2 * x),
                   vib=0.01, vib_rate=6, attack=0.06, release=0.12)
    breath = _lowpass(_noise(0.32, rng, attack=0.06, release=0.12), 1500)
    return _mix((0, inhale, 1.6), (0, rattle, 0.35), (0.45, whistle, 0.45),
                (0.45, breath, 0.5)), 0.28


def _om(rng):
    # slightly detuned second voice gives a slow, calm beating; soft halo on top
    a = _osc(1.6, 136.1, h2=0.3, h3=0.1, attack=0.4, release=0.7)
    b = _osc(1.6, 136.1 * 1.003, h2=0.15, attack=0.5, release=0.7)
    halo = _osc(1.6, 136.1 * 4, attack=0.6, release=0.8)
    return _mix((0, a), (0, b, 0.5), (0, halo, 0.06)), 0.25


def _listen(rng):
    return _mix((0.0, _bell(G5, 0.30, decay=9)),
                (0.11, _bell(D6, 0.40, decay=7)),
                (0.11, _sparkle(rng, 0.3, 2), 0.35)), 0.33


def _ok(rng):
    return _mix((0, _bell(C6, 0.45, decay=6)),
                (0, _bell(C7, 0.25, decay=12, partials=_PURE), 0.25),
                (0.03, _sparkle(rng, 0.3, 2), 0.3)), 0.35


def _err(rng):  # soft "uh-oh"
    return _seq(
        _bloop(A4, 0.13, bend=-0.05, fm=0.5, decay=6, release=0.04),
        0.05,
        _bloop(lambda x: E4 * (1 - 0.08 * x), 0.2, bend=-0.05, fm=0.4, decay=5,
               vib=0.015, vib_rate=6, release=0.08),
    ), 0.30


def _bye(rng):  # G5 E5 C5
    return _mix(
        (0.00, _bloop(G5, 0.18, decay=12)),
        (0.13, _bloop(E5, 0.18, decay=12)),
        (0.26, _bloop(C5, 0.45, decay=5, vib=0.012, vib_rate=5.5, release=0.1)),
        (0.26, _sparkle(rng, 0.3, 2), 0.2),
    ), 0.33


def _yawn(rng):
    f = lambda x: 640 * 0.5 ** (x ** 1.3) * (1 + 0.12 * _sin(math.pi * min(1.0, x * 4)))
    voice = _osc(0.55, f, vib=0.02, vib_end=0.045, vib_rate=6, fm=0.5, fm_decay=3,
                 h2=0.1, attack=0.06, release=0.2)
    breath = _lowpass(_noise(0.55, rng, attack=0.06, release=0.2), 1200)
    return _mix((0, voice), (0, breath, 0.12)), 0.32


def _achoo(rng):  # "ah.. ah.. CHOO!"
    ah1 = _bloop(lambda x: E5 * 1.15 ** x, 0.14, bend=-0.05, attack=0.02, decay=3,
                 vib=0.02, vib_rate=8)
    ah2 = _bloop(lambda x: G5 * 1.2 ** x, 0.16, bend=-0.05, attack=0.02, decay=3,
                 vib=0.03, vib_rate=8)
    hiss = _band(_noise(0.18, rng, attack=0.003, release=0.05, decay=16), 1500, 6000)
    tone = _osc(0.14, (1300, 500), fm=0.6, fm_decay=10, decay=18, attack=0.002,
                release=0.04)
    choo = _mix((0, hiss, 0.8), (0, tone, 0.45))
    return _seq(ah1, 0.05, ah2, 0.06, choo), 0.35


def _whee(rng):
    voice = _osc(0.45, lambda x: C5 * 2.2 ** _sin(math.pi * x) * (1 - 0.15 * x),
                 vib=0.015, vib_rate=9, fm=0.5, fm_decay=2, h2=0.08,
                 attack=0.01, release=0.1)
    return _mix((0, voice), (0, _sparkle(rng, 0.45, 3), 0.35)), 0.33


def _nom(rng):  # "nom nom"
    def nom(f):
        return _lowpass(_bloop(lambda x: f * (1 - 0.15 * x), 0.085, bend=-0.15,
                               fm=0.8, fm_decay=20, h2=0.2, decay=14), 1500)
    return _seq(nom(G4), 0.05, nom(E4)), 0.33


def _love(rng):
    return _mix((0.00, _bell(E6, 0.40, decay=7)),
                (0.09, _bell(A6, 0.45, decay=6)),
                (0.00, _sparkle(rng, 0.55, 4, air=0.06), 0.5)), 0.30


def _think(rng):  # tiny "hm?"
    return _bloop(lambda x: A5 * (1 + 0.06 * x), 0.08, bend=-0.08, fm=0.4,
                  decay=18), 0.20


def _static(rng):  # TV static whoosh as the screen goes dark
    hiss = _noise(0.6, rng, attack=0.01, release=0.15, decay=3, hold=2, levels=12)
    hiss = _sweep_lp(hiss, 9000, 500)
    crackle = [0.0] * len(hiss)
    for _ in range(14):  # sparse soft pops
        _add_into(crackle, rng.randrange(len(hiss) - 200),
                  _lowpass(_noise(0.004, rng, attack=0.0005, release=0.002), 3000),
                  rng.uniform(0.3, 0.7))
    off = _osc(0.35, (600, 80), shape="soft", drive=1.5, attack=0.005, release=0.1)
    return _mix((0, hiss), (0, crackle), (0.05, off, 0.25)), 0.30


def _powerup(rng):  # warm rising sweep, then a sparkly C6-E6-G6-C7 arpeggio
    sweep = _osc(0.5, lambda x: 180 * 6.0 ** (x ** 0.8), fm=0.8, fm_ratio=2.0,
                 fm_decay=1.0, vib=0.01, vib_rate=12, h2=0.1, attack=0.02, release=0.06)
    return _mix(
        (0.0, sweep, 0.6),
        (0.38, _bell(C6, 0.3, decay=9)),
        (0.45, _bell(E6, 0.3, decay=9)),
        (0.52, _bell(G6, 0.3, decay=9)),
        (0.59, _bell(C7, 0.40, decay=6)),
        (0.45, _sparkle(rng, 0.5, 5, air=0.05), 0.4),
    ), 0.33


def _talk(f):
    def recipe(rng):  # "bwa": vowel-ish FM blip that bends up then down
        s = _osc(0.08, lambda x: f * (1 + 0.12 * _sin(math.pi * x)), fm=1.6,
                 fm_decay=25, h2=0.15, attack=0.004, release=0.03, decay=10)
        return _lowpass(s, 3000), 0.30
    return recipe


def _typing(rng):
    """LOOP: furious little laptop typing. Every click sits fully inside the
    buffer, so it starts and ends in silence and loops without a seam."""
    L = 1.6
    buf = [0.0] * _n(L)
    t, since_space = 0.012, 0
    while t < L - 0.12:   # longest click (spacebar) is ~0.105 s
        space = since_space > 6 and rng.random() < 0.3
        _add_into(buf, int(t * SR), _keyclick(rng, rng.uniform(0.55, 1.0), space))
        since_space = 0 if space else since_space + 1
        r = rng.random()
        if space:
            t += rng.uniform(0.11, 0.15)
        elif r < 0.25:
            t += rng.uniform(0.035, 0.05)    # quick burst
        elif r < 0.9:
            t += rng.uniform(0.06, 0.1)
        else:
            t += rng.uniform(0.13, 0.17)     # tiny hesitation
    return _compress(buf, 2.5), 0.30         # tanh(0) = 0: edges stay silent


def _glitch_loop(rng):
    """LOOP: digital meltdown over a low hum. Hum frequencies complete whole
    cycles in 2.4 s and events never cross the edge, so the seam is invisible."""
    L = 2.4
    n = _n(L)
    # all partials are sine-phase, so the buffer starts (and wraps) at ~0
    a = _sine_const(110.0, n)                   # 264 whole cycles
    oct_ = _sine_const(220.0, n)                # 528
    fifth = _sine_const(165.0, n)               # 396
    tw = TAU * 2.5 / SR                         # 6 whole wobbles
    hum = [(v + 0.3 * o + 0.2 * v * (3.0 - 4.0 * v * v) + 0.35 * q)
           * (0.8 + 0.2 * _sin(tw * i))
           for i, (v, o, q) in enumerate(zip(a, oct_, fifth))]
    events = _lowpass(_glitch_layer(rng, L, margin=0.03), 6000)
    return list(map(add, events, _scale(hum, 0.12))), 0.30


_RECIPES = {
    "boop": _boop, "squeak": _squeak, "pop": _pop, "boing": _boing,
    "bwip": _bwip, "thud": _thud, "chirp": _chirp, "giggle": _giggle,
    "tada": _tada, "grumble": _grumble, "rage": _rage, "key": _key,
    "glitch": _glitch, "snore": _snore, "om": _om, "listen": _listen,
    "ok": _ok, "err": _err, "bye": _bye, "yawn": _yawn, "achoo": _achoo,
    "whee": _whee, "nom": _nom, "love": _love, "think": _think,
    "typing": _typing, "glitch_loop": _glitch_loop, "static": _static,
    "powerup": _powerup, "talk1": _talk(E5), "talk2": _talk(G5),
    "talk3": _talk(A5),
}
_LOOPS = ("typing", "glitch_loop")


def _write_wav(path, samples):
    """Write float samples (|v| < 1) as 16-bit mono PCM."""
    pcm = array("h", [int(v * 32767.0) for v in samples])
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

class Sfx:
    names = tuple(_RECIPES)   # every sound name
    loops = _LOOPS            # names designed to loop seamlessly

    def __init__(self, cache_dir: str, enabled: bool = True):
        self.enabled = enabled
        self.names = tuple(_RECIPES)
        self._paths = {}   # name -> wav path, only for sounds that are ready
        self._last = {}    # name -> time.monotonic() of last play
        try:
            folder = os.path.join(cache_dir, VERSION)
            os.makedirs(folder, exist_ok=True)
            # The marker is written only after a full build, so a crash
            # mid-build (half-written WAV) triggers a rebuild next time.
            cached = os.path.isfile(os.path.join(folder, _MARKER))
        except Exception:
            return  # no usable cache dir -> every sound silently disabled

        all_ok = True
        for name, recipe in _RECIPES.items():
            path = os.path.join(folder, name + ".wav")
            try:
                if not (cached and os.path.isfile(path)):
                    # per-name seeded RNG: noise is identical on every build
                    samples, peak = recipe(random.Random(name))
                    _write_wav(path, _finish(samples, peak, loop=name in _LOOPS))
                self._paths[name] = path
            except Exception:
                all_ok = False  # bad sound -> just leave it disabled
        if all_ok and not cached:
            try:
                open(os.path.join(folder, _MARKER), "w").close()
            except Exception:
                pass

    def play(self, name: str, loop: bool = False) -> None:
        """Play a sound asynchronously (replacing whatever is playing).
        loop=True repeats it until stop() or another play()."""
        try:
            if not self.enabled or winsound is None:
                return
            path = self._paths.get(name)
            if path is None:
                return
            now = time.monotonic()
            if now - self._last.get(name, -1.0) < THROTTLE_S:
                return
            self._last[name] = now
            flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
            if loop:
                flags |= winsound.SND_LOOP
            winsound.PlaySound(path, flags)
        except Exception:
            pass

    def stop(self) -> None:
        """Stop whatever is playing (including loops)."""
        try:
            if winsound is not None:
                winsound.PlaySound(None, 0)
        except Exception:
            pass
