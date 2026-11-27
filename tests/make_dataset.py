"""Synthesize songs with known charts in random keys/tempos, for testing the learning loop.

    python tests/make_dataset.py OUT_DIR [N]

Writes OUT_DIR/<id>/audio.wav and chart.json (marked verified, bars aligned to the audio),
i.e. exactly what a library of verified charts looks like.
"""
import json
import random
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 22050
Q = {"maj": [0, 4, 7], "min": [0, 3, 7], "7": [0, 4, 7, 10], "m7": [0, 3, 7, 10], "maj7": [0, 4, 7, 11]}
# progressions in (degree semitones, quality); one entry per bar, tuples of two = split bar
PROGS = {
    "pop": [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")],
    "fifties": [(0, "maj"), (9, "min"), (5, "maj"), (7, "maj")],
    "country": [(0, "maj"), (0, "maj"), (5, "maj"), (0, "maj"), (0, "maj"), (0, "maj"), (7, "7"), (7, "7")],
    "blues": [(0, "7"), (0, "7"), (0, "7"), (0, "7"), (5, "7"), (5, "7"), (0, "7"), (0, "7"),
              (7, "7"), (5, "7"), (0, "7"), (7, "7")],
    "jazzy": [(2, "m7"), (7, "7"), (0, "maj7"), (0, "maj7")],
    "turn": [(0, "maj"), ((2, "min"), (7, "maj")), (0, "maj"), ((2, "min"), (7, "7"))],
}


def hz(pc, octave):
    return 440.0 * 2 ** ((pc + 12 * (octave + 1) - 69) / 12)


def tone(f, dur, amp, harmonics=6, decay=1.5):
    t = np.arange(int(dur * SR)) / SR
    w = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, harmonics + 1))
    return amp * w * np.exp(-decay * t) * np.minimum(1, t * 200)


def song(rng, tonic, bpm, prog_names):
    beat = 60 / bpm
    bars = []
    for name in prog_names:
        bars += PROGS[name] * 2
    total = int((len(bars) * 4 + 4) * beat * SR)
    y = np.zeros(total)
    lead = 2
    chart_bars = []
    noise = np.random.default_rng(rng.randint(0, 10**6))
    for bi, bar in enumerate(bars):
        parts = list(bar) if isinstance(bar[0], tuple) else [bar]
        per = 4 // len(parts)
        b0 = lead + bi * 4
        chords = []
        for pi, (deg, q) in enumerate(parts):
            root = (tonic + deg) % 12
            start = int((b0 + pi * per) * beat * SR)
            for iv in Q[q]:
                pc = (root + iv) % 12
                seg = tone(hz(pc, 4 if pc < 7 else 3), per * beat, 0.1, decay=0.6)
                y[start:start + len(seg)] += seg
            for k in range(per):
                s = int((b0 + pi * per + k) * beat * SR)
                seg = tone(hz(root, 2), beat * 0.9, 0.3, harmonics=3, decay=3)
                y[s:s + len(seg)] += seg
            chords.append({"root": root, "quality": q, "bass": None, "beats": per})
        for k in range(4):  # drums
            s = int((b0 + k) * beat * SR)
            n = int(0.1 * SR)
            t = np.arange(n) / SR
            y[s:s + n] += (0.5 * np.sin(2 * np.pi * (60 + 80 * np.exp(-30 * t)) * t) * np.exp(-25 * t) if k % 2 == 0
                           else 0.2 * noise.standard_normal(n) * np.exp(-30 * t))
        chart_bars.append({"t": round(b0 * beat, 3), "chords": chords})
    y /= np.abs(y).max() * 1.1
    lines = [{"label": "A", "bars": chart_bars[i:i + 4]} for i in range(0, len(chart_bars), 4)]
    chart = {"version": 1, "title": "", "artist": "", "key": {"tonic": tonic, "mode": "major"},
             "tempo": bpm, "beats_per_bar": 4, "sections": {"A": "A"}, "lines": lines, "verified": True,
             "_beats": [round((lead + i) * beat, 4) for i in range(len(bars) * 4)]}
    return y, chart


def main(out, n=10):
    rng = random.Random(7)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    names = list(PROGS)
    for i in range(n):
        tonic, bpm = rng.randrange(12), rng.choice([84, 96, 104, 112, 126, 138])
        progs = rng.sample(names, 2)
        y, chart = song(rng, tonic, bpm, progs)
        chart["title"] = f"Synth {i + 1} ({'+'.join(progs)})"
        d = out / f"synth-{i + 1}"
        d.mkdir(exist_ok=True)
        sf.write(d / "audio.wav", y, SR)
        (d / "chart.json").write_text(json.dumps(chart))
    print("wrote", n, "songs to", out)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10)
