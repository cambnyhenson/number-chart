"""Audio -> beats, bars, chords, key.

Pipeline:
  1. load + harmonic/percussive split
  2. beat tracking (librosa)
  3. beat-synchronous chroma (harmony) and low-register chroma (bass)
  4. per-beat chord likelihoods vs. templates, smoothed with Viterbi
  5. downbeat phase: where chord changes + low-end hits line up
  6. key estimate from chord durations + Krumhansl profile
  7. group beats into bars, quantize to whole/half bars, detect slash basses
"""
from __future__ import annotations

import os

import numpy as np
import librosa

from .theory import QUALITIES, QUALITY_LIST, DIATONIC_MAJOR, chord_tones

SR = 22050
HOP = 512

KS_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KS_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def load_audio(path: str) -> np.ndarray:
    """Load any audio file. WAV/MP3/FLAC/OGG load directly; anything else (m4a, aac, wma…)
    is converted with ffmpeg, which must be installed and on PATH."""
    try:
        y, _ = librosa.load(path, sr=SR, mono=True)
        return y
    except Exception:
        pass
    import subprocess
    import tempfile
    from .tools import ffmpeg_path
    ff = ffmpeg_path()
    if not ff:
        raise RuntimeError("This file type needs ffmpeg (pip install imageio-ffmpeg), or convert it to MP3/WAV.")
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "x.wav")
        subprocess.run([ff, "-loglevel", "error", "-y", "-i", path, "-ac", "1",
                        "-ar", str(SR), wav], check=True)
        y, _ = librosa.load(wav, sr=SR, mono=True)
        return y


def load_audio_stereo(path: str, sr: int):
    """(2, n) float32 audio at `sr` for the stem separator (ffmpeg fallback like load_audio)."""
    try:
        y, _ = librosa.load(path, sr=sr, mono=False)
    except Exception:
        import subprocess
        import tempfile
        from .tools import ffmpeg_path
        with tempfile.TemporaryDirectory() as td:
            wav = os.path.join(td, "x.wav")
            subprocess.run([ffmpeg_path(), "-loglevel", "error", "-y", "-i", path, "-ac", "2",
                            "-ar", str(sr), wav], check=True)
            y, _ = librosa.load(wav, sr=sr, mono=False)
    if y.ndim == 1:
        y = np.stack([y, y])
    return y.astype(np.float32), sr


def _templates():
    chords, rows, priors = [], [], []
    for root in range(12):
        for q in QUALITY_LIST:
            v = np.zeros(12)
            for i in QUALITIES[q][0]:
                v[(root + i) % 12] = 1.0
            v[root] += 0.5  # root a bit stronger
            rows.append(v / np.linalg.norm(v))
            chords.append((root, q))
            priors.append(QUALITIES[q][3])
    return chords, np.array(rows), np.array(priors)


def _beat_sync(feat, beats, n_frames, agg=np.median):
    idx = np.concatenate([beats, [n_frames]]).astype(int)
    return librosa.util.sync(feat, idx, aggregate=agg, pad=False)


def _norm_cols(x, eps=1e-9):
    return x / (np.linalg.norm(x, axis=0, keepdims=True) + eps)


