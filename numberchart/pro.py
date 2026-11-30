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
from .theory import QUALITIES, DIATONIC_MAJOR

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
    "key_switch": 5.0,       # how much evidence (in bars of chords that fit) a key change needs; 99 = never
    "key_window": 4,         # bars on each side looked at when judging which key a bar is in
    "key_min_bars": 8,       # shortest stretch that counts as being in a new key
    "key_prior": 2.0,        # how much the usual key-change moves (up a half/whole step) are preferred
    "eighth_tempo": 140.0,   # a 6-beat bar faster than this is eighth notes, i.e. 6/8 or 12/8
    "triplet_ratio": 0.8,    # triplet-vs-straight subdivision strength that means 12/8 / 6/8 feel
    "twelve_below": 75.0,    # compound feel slower than this (dotted-quarter bpm) is charted 12/8, else 6/8
}
COMPOUND = {"12/8", "6/8"}
# How key changes move in the McGill Billboard songs (111 changes): up a half step 43, whole step 28, down a
# whole step 9, up a minor 3rd 8, ... up a 4th 3, up a 5th 2. Extra cost = log(how much rarer than a half step).
_MOVES = {1: 43, 2: 28, 10: 9, 3: 8, 9: 7, 4: 5, 8: 5, 5: 3, 7: 2, 11: 1, 6: 1}
KEY_MOVE_COST = np.array([0.0] + [float(np.log((43 + 1) / (_MOVES.get(i, 0) + 1))) for i in range(1, 12)])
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

    # onset strength at 12 evenly spaced points inside each beat: tells straight 8ths from triplet feel
    env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    ibi_all = np.diff(np.append(beats, beats[-1] + (np.median(np.diff(beats)) if len(beats) > 1 else 0.5)))
    pts = beats[:, None] + ibi_all[:, None] * (np.arange(12)[None, :] / 12.0)
    pf = np.clip(librosa.time_to_frames(pts, sr=SR, hop_length=HOP), 0, len(env) - 1)
    sub = env[pf]

    # downbeats -> flags on the nearest beat
    is_down = np.zeros(len(beats), dtype=bool)
    for d in downbeats:
        is_down[int(np.argmin(np.abs(beats - d)))] = True

    return {"beats": beats.astype("float32"), "is_down": is_down, "probs": probs.astype("float32"),
            "bass": bass.astype("float32"), "chroma": chroma.astype("float32"), "rms": brms.astype("float32"),
            "sub": sub.astype("float32"),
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


def _regroup(feats: dict, phase: int, k: int = 3) -> dict:
    """Beats -> every k-th beat (eighth-note pulse -> dotted quarters)."""
    m = min(len(feats["beats"]), len(feats["rms"]), feats["bass"].shape[1], feats["chroma"].shape[1], len(feats["probs"]))
    n = (m - phase) // k
    if n < 8:
        return feats
    sl = lambda a: a[phase:phase + n * k].reshape(n, k, *a.shape[1:])  # noqa: E731
    out = dict(feats)
    out["beats"] = feats["beats"][phase:phase + n * k:k]
    out["is_down"] = sl(feats["is_down"]).any(axis=1)
    out["probs"] = sl(feats["probs"]).mean(axis=1)
    out["rms"] = sl(feats["rms"]).mean(axis=1)
    out["bass"] = feats["bass"][:, phase:phase + n * k].reshape(12, n, k).mean(axis=2)
    out["chroma"] = feats["chroma"][:, phase:phase + n * k].reshape(12, n, k).mean(axis=2)
    out.pop("sub", None)
    return out


def triplet_ratio(feats: dict) -> float | None:
    """Triplet-vs-straight feel inside the beat: strength of the 3-per-beat pulse over the 2-per-beat one.

    Taken from the spectrum of the onset pattern, so it doesn't matter where in the beat the onset
    detector's peaks land (they lag the beat a little, more at fast tempos)."""
    sub = feats.get("sub")
    if sub is None or len(sub) < 8:
        return None
    s = sub / (sub.sum(axis=1, keepdims=True) + 1e-9)
    rms = feats["rms"]
    if len(rms) >= len(s):
        s = s[rms[:len(s)] > 0.08 * np.percentile(rms, 95)]
    if len(s) < 8:
        return None
    F = np.abs(np.fft.rfft(s, axis=1)).mean(axis=0)
    return float(F[3] / (F[2] + 1e-9))


def _meter(feats: dict, params: dict, hint: int | None):
    """(features, meter string, beats per bar). Detects 12/8 & 6/8 and re-counts the beat if needed."""
    beats, is_down = feats["beats"], feats["is_down"]
    down_idx = np.flatnonzero(is_down)
    if len(down_idx) < 4:
        b = hint or 4
        return feats, f"{b}/4", b
    lengths = np.diff(down_idx)
    bpb = int(np.bincount(lengths).argmax())
    ibi = float(np.median(np.diff(beats)))
    tempo = 60.0 / ibi
    if bpb in (6, 12) and tempo >= params["eighth_tempo"]:          # the tracker counted eighth notes
        g = _regroup(feats, int(down_idx[0] % 3))
        dotted = tempo / 3
        if bpb == 12 or dotted < params["twelve_below"]:
            if bpb == 6:  # pair 6/8 bars into 12/8 bars
                d = np.flatnonzero(g["is_down"])
                g["is_down"] = np.zeros_like(g["is_down"])
                g["is_down"][d[::2]] = True
            return g, "12/8", 4
        return g, "6/8", 2
    tr = triplet_ratio(feats)
    if bpb in (2, 4) and tr is not None and tr >= params["triplet_ratio"]:  # dotted-quarter pulse, triplet feel
        if bpb == 2 and tempo < params["twelve_below"]:
            d = down_idx[::2]
            g = dict(feats)
            g["is_down"] = np.zeros_like(is_down)
            g["is_down"][d] = True
            return g, "12/8", 4
        return feats, ("12/8" if bpb == 4 else "6/8"), bpb
    return feats, f"{bpb}/4", bpb


FAM = {"maj": "maj", "maj7": "maj", "6": "maj", "add9": "maj", "maj9": "maj", "sus4": "maj", "sus2": "maj",
       "7": "dom", "9": "dom", "13": "dom", "7sus": "dom", "min": "min", "m7": "min", "m6": "min", "m9": "min",
       "m11": "min", "dim": "dim", "m7b5": "dim", "dim7": "dim", "aug": "aug", "5": "pow"}
SIG_FIT = {0: {"maj"}, 2: {"min"}, 4: {"min"}, 5: {"maj"}, 7: {"maj", "dom"}, 9: {"min"}, 11: {"dim"}}


def _fit_sig(r: int, q: str, sig: int, bluesy: bool = False) -> float:
    """How well chord (r, q) belongs to the major key whose tonic is sig (its relative minor included)."""
    iv = (r - sig) % 12
    f = FAM.get(q, "maj")
    if iv in SIG_FIT and (f in SIG_FIT[iv] or f == "pow"):
        return 1.0
    if bluesy and f == "dom" and iv in (0, 5):   # 1 7 and 4 7 in blues / rock'n'roll
        return 1.0
    if iv == 10 and f == "maj":                 # bVII, everywhere in rock and country
        return 0.5
    if f == "dom" and iv in (2, 4, 9):           # secondary dominants: 2 7, 3 7, 6 7
        return 0.4
    if iv == 5 and f == "min":                   # borrowed 4-
        return 0.3
    return 0.0


def key_regions(lab, active, bounds, chroma, base_key, params):
    """Per bar, the key signature (as a major tonic). One HMM over the 12 signatures with a switch cost."""
    nb = len(bounds) - 1
    rel = lambda k: k["tonic"] if k["mode"] == "major" else (k["tonic"] + 3) % 12  # noqa: E731
    base = rel(base_key)
    if params["key_switch"] >= 50 or nb < 2 * params["key_min_bars"]:
        return [base] * nb
    E = np.zeros((nb, 12))
    played = [STATES[x] for x, ok in zip(lab, active) if ok and x != N_STATE]
    bluesy = bool(played) and sum(FAM.get(q) == "dom" for _, q in played) / len(played) > 0.35
    fit = {}
    for i, (a, b) in enumerate(zip(bounds[:-1], bounds[1:])):
        for t in range(a, b):
            if not active[t] or lab[t] == N_STATE:
                continue
            if lab[t] not in fit:
                r, q = STATES[lab[t]]
                fit[lab[t]] = np.array([_fit_sig(r, q, sig, bluesy) for sig in range(12)])
            E[i] += fit[lab[t]]
        E[i] /= max(1, b - a)
    w = int(params["key_window"])
    ker = np.ones(2 * w + 1)
    Es = np.stack([np.convolve(E[:, k], ker, mode="same") for k in range(12)], axis=1)
    # Viterbi: maximize sum of evidence minus switch cost (cheaper for the usual moves: up a half/whole step)
    d = (np.arange(12)[None, :] - np.arange(12)[:, None]) % 12
    cost = params["key_switch"] + params["key_prior"] * KEY_MOVE_COST[d]
    np.fill_diagonal(cost, 0.0)
    score = Es[0] - cost[base]  # starting anywhere but the song's key costs like a key change
    back = np.zeros((nb, 12), dtype=int)
    for i in range(1, nb):
        cand = score[:, None] - cost          # from key a (row) to key b (column)
        back[i] = cand.argmax(axis=0)
        score = cand.max(axis=0) + Es[i]
    path = [int(score.argmax())]
    for i in range(nb - 1, 0, -1):
        path.append(int(back[i, path[-1]]))
    path = path[::-1]
    # drop stretches too short to be a real key change
    mn = int(params["key_min_bars"])
    changed = True
    while changed:
        changed = False
        runs, i = [], 0
        while i < nb:
            j = i
            while j < nb and path[j] == path[i]:
                j += 1
            runs.append((i, j))
            i = j
        for ri, (i, j) in enumerate(runs):
            if j - i < mn and len(runs) > 1:
                fill = path[runs[ri - 1][0]] if ri > 0 else path[runs[ri + 1][0]]
                path[i:j] = [fill] * (j - i)
                changed = True
                break
    # a trip to the 4 or the 5 that comes back home is the bridge leaning there, not a new key
    runs, i = [], 0
    while i < nb:
        j = i
        while j < nb and path[j] == path[i]:
            j += 1
        runs.append([i, j, path[i]])
        i = j
    for ri in range(1, len(runs) - 1):
        prev_k, k, next_k = runs[ri - 1][2], runs[ri][2], runs[ri + 1][2]
        if prev_k == next_k and (k - prev_k) % 12 in (5, 7):
            path[runs[ri][0]:runs[ri][1]] = [prev_k] * (runs[ri][1] - runs[ri][0])
            runs[ri][2] = prev_k
    return path


def _fit_len(feats: dict) -> dict:
    """Every per-beat array the same length as beats (beats past the end of the audio get the last value)."""
    n = len(feats["beats"])
    out = dict(feats)
    for k in ("rms", "probs", "is_down", "sub"):
        a = feats.get(k)
        if a is not None and len(a) != n:
            out[k] = a[:n] if len(a) > n else np.concatenate([a, np.repeat(a[-1:], n - len(a), axis=0)])
    for k in ("bass", "chroma"):
        a = feats[k]
        if a.shape[1] != n:
            out[k] = a[:, :n] if a.shape[1] > n else np.concatenate([a, np.repeat(a[:, -1:], n - a.shape[1], axis=1)], axis=1)
    return out


def decode(feats: dict, params: dict | None = None, learned: dict | None = None,
           beats_per_bar_hint: int | None = None) -> dict:
    params = {**DEFAULT_PARAMS, **((learned or {}).get("params") or {}), **(params or {})}
    feats, meter, bpb_m = _meter(_fit_len(feats), params, beats_per_bar_hint)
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

    # bars from downbeats
    down_idx = list(np.flatnonzero(is_down))
    if len(down_idx) < 4:  # no usable downbeats: fall back to a fixed grid
        bpb = beats_per_bar_hint or 4
        down_idx = list(range(0, len(beats), bpb))
    lengths = np.diff(down_idx)
    bpb = int(np.bincount(lengths).argmax()) if len(lengths) else bpb_m
    bounds = down_idx + [min(len(beats), down_idx[-1] + bpb)]

    # key changes: which key is each bar in? (as signature; mode follows the song's key)
    sigs = key_regions(lab1, active, bounds, chroma, key, params)
    rel0 = key["tonic"] if key["mode"] == "major" else (key["tonic"] + 3) % 12
    bar_keys = [{"tonic": int((key["tonic"] + sg - rel0) % 12), "mode": key["mode"]} for sg in sigs]

    # pass 2: with what's been learned, relative to the key of each region
    lab = np.zeros(len(beats), dtype=int)
    i = 0
    while i < len(sigs):
        j = i
        while j < len(sigs) and sigs[j] == sigs[i]:
            j += 1
        a, b = bounds[i], (bounds[j] if j < len(bounds) else len(beats))
        if j == len(sigs):
            b = len(beats)
        if i == 0:
            a = 0
        if b > a:
            t = bar_keys[i]["tonic"]
            lab[a:b] = _viterbi(_apply_bias(probs[a:b], t, params, learned),
                                _transitions(params["self_p"], t, learned, params["prior_weight"]))
        i = j

    bars = []
    unit = "8" if meter in COMPOUND else "4"
    for bi, (a, b) in enumerate(zip(bounds[:-1], bounds[1:])):
        n = b - a
        if n <= 0:
            continue
        labs = lab[a:b]
        bar = {"t": round(float(beats[a]), 3), "chords": []}
        if bi > 0 and bar_keys[bi] != bar_keys[bi - 1]:
            bar["key"] = bar_keys[bi]
        if n != bpb and 1 <= n <= 7:
            bar["marks"] = {"ts": f"{n * 3}/8" if unit == "8" else f"{n}/4"}
        if active[a:b].sum() < n / 2 or (labs == N_STATE).all():
            bar["chords"] = [{"root": None, "quality": "maj", "bass": None, "beats": int(n)}]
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
        if len(bars) > 1 and bars[0].get("key") is None and bars[1].get("key"):
            bars[1].pop("key")
        bars.pop(0)
    while bars and silent(bars[-1]):
        bars.pop()
    first_key = bar_keys[0]
    for bi, (a, b) in enumerate(zip(bounds[:-1], bounds[1:])):  # chart key = key of the first bar shown
        if bars and abs(beats[a] - bars[0]["t"]) < 1e-3:
            first_key = bar_keys[bi]
            break
    if bars:
        bars[0].pop("key", None)

    ibi = np.median(np.diff(beats)) if len(beats) > 1 else 0.5
    return {"key": first_key, "tempo": round(float(60.0 / ibi), 1), "beats_per_bar": bpb, "meter": meter,
            "duration": round(float(feats["duration"]), 2), "bars": bars, "engine": str(feats["engine"])}
