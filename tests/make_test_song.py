"""Synthesize a test song with a known chart, so the pipeline can be checked end to end.

Key of G, 100 BPM, 4/4. Expected chart:
  Intro   1 | 5 |
  Verse   1 | 1 | 4 | 5 |  1 | 1/3 | 4 | 5 |
  Chorus  4 | 5 | 1 | 6- |  x2
  Verse, Chorus
  Bridge  6- | 4 | 1 | 5 |  6- | 4 | (2- 5) | 5 |
  Chorus  x2, end on 1
"""
import sys
import numpy as np
import soundfile as sf

SR = 22050
BPM = 100
BEAT = 60 / BPM

NOTE = {"C": 0, "C#": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}
Q = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10]}


def hz(pc, octave):
    return 440.0 * 2 ** ((pc + 12 * (octave + 1) - 69) / 12)


def tone(f, dur, amp=0.2, harmonics=6, decay=1.5):
    t = np.arange(int(dur * SR)) / SR
    w = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, harmonics + 1))
    env = np.exp(-decay * t) * np.minimum(1, t * 200)
    return amp * w * env


def parse(sym):
    bass = None
    if "/" in sym:
        sym, bass = sym.split("/")
    root = sym[:2] if len(sym) > 1 and sym[1] in "#b" else sym[:1]
    return NOTE[root], Q[sym[len(root):]], (NOTE[bass] if bass else None)


def bars_spec():
    intro = [["G"], ["D"]]
    verse = [["G"], ["G"], ["C"], ["D"], ["G"], ["G/B"], ["C"], ["D"]]
    chorus = [["C"], ["D"], ["G"], ["Em"]] * 2
    bridge = [["Em"], ["C"], ["G"], ["D"], ["Em"], ["C"], ["Am", "D"], ["D"]]
    return intro + verse + chorus + verse + chorus + bridge + chorus + chorus + [["G"], ["G"]]


def main(out):
    bars = bars_spec()
    total = int((len(bars) * 4 + 4) * BEAT * SR)
    y = np.zeros(total)
    rng = np.random.default_rng(0)
    beat_i = 2  # small lead-in of silence
    for bar in bars:
        per = 4 // len(bar)
        for sym in bar:
            root, ivs, bass = parse(sym)
            start = int(beat_i * BEAT * SR)
            dur = per * BEAT
            for iv in ivs:
                pc = (root + iv) % 12
                seg = tone(hz(pc, 4 if pc < 7 else 3), dur, 0.12, decay=0.6)
                y[start:start + len(seg)] += seg
            bpc = bass if bass is not None else root
            for b in range(per):
                s = int((beat_i + b) * BEAT * SR)
                seg = tone(hz(bpc, 2), BEAT * 0.9, 0.35, harmonics=3, decay=3)
                y[s:s + len(seg)] += seg
            beat_i += per
        # drums for the bar
        bar_start = beat_i - 4
        for b in range(4):
            s = int((bar_start + b) * BEAT * SR)
            n = int(0.12 * SR)
            t = np.arange(n) / SR
            if b in (0, 2):  # kick
                y[s:s + n] += 0.6 * np.sin(2 * np.pi * (60 + 80 * np.exp(-30 * t)) * t) * np.exp(-25 * t)
            else:  # snare
                y[s:s + n] += 0.25 * rng.standard_normal(n) * np.exp(-30 * t)
            for h in (0, 0.5):  # hats
                hs = int((bar_start + b + h) * BEAT * SR)
                m = int(0.03 * SR)
                y[hs:hs + m] += 0.05 * rng.standard_normal(m) * np.exp(-150 * np.arange(m) / SR)
    y /= np.abs(y).max() * 1.1
    sf.write(out, y, SR)
    print("wrote", out, f"{len(y)/SR:.1f}s")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "test_song.wav")