def _detect_key(labels, chords, beat_chroma, active):
    """Score all 24 keys by how well the detected chords fit, plus a chroma profile."""
    dur = {}
    for i, lab in enumerate(labels):
        if active[i]:
            dur[lab] = dur.get(lab, 0) + 1
    total = max(1, sum(dur.values()))
    mean_chroma = beat_chroma[:, active].mean(axis=1) if active.any() else beat_chroma.mean(axis=1)

    first = next((labels[i] for i in range(len(labels)) if active[i]), None)
    last = next((labels[i] for i in reversed(range(len(labels))) if active[i]), None)

    # blues / rock'n'roll: when most chords are dominant 7ths, a 1 7 and a 4 7 are at home in the key
    dom = sum(d for lab, d in dur.items() if chords[lab][1] in ("7", "9", "13")) / total
    bluesy = dom > 0.35

    best, best_score = None, -1e9
    for tonic in range(12):
        for mode in ("major", "minor"):
            major_tonic = tonic if mode == "major" else (tonic + 3) % 12
            fit = 0.0
            tonic_weight = 0.0
            for lab, d in dur.items():
                root, q = chords[lab]
                iv = (root - major_tonic) % 12
                if iv in DIATONIC_MAJOR and q in DIATONIC_MAJOR[iv]:
                    fit += d
                elif bluesy and q in ("7", "9", "13") and iv in (0, 5):
                    fit += d
                elif iv == 10 and q == "maj":  # bVII (mixolydian / rock)
                    fit += 0.5 * d
                elif iv in DIATONIC_MAJOR:  # right root, wrong quality
                    fit += 0.3 * d
                is_tonic = root == tonic and ((mode == "major" and q in ("maj", "maj7", "7"))
                                              or (mode == "minor" and q in ("min", "m7")))
                if is_tonic:
                    tonic_weight += d
            fit /= total
            tonic_weight /= total
            for edge in (first, last):
                if edge is not None:
                    r, q = chords[edge]
                    if r == tonic and ((mode == "major" and q in ("maj", "maj7")) or
                                       (mode == "minor" and q in ("min", "m7"))):
                        tonic_weight += 0.08
            prof = KS_MAJOR if mode == "major" else KS_MINOR
            ks = np.corrcoef(np.roll(prof, tonic), mean_chroma)[0, 1]
            score = fit + 0.6 * tonic_weight + 0.25 * ks
            if score > best_score:
                best, best_score = {"tonic": tonic, "mode": mode}, score
    return best


def _bass_for(root, quality, bass_vec, tone_ratio=1.4, other_ratio=2.5):
    """Return a slash-bass pitch class, or None if the root is in the bass."""
    b = bass_vec / (bass_vec.max() + 1e-9)
    bpc = int(np.argmax(b))
    if bpc == root:
        return None
    ratio = b[bpc] / (b[root] + 1e-9)
    if bpc in chord_tones(root, quality) and ratio > tone_ratio:
        return bpc
    if ratio > other_ratio:  # strong pedal / non-chord-tone bass, e.g. 4/5
        return bpc
    return None


