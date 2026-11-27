"""Fine-tune the pro engine from charts you've verified.

What gets learned (all stored in learned.json, all key-independent because they're in Nashville terms):
  * trans  - your progressions: after a 2- what usually comes next, how often 5 goes to 1, ...
  * bias   - per chord class (e.g. "the 6-", "the 5 7"), how much the model over/under-calls it on your music
  * params - decoder settings (chord stickiness, slash-bass thresholds, how much to trust the above)

Honesty check: with 5+ verified songs, accuracy is measured with k-fold cross-validation, i.e. each song
is scored by a model that never saw it. "After" numbers on songs it trained on would be flattering lies.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

import numpy as np

from . import pro

FAMILY = {"maj": "maj", "6": "maj", "maj7": "maj", "add9": "maj", "maj9": "maj",
          "min": "min", "m7": "min", "m6": "min", "m9": "min", "m11": "min",
          "7": "dom", "9": "dom", "11": "dom", "13": "dom", "7sus": "dom", "7b9": "dom", "7#9": "dom", "alt": "dom",
          "dim": "dim", "dim7": "dim", "m7b5": "dim", "aug": "aug", "sus4": "sus", "sus2": "sus"}
SEARCH = [("self_p", [0.75, 0.8, 0.85, 0.9, 0.94]), ("prior_weight", [0.0, 0.5, 1.0, 2.0]),
          ("bias_weight", [0.0, 0.5, 1.0]), ("slash_tone", [1.2, 1.4, 1.8, 2.5]),
          ("slash_other", [2.0, 2.5, 3.5, 99.0])]


# ------------------------------------------------------------ data
def _key_at(chart, li):
    for i in range(li, -1, -1):
        if chart["lines"][i].get("key"):
            return chart["lines"][i]["key"]
    return chart["key"]


def beat_labels(chart: dict, beats: np.ndarray):
    """Per-beat (root, quality, bass, tonic) from a chart's bars (by their audio time); None = unknown."""
    n = len(beats)
    out = [None] * n
    downs = set()
    ibi = float(np.median(np.diff(beats))) if n > 1 else 0.5
    for li, line in enumerate(chart["lines"]):
        tonic = _key_at(chart, li)["tonic"]
        for bar in line["bars"]:
            t = bar.get("t")
            if t is None or not bar.get("chords"):
                continue
            b0 = int(np.argmin(np.abs(beats - t)))
            if abs(beats[b0] - t) > 0.35 * ibi:
                continue
            downs.add(b0)
            pos = b0
            for ch in bar["chords"]:
                for _ in range(max(1, int(ch.get("beats", 1)))):
                    if pos < n:
                        out[pos] = (ch["root"], ch["quality"], ch.get("bass"), tonic)
                    pos += 1
    return out, downs


def _pred_chart(res):
    return {"key": res["key"], "lines": [{"bars": res["bars"]}]}


# ------------------------------------------------------------ scoring
def score(truth, tdown, pred, pdown) -> dict:
    n = root = fam = exact = bass = 0
    for t, p in zip(truth, pred):
        if t is None:
            continue
        n += 1
        if t[0] is None or p is None or p[0] is None:
            ok = (t[0] is None) and (p is None or p[0] is None)
            root += ok; fam += ok; exact += ok; bass += ok
            continue
        if t[0] == p[0]:
            root += 1
            if FAMILY.get(t[1]) == FAMILY.get(p[1]):
                fam += 1
            if t[1] == p[1]:
                exact += 1
        tb = t[2] if t[2] is not None else t[0]
        pb = p[2] if p[2] is not None else p[0]
        bass += tb == pb
    d = len(tdown & pdown) / max(1, len(tdown))
    n = max(1, n)
    return {"beats": n, "root": root / n, "chord": fam / n, "exact": exact / n, "bass": bass / n, "downbeat": d}


def objective(s: dict) -> float:
    return s["chord"] + 0.3 * s["bass"] + 0.2 * s["root"]


def evaluate(songs, learned=None) -> dict:
    tot = {"root": 0, "chord": 0, "exact": 0, "bass": 0, "downbeat": 0, "beats": 0, "key": 0}
    for s in songs:
        res = pro.decode(s["feats"], learned=learned)
        pred, pdown = beat_labels(_pred_chart(res), s["feats"]["beats"])
        sc = score(s["truth"], s["tdown"], pred, pdown)
        w = sc["beats"]
        for k in ("root", "chord", "exact", "bass", "downbeat"):
            tot[k] += sc[k] * w
        tot["beats"] += w
        tk, pk = s["key"], res["key"]
        rel = lambda k: k["tonic"] if k["mode"] == "major" else (k["tonic"] + 3) % 12  # noqa: E731
        tot["key"] += rel(tk) == rel(pk)
    b = max(1, tot["beats"])
    out = {k: round(tot[k] / b, 4) for k in ("root", "chord", "exact", "bass", "downbeat")}
    out["key"] = round(tot["key"] / max(1, len(songs)), 4)
    out["songs"] = len(songs)
    return out


