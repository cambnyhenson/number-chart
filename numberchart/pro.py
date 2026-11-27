"""The "pro" engine: pretrained models + a decoder that can learn from your verified charts.

Two stages, on purpose:
  1. extract(path)   - slow, run once per song: beats/downbeats (Beat This), chord probabilities (BTC),
                       a clean bass line (Demucs) -> cached next to the chart as features.npz
  2. decode(feats)   - fast: turns the cached features into bars and chords, using tunable settings and
                       whatever has been learned from verified charts (numberchart.learn).
Training only ever re-runs stage 2, so tuning on dozens of songs takes seconds, not hours.
"""
from __future__ import annotations

import numpy as np
import librosa

from . import models
from .analyze import load_audio, _beat_sync, _detect_key, _bass_for, SR, HOP
from .theory import QUALITIES

# Decoder state space: BTC's 168 chords (12 roots x 14 qualities) + one "no chord" state.
STATES = [(i // 14, models.BTC_TO_APP[models.BTC_QUALITIES[i % 14]]) for i in range(168)]
N_STATE = 168
DEFAULT_PARAMS = {
    "self_p": 0.85,          # how strongly a chord tends to continue from beat to beat
    "slash_tone": 1.4,       # bass must be this much louder than the root to call a chord-tone slash (G/B)
    "slash_other": 2.5,      # ...and this much for a non-chord-tone bass (4/5)
    "prior_weight": 1.0,     # how much learned progressions count
    "bias_weight": 1.0,      # how much learned chord-type corrections count
    "ext_penalty": 0.6,      # damp rarely-wanted extensions (6, 9-family, dim7, aug) unless learned otherwise
}
RARE = {"6", "m6", "dim7", "aug", "sus2", "m7b5"}


# ---------------------------------------------------------------- stage 1
def extract(path: str, stems: bool = True, log=print) -> dict:
    log("Loading audio…")
    y = load_audio(path)
    duration = len(y) / SR

    log("Finding beats and downbeats…")
    beats, downbeats = models.beats_and_downbeats(y, SR, log)
    if len(beats) < 8:
        raise ValueError("Couldn't find a steady beat in this file.")

    log("Recognizing chords…")
    P, frame_sec = models.btc_probs(y, log)

    bass_src = None
    if stems:
        try:
            log("Separating the bass (stems)…")
            bass_src = models.separate(path, log)["bass"]
        except Exception as e:  # noqa: BLE001
            log(f"Stem separation unavailable ({e}); using the full mix for bass")
    if bass_src is None:
        bass_src = librosa.effects.harmonic(y)

    log("Lining everything up with the beat…")
    # beat-level chord probabilities: average BTC frames inside each beat
    edges = np.append(beats, duration)
    fi = lambda t: int(min(len(P) - 1, max(0, round(t / frame_sec))))  # noqa: E731
    bp = np.stack([P[fi(a):max(fi(a) + 1, fi(b))].mean(0) for a, b in zip(edges[:-1], edges[1:])])
    probs = np.concatenate([bp[:, :168], bp[:, 168:].sum(1, keepdims=True)], axis=1)  # X + N -> N

    frames = librosa.time_to_frames(beats, sr=SR, hop_length=HOP)
    cq = np.abs(librosa.cqt(bass_src, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C1"),
                            n_bins=36, bins_per_octave=12))
    bass12 = cq.reshape(3, 12, -1).sum(axis=0)
    nf = bass12.shape[1]
    frames = np.clip(frames, 0, nf - 1)
    bass = _beat_sync(bass12, frames, nf, agg=np.mean)

    chroma = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C3"), n_octaves=4)
    chroma = _beat_sync(chroma, np.clip(frames, 0, chroma.shape[1] - 1), chroma.shape[1])
    rms = librosa.feature.rms(y=y, hop_length=HOP)
    brms = _beat_sync(rms, np.clip(frames, 0, rms.shape[1] - 1), rms.shape[1], agg=np.mean)[0]

    # downbeats -> flags on the nearest beat
    is_down = np.zeros(len(beats), dtype=bool)
    for d in downbeats:
        is_down[int(np.argmin(np.abs(beats - d)))] = True

    return {"beats": beats.astype("float32"), "is_down": is_down, "probs": probs.astype("float32"),
            "bass": bass.astype("float32"), "chroma": chroma.astype("float32"), "rms": brms.astype("float32"),
            "duration": np.float32(duration), "engine": "pro-1", "stems": bool(stems)}


def save_features(feats: dict, file):
    np.savez_compressed(file, **{k: np.asarray(v) for k, v in feats.items()})


def load_features(file) -> dict:
    z = np.load(file, allow_pickle=False)
    out = {k: z[k] for k in z.files}
    out["engine"] = str(out["engine"])
    return out


# ---------------------------------------------------------------- stage 2
def class_of(root: int, quality: str, tonic: int) -> str:
    """Key-relative chord class, e.g. '7:maj' = the 5 chord. Works the same in every key."""
    return f"{(root - tonic) % 12}:{quality}"


def _viterbi(probs, trans):
    p = probs.T / (probs.T.sum(axis=0, keepdims=True) + 1e-12)
    return librosa.sequence.viterbi(p, trans)


def _transitions(self_p, tonic=None, learned=None, prior_weight=1.0):
    n = N_STATE + 1
    if not learned or tonic is None or not learned.get("trans"):
        return librosa.sequence.transition_loop(n, self_p)
    cls = [class_of(r, q, tonic) for r, q in STATES] + ["N"]
    trans_l = learned["trans"]
    T = np.full((n, n), 1.0)
    for i, ci in enumerate(cls):
        row = trans_l.get(ci)
        if row:
            T[i] = 1.0 + prior_weight * 50.0 * np.array([row.get(cj, 0.0) for cj in cls])
    np.fill_diagonal(T, 0)
    T = (1 - self_p) * T / T.sum(axis=1, keepdims=True)
    np.fill_diagonal(T, self_p)
    return T


def _apply_bias(probs, tonic, params, learned):
    pr = probs.copy()
    for s, (r, q) in enumerate(STATES):
        w = 1.0
        if learned and learned.get("bias"):
            w = learned["bias"].get(class_of(r, q, tonic), 1.0) ** params["bias_weight"]
        elif q in RARE:
            w = params["ext_penalty"]
        pr[:, s] *= w
    return pr


def decode(feats: dict, params: dict | None = None, learned: dict | None = None,
           beats_per_bar_hint: int | None = None) -> dict:
    params = {**DEFAULT_PARAMS, **((learned or {}).get("params") or {}), **(params or {})}
    beats, is_down, probs = feats["beats"], feats["is_down"], feats["probs"]
    rms, bass, chroma = feats["rms"], feats["bass"], feats["chroma"]
    active = rms > 0.08 * np.percentile(rms, 95)
    probs = probs.copy()
    probs[~active, :N_STATE] *= 0.05  # silence leans toward "no chord"

    # pass 1: plain decode -> key
    lab1 = _viterbi(_apply_bias(probs, 0, {**params, "bias_weight": 0}, None), _transitions(params["self_p"]))
    chords_for_key = STATES + [(0, "maj")]
    act_key = active & (lab1 != N_STATE)
    key = _detect_key(lab1, chords_for_key, chroma, act_key if act_key.any() else active)

    # pass 2: with what's been learned, relative to the key
    lab = _viterbi(_apply_bias(probs, key["tonic"], params, learned),
                   _transitions(params["self_p"], key["tonic"], learned, params["prior_weight"]))

    # bars from downbeats
    down_idx = list(np.flatnonzero(is_down))
    if len(down_idx) < 4:  # no usable downbeats: fall back to a fixed grid
        bpb = beats_per_bar_hint or 4
        down_idx = list(range(0, len(beats), bpb))
    lengths = np.diff(down_idx)
    bpb = int(np.bincount(lengths).argmax()) if len(lengths) else (beats_per_bar_hint or 4)
    bounds = down_idx + [min(len(beats), down_idx[-1] + bpb)]

    bars = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        n = b - a
        if n <= 0:
            continue
        labs = lab[a:b]
        bar = {"t": round(float(beats[a]), 3), "chords": []}
        if n != bpb and 1 <= n <= 7:
            bar["marks"] = {"ts": f"{n}/4"}
        if active[a:b].sum() < n / 2 or (labs == N_STATE).all():
            bar["chords"] = [{"root": None, "quality": "maj", "bass": None, "beats": n}]
            bars.append(bar)
            continue

        def majority(seg):
            vals, counts = np.unique(seg, return_counts=True)
            top = vals[counts == counts.max()]
            return int(seg[0]) if seg[0] in top else int(top[0])

        parts = []
        if n % 2 == 0 and n >= 2:
            h = n // 2
            x, y = majority(labs[:h]), majority(labs[h:])
            parts = [(x, a, n)] if x == y else [(x, a, h), (y, a + h, h)]
        else:
            parts = [(majority(labs), a, n)]
        for s, s0, cnt in parts:
            if s == N_STATE:
                bar["chords"].append({"root": None, "quality": "maj", "bass": None, "beats": int(cnt)})
                continue
            r, q = STATES[s]
            bv = bass[:, s0:s0 + cnt].sum(axis=1)
            bar["chords"].append({"root": int(r), "quality": q, "beats": int(cnt),
                                  "bass": _bass_for(r, q, bv, params["slash_tone"], params["slash_other"])})
        bars.append(bar)

    def silent(b):
        return all(c["root"] is None for c in b["chords"])
    while bars and silent(bars[0]):
        bars.pop(0)
    while bars and silent(bars[-1]):
        bars.pop()

    ibi = np.median(np.diff(beats)) if len(beats) > 1 else 0.5
    return {"key": key, "tempo": round(float(60.0 / ibi), 1), "beats_per_bar": bpb,
            "duration": round(float(feats["duration"]), 2), "bars": bars, "engine": str(feats["engine"])}