def analyze(path: str, beats_per_bar: int = 4, bpm_hint: float | None = None,
            log=print) -> dict:
    log("Loading audio…")
    y = load_audio(path)
    duration = len(y) / SR

    log("Separating harmonic / percussive…")
    y_harm, y_perc = librosa.effects.hpss(y)

    log("Tracking beats…")
    onset_env = librosa.onset.onset_strength(y=y_perc, sr=SR, hop_length=HOP)
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset_env, sr=SR, hop_length=HOP,
                                           start_bpm=bpm_hint or 120.0,
                                           tightness=400 if bpm_hint else 100)
    tempo = float(np.atleast_1d(tempo)[0])
    beats = np.asarray(beats, dtype=int)
    if len(beats) < beats_per_bar * 4:
        raise ValueError("Couldn't find a steady beat in this file.")
    beat_times = librosa.frames_to_time(beats, sr=SR, hop_length=HOP)

    log("Computing harmony…")
    # Harmony from C3 up only, so a slash bass (G/B) doesn't turn into the wrong chord (Bm).
    chroma = librosa.feature.chroma_cqt(y=y_harm, sr=SR, hop_length=HOP,
                                        fmin=librosa.note_to_hz("C3"), n_octaves=4)
    n_frames = chroma.shape[1]
    beats = beats[beats < n_frames]
    beat_times = beat_times[: len(beats)]
    bchroma = _beat_sync(chroma, beats, n_frames)

    cqt_bass = np.abs(librosa.cqt(y_harm, sr=SR, hop_length=HOP,
                                  fmin=librosa.note_to_hz("C1"), n_bins=36, bins_per_octave=12))
    bass = cqt_bass.reshape(3, 12, -1).sum(axis=0)[:, :n_frames]
    bbass = _beat_sync(bass, beats, n_frames, agg=np.mean)

    rms = librosa.feature.rms(y=y, hop_length=HOP)[:, :n_frames]
    brms = _beat_sync(rms, beats, n_frames, agg=np.mean)[0]
    active = brms > 0.08 * np.percentile(brms, 95)

    log("Recognizing chords…")
    chords, T, priors = _templates()
    X = _norm_cols(bchroma)
    B = bbass / (bbass.max(axis=0, keepdims=True) + 1e-9)
    roots = np.array([c[0] for c in chords])
    sim = T @ X + 0.12 * B[roots, :]
    logits = 18.0 * sim + np.log(priors)[:, None]
    logits -= logits.max(axis=0, keepdims=True)
    probs = np.exp(logits)
    probs /= probs.sum(axis=0, keepdims=True)
    trans = librosa.sequence.transition_loop(len(chords), 0.75)
    labels = librosa.sequence.viterbi(probs, trans)

    log("Finding downbeats…")
    low_cqt = np.abs(librosa.cqt(y, sr=SR, hop_length=HOP,
                                 fmin=librosa.note_to_hz("C1"), n_bins=36, bins_per_octave=12))
    low_env = librosa.onset.onset_strength(S=librosa.amplitude_to_db(low_cqt, ref=np.max),
                                           sr=SR, hop_length=HOP)
    low = low_env[np.minimum(beats, len(low_env) - 1)]
    low = (low - low.mean()) / (low.std() + 1e-9)
    change = np.r_[1, (labels[1:] != labels[:-1]).astype(float)]
    change[~active] = 0
    best_phase, best = 0, -1e9
    idx = np.arange(len(beats))
    for p in range(beats_per_bar):
        down = (idx - p) % beats_per_bar == 0
        s = change[down].mean() - change[~down].mean() + 0.35 * (low[down].mean() - low[~down].mean())
        if s > best:
            best, best_phase = s, p

    log("Estimating key…")
    key = _detect_key(labels, chords, bchroma, active)

    log("Building bars…")
    bars = []
    half = beats_per_bar // 2 if beats_per_bar % 2 == 0 else None
    for start in range(best_phase, len(beats) - beats_per_bar + 1, beats_per_bar):
        sl = slice(start, start + beats_per_bar)
        labs = labels[sl]
        act = active[sl]
        if act.sum() < beats_per_bar / 2:
            bars.append({"t": round(float(beat_times[start]), 3), "chords": [
                {"root": None, "quality": "maj", "bass": None, "beats": beats_per_bar}]})
            continue

        def majority(seg):
            vals, counts = np.unique(seg, return_counts=True)
            top = vals[counts == counts.max()]
            return int(seg[0]) if seg[0] in top else int(top[0])

        if half:
            a, b = majority(labs[:half]), majority(labs[half:])
            parts = [(a, start, half)] if a == b else [(a, start, half), (b, start + half, half)]
            if len(parts) == 1:
                parts = [(a, start, beats_per_bar)]
        else:
            parts = [(majority(labs), start, beats_per_bar)]

        out = []
        for lab, s0, n in parts:
            root, q = chords[lab]
            bass_vec = bbass[:, s0:s0 + n].sum(axis=1)
            out.append({"root": int(root), "quality": q,
                        "bass": _bass_for(root, q, bass_vec), "beats": int(n)})
        bars.append({"t": round(float(beat_times[start]), 3), "chords": out})

    # trim silent bars at the ends
    def silent(b):
        return all(c["root"] is None for c in b["chords"])
    while bars and silent(bars[0]):
        bars.pop(0)
    while bars and silent(bars[-1]):
        bars.pop()

    return {"key": key, "tempo": round(tempo, 1), "beats_per_bar": beats_per_bar,
            "duration": round(duration, 2), "bars": bars}