# ------------------------------------------------------------ fitting
def fit(songs, log=print) -> dict:
    """learned dict from a list of songs (each: feats, truth, tdown, key)."""
    # 1. progressions, in key-relative classes
    counts: dict = {}
    for s in songs:
        seq = []
        for t in s["truth"]:
            if t is None or t[0] is None:
                continue
            c = pro.class_of(t[0], t[1], t[3])
            if not seq or seq[-1] != c:
                seq.append(c)
        for a, b in zip(seq[:-1], seq[1:]):
            counts.setdefault(a, {}).setdefault(b, 0)
            counts[a][b] += 1
    trans = {a: {b: v / sum(row.values()) for b, v in row.items()} for a, row in counts.items()}

    # 2. per-class bias: how often each class really occurs vs how often the untuned model calls it
    truth_c: dict = {}
    pred_c: dict = {}
    for s in songs:
        res = pro.decode(s["feats"], learned=None)
        pred, _ = beat_labels(_pred_chart(res), s["feats"]["beats"])
        for t, p in zip(s["truth"], pred):
            if t is None:
                continue
            if t[0] is not None:
                c = pro.class_of(t[0], t[1], t[3])
                truth_c[c] = truth_c.get(c, 0) + 1
            if p is not None and p[0] is not None:
                c = pro.class_of(p[0], p[1], res["key"]["tonic"])
                pred_c[c] = pred_c.get(c, 0) + 1
    bias = {c: float(np.clip((truth_c.get(c, 0) + 2) / (pred_c.get(c, 0) + 2), 0.25, 4.0))
            for c in set(truth_c) | set(pred_c)}

    learned = {"trans": trans, "bias": bias, "params": dict(pro.DEFAULT_PARAMS)}

    # 3. decoder settings by coordinate search
    best = objective(evaluate(songs, learned))
    for rnd in range(2):
        for name, values in SEARCH:
            for v in values:
                trial = {**learned, "params": {**learned["params"], name: v}}
                sc = objective(evaluate(songs, trial))
                if sc > best + 1e-6:
                    best, learned = sc, trial
            log(f"tuning… round {rnd + 1}, {name} = {learned['params'][name]}")
    return learned


def train(songs, log=print) -> dict:
    """Fit on everything; report honest held-out accuracy when there are enough songs."""
    t0 = time.time()
    baseline = evaluate(songs, None)
    report = {"songs": len(songs), "before_all": baseline}
    if len(songs) >= 5:
        k = min(5, len(songs))
        order = list(range(len(songs)))
        random.Random(0).shuffle(order)
        folds = [order[i::k] for i in range(k)]
        held = []
        for i, f in enumerate(folds):
            log(f"Cross-checking fold {i + 1} of {k}…")
            tr = [songs[j] for j in order if j not in f]
            te = [songs[j] for j in f]
            held.append((evaluate(te, None), evaluate(te, fit(tr, log=lambda m: None)), len(te)))

        def avg(idx):
            keys = held[0][idx].keys()
            tot = sum(h[2] for h in held)
            return {kk: round(sum(h[idx][kk] * h[2] for h in held) / tot, 4) for kk in keys if kk != "songs"}
        report["heldout_before"], report["heldout_after"] = avg(0), avg(1)
    log("Learning from all verified songs…")
    learned = fit(songs, log)
    report["after_all"] = evaluate(songs, learned)
    report["seconds"] = round(time.time() - t0, 1)
    learned["report"] = report
    learned["trained_on"] = len(songs)
    learned["created"] = time.strftime("%Y-%m-%d %H:%M")
    return learned


# ------------------------------------------------------------ library glue
def collect(lib: Path, log=print, extract_missing=True):
    """Verified charts that have audio-aligned bars, with model features (extracting if needed)."""
    from .engine import settings
    songs, skipped = [], []
    for d in sorted(p for p in lib.iterdir() if (p / "chart.json").exists()):
        chart = json.loads((d / "chart.json").read_text())
        if not chart.get("verified"):
            continue
        fpath = d / "features.npz"
        if not fpath.exists():
            audio = next((p for p in d.iterdir() if p.stem == "audio"), None)
            if not (audio and extract_missing):
                skipped.append((chart["title"], "no audio to learn from"))
                continue
            log(f"Listening to “{chart['title']}” with the AI models (first time only)…")
            try:
                pro.save_features(pro.extract(str(audio), stems=settings(lib)["stems"], log=lambda m: None), fpath)
            except Exception as e:  # noqa: BLE001
                skipped.append((chart["title"], f"models failed: {e}"))
                continue
        feats = pro.load_features(fpath)
        truth, tdown = beat_labels(chart, feats["beats"])
        if sum(t is not None for t in truth) < 16:
            skipped.append((chart["title"], "too few bars line up with the audio"))
            continue
        songs.append({"id": d.name, "title": chart["title"], "feats": feats, "truth": truth,
                      "tdown": tdown, "key": chart["key"]})
    return songs, skipped
