"""Render a chart (e.g. a Billboard reference chart) to synthetic audio, optionally shifted / sped up.

    python tests/render_chart.py BILLBOARD_ID OUT.wav [offset_s] [scale]

recording_time = scale * chart_time + offset, so the aligner should find those two numbers back.
Compound meters (12/8, 6/8) get triplet hi-hats, so the meter detector has something to hear.
"""
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, __file__.rsplit("/tests/", 1)[0])
from numberchart import billboard  # noqa: E402
from numberchart.reference import chord_segments  # noqa: E402
from numberchart.theory import QUALITIES  # noqa: E402

SR = 22050


def hz(pc, octave):
    return 440.0 * 2 ** ((pc + 12 * (octave + 1) - 69) / 12)


def tone(f, dur, amp, harmonics=6, decay=1.5):
    t = np.arange(int(max(0.01, dur) * SR)) / SR
    w = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, harmonics + 1))
    return amp * w * np.exp(-decay * t) * np.minimum(1, t * 200)


def add(y, start, seg):
    s = int(start * SR)
    if s < 0 or s >= len(y):
        return
    seg = seg[:len(y) - s]
    y[s:s + len(seg)] += seg


def render(chart, offset=0.0, scale=1.0, seed=0):
    rng = np.random.default_rng(seed)
    segs = chord_segments(chart)
    end = scale * segs[-1][1] + offset + 2
    y = np.zeros(int(end * SR))
    compound = chart.get("meter") in ("12/8", "6/8")
    for s0, s1, r, q in segs:
        a, b = scale * s0 + offset, scale * s1 + offset
        if r is None:
            continue
        for iv in QUALITIES.get(q, QUALITIES["maj"])[0]:
            pc = (r + iv) % 12
            add(y, a, tone(hz(pc, 4 if pc < 7 else 3), b - a, 0.08, decay=0.4))
        add(y, a, tone(hz(r, 2), b - a, 0.25, harmonics=3, decay=1.2))
    # drums on the beat grid of each bar
    for ln in chart["lines"]:
        for bar in ln["bars"]:
            if bar.get("t") is None or not bar.get("chords"):
                continue
            nb = sum(c["beats"] for c in bar["chords"])
            bt = 60.0 / chart["tempo"] * scale
            t0 = scale * bar["t"] + offset
            for k in range(nb):
                tk = t0 + k * bt
                n = int(0.1 * SR)
                tt = np.arange(n) / SR
                if k % 2 == 0:
                    add(y, tk, 0.5 * np.sin(2 * np.pi * (60 + 80 * np.exp(-30 * tt)) * tt) * np.exp(-25 * tt) * (1.4 if k == 0 else 1))
                else:
                    add(y, tk, 0.3 * rng.standard_normal(n) * np.exp(-30 * tt))
                subs = 3 if compound else 2
                for j in range(subs):
                    hh = int(0.03 * SR)
                    add(y, tk + j * bt / subs, (0.12 if j else 0.18) * rng.standard_normal(hh) * np.exp(-120 * np.arange(hh) / SR))
    return y / (np.abs(y).max() * 1.1)


if __name__ == "__main__":
    e = billboard.catalog()[sys.argv[1]]
    c = billboard.parse(e)
    y = render(c, float(sys.argv[3]) if len(sys.argv) > 3 else 0.0, float(sys.argv[4]) if len(sys.argv) > 4 else 1.0)
    sf.write(sys.argv[2], y, SR)
    print(c["title"], c["meter"], len(y) / SR)
