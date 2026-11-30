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
          ("slash_other", [2.0, 2.5, 3.5, 99.0]),
          ("key_switch", [1.5, 3.0, 5.0, 8.0, 99.0]), ("key_min_bars", [4, 6, 8, 12]), ("key_prior", [0.0, 0.5, 1.0, 2.0, 3.0]),
          ("triplet_ratio", [0.65, 0.8, 0.95, 1.1, 99.0]), ("eighth_tempo", [120.0, 140.0, 160.0]),
          ("twelve_below", [60.0, 75.0, 90.0])]


# ------------------------------------------------------------ data
def _key_at(chart, li):
    for i in range(li, -1, -1):
        if chart["lines"][i].get("key"):
            return chart["lines"][i]["key"]
    return chart["key"]


def _sig(k) -> int:
    """Key signature as its major tonic (C major and A minor are both 0)."""
    return k["tonic"] if k.get("mode", "major") == "major" else (k["tonic"] + 3) % 12


def beat_labels(chart: dict, beats: np.ndarray):
    """Per tracker beat: (root, quality, bass, tonic) or None; downbeat beat indexes; key signature per beat.

    Works by time, not by counting beats: each bar spans from its time to the next bar's, and its chords
    split that span by their beat counts. So a 12/8 chart lines up whether the beat tracker counted
    dotted quarters or eighth notes."""
    n = len(beats)
    out, keys = [None] * n, [None] * n
    downs: set = set()
    if n == 0:
        return out, downs, keys
    flat = []
    for li, line in enumerate(chart["lines"]):
        k = _key_at(chart, li)
        for bar in line["bars"]:
            flat.append((bar, k))
    spb = []  # seconds per chart beat, from consecutive timed bars
    for (b1, _), (b2, _) in zip(flat[:-1], flat[1:]):
        if b1.get("t") is not None and b2.get("t") is not None and b1.get("chords"):
            nb = sum(max(1, int(c.get("beats", 1))) for c in b1["chords"])
            d = (b2["t"] - b1["t"]) / nb
            if 0.15 < d < 2.5:
                spb.append(d)
    spb = float(np.median(spb)) if spb else (float(np.median(np.diff(beats))) if n > 1 else 0.5)
    ibi = float(np.median(np.diff(beats))) if n > 1 else 0.5
    look = beats + 0.25 * ibi  # judge each beat a little after it lands
    for i, (bar, k) in enumerate(flat):
        t = bar.get("t")
        if t is None or not bar.get("chords"):
            continue
        nb = sum(max(1, int(c.get("beats", 1))) for c in bar["chords"])
        nxt = flat[i + 1][0].get("t") if i + 1 < len(flat) else None
        end = nxt if (nxt is not None and 0 < nxt - t < 2.0 * nb * spb) else t + nb * spb
        b0 = int(np.argmin(np.abs(beats - t)))
        if abs(beats[b0] - t) <= 0.35 * ibi:
            downs.add(b0)
        pos = t
        for c in bar["chords"]:
            seg = (end - t) * max(1, int(c.get("beats", 1))) / nb
            lo, hi = np.searchsorted(look, [pos, pos + seg])
            for j in range(lo, hi):
                out[j] = (c["root"], c["quality"], c.get("bass"), k["tonic"])
                keys[j] = _sig(k)
            pos += seg
    return out, downs, keys


def meter_family(m: str | None) -> str:
    if m in ("12/8", "6/8", "9/8"):
        return "compound"
    if m in ("3/4", "3/8"):
        return "triple"
    return "duple"


def _pred_chart(res):
    from .chart import _split_key_changes
    bars = json.loads(json.dumps(res["bars"]))
    return {"key": res["key"], "lines": _split_key_changes([{"label": "A", "bars": bars}])}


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
            if FAMILY.get(t[1]) == FAMILY.get(p[1]) or (t[1] == "5" and FAMILY.get(p[1]) in ("maj", "min")):
                fam += 1
            if t[1] == p[1] or t[1] == "5":
                exact += 1
        tb = t[2] if t[2] is not None else t[0]
        pb = p[2] if p[2] is not None else p[0]
        bass += tb == pb
    d = len(tdown & pdown) / max(1, len(tdown))
    n = max(1, n)
    return {"beats": n, "root": root / n, "chord": fam / n, "exact": exact / n, "bass": bass / n, "downbeat": d}


def objective(s: dict) -> float:
    return s["chord"] + 0.3 * s["bass"] + 0.2 * s["root"] + 0.5 * s.get("key", 0) + 0.3 * s.get("meter", 0)


METRICS = ("root", "chord", "exact", "bass", "downbeat", "key")


def evaluate(songs, learned=None) -> dict:
    """Beat-weighted accuracy (times each song's weight). key = share of beats in the right key,
    so a missed or invented key change costs what it covers; meter = songs whose feel family is right."""
    tot = {k: 0.0 for k in METRICS}
    tot["beats"] = 0.0
    meter_ok = meter_n = 0.0
    for s in songs:
        res = pro.decode(s["feats"], learned=learned)
        pred, pdown, pkeys = beat_labels(_pred_chart(res), s["feats"]["beats"])
        sc = score(s["truth"], s["tdown"], pred, pdown)
        tk = [(a, b) for a, b in zip(s["keys"], pkeys) if a is not None]
        sc["key"] = sum(a == b for a, b in tk) / max(1, len(tk))
        w = sc["beats"] * s.get("weight", 1.0)
        for k in METRICS:
            tot[k] += sc[k] * w
        tot["beats"] += w
        meter_ok += s.get("weight", 1.0) * (meter_family(s.get("meter")) == meter_family(res.get("meter")))
        meter_n += s.get("weight", 1.0)
    b = max(1e-9, tot["beats"])
    out = {k: round(tot[k] / b, 4) for k in METRICS}
    out["meter"] = round(meter_ok / max(1e-9, meter_n), 4)
    out["songs"] = len(songs)
    return out


# ------------------------------------------------------------ fitting
SEARCH_SAMPLE = 160  # reference songs used while tuning decoder settings (all of yours are always used)


def _search_set(songs):
    own = [s for s in songs if not s.get("reference")]
    ref = [s for s in songs if s.get("reference")]
    if len(ref) > SEARCH_SAMPLE:
        ref = random.Random(1).sample(ref, SEARCH_SAMPLE)
    return own + ref


def fit_counts(songs, params) -> dict:
    """Progressions and chord-type corrections (fast; no settings search)."""
    counts: dict = {}
    for s in songs:
        w = s.get("weight", 1.0)
        seq = []
        for t in s["truth"]:
            if t is None or t[0] is None or t[1] == "5":
                continue
            c = pro.class_of(t[0], t[1], t[3])
            if not seq or seq[-1] != c:
                seq.append(c)
        for a, b in zip(seq[:-1], seq[1:]):
            counts.setdefault(a, {}).setdefault(b, 0.0)
            counts[a][b] += w
    trans = {a: {b: v / sum(row.values()) for b, v in row.items()} for a, row in counts.items()}

    truth_c: dict = {}
    pred_c: dict = {}
    base = {"params": params}
    for s in songs:
        w = s.get("weight", 1.0)
        res = pro.decode(s["feats"], learned=base)
        pred, _, _ = beat_labels(_pred_chart(res), s["feats"]["beats"])
        for t, p in zip(s["truth"], pred):
            if t is None:
                continue
            if t[0] is not None and t[1] != "5":
                c = pro.class_of(t[0], t[1], t[3])
                truth_c[c] = truth_c.get(c, 0) + w
            if p is not None and p[0] is not None:
                c = pro.class_of(p[0], p[1], p[3])
                pred_c[c] = pred_c.get(c, 0) + w
    bias = {c: float(np.clip((truth_c.get(c, 0) + 2) / (pred_c.get(c, 0) + 2), 0.25, 4.0))
            for c in set(truth_c) | set(pred_c)}
    return {"trans": trans, "bias": bias, "params": dict(params)}


def fit(songs, log=print, params=None) -> dict:
    """learned dict from a list of songs (each: feats, truth, tdown, keys, key, meter[, weight, reference])."""
    if params is not None:
        return fit_counts(songs, params)
    params = dict(pro.DEFAULT_PARAMS)
    learned = fit_counts(songs, params)
    tune = _search_set(songs)
    best = objective(evaluate(tune, learned))
    for rnd in range(2):
        for name, values in SEARCH:
            for v in values:
                trial = {**learned, "params": {**learned["params"], name: v}}
                sc = objective(evaluate(tune, trial))
                if sc > best + 1e-6:
                    best, learned = sc, trial
            log(f"tuning… round {rnd + 1}, {name} = {learned['params'][name]}")
        if rnd == 0:  # re-learn the corrections against the tuned decoder
            learned = {**fit_counts(songs, learned["params"])}
            best = objective(evaluate(tune, learned))
    return learned


def train(songs, log=print) -> dict:
    """Fit on everything; report honest held-out accuracy.

    Held-out = each of YOUR songs is scored by a model fitted without it (reference songs always train).
    Decoder settings are tuned once on everything; the folds re-learn progressions and chord corrections."""
    t0 = time.time()
    own = [s for s in songs if not s.get("reference")]
    ref = [s for s in songs if s.get("reference")]
    test_pool = own if len(own) >= 5 else songs
    log("Scoring the stock models…")
    report = {"songs": len(songs), "own": len(own), "reference": len(ref),
              "before_all": evaluate(test_pool, None)}
    log("Learning from all verified songs…")
    learned = fit(songs, log)
    if len(test_pool) >= 5:
        k = 5
        order = list(range(len(test_pool)))
        random.Random(0).shuffle(order)
        folds = [order[i::k] for i in range(k)]
        held = []
        ids = {id(s) for s in test_pool}
        for i, f in enumerate(folds):
            log(f"Cross-checking fold {i + 1} of {k}…")
            te = [test_pool[j] for j in f]
            te_ids = {id(s) for s in te}
            tr = [s for s in songs if id(s) not in te_ids]
            fl = fit(tr, params=learned["params"])
            held.append((evaluate(te, None), evaluate(te, fl), len(te)))
        _ = ids

        def avg(idx):
            keys = [kk for kk in held[0][idx] if kk != "songs"]
            tot = sum(h[2] for h in held)
            return {kk: round(sum(h[idx][kk] * h[2] for h in held) / tot, 4) for kk in keys}
        report["heldout_before"], report["heldout_after"] = avg(0), avg(1)
    report["after_all"] = evaluate(test_pool, learned)
    report["seconds"] = round(time.time() - t0, 1)
    learned["report"] = report
    learned["trained_on"] = len(songs)
    learned["created"] = time.strftime("%Y-%m-%d %H:%M")
    return learned


# ------------------------------------------------------------ library glue
def _song(d: Path, chart: dict, feats: dict, weight=1.0, reference=False):
    truth, tdown, keys = beat_labels(chart, feats["beats"])
    if sum(t is not None for t in truth) < 16:
        return None
    return {"id": d.name, "title": chart["title"], "feats": feats, "truth": truth, "tdown": tdown,
            "keys": keys, "key": chart["key"], "meter": chart.get("meter") or f"{chart.get('beats_per_bar', 4)}/4",
            "weight": weight, "reference": reference}


def reference_dir(lib: Path) -> Path:
    return lib.parent / "reference"


def collect(lib: Path, log=print, extract_missing=True, use_reference=True):
    """Verified charts that have audio-aligned bars, with model features (extracting if needed),
    plus downloaded reference songs (McGill Billboard), weighted so yours count at least half."""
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
        s = _song(d, chart, pro.load_features(fpath))
        if s is None:
            skipped.append((chart["title"], "too few bars line up with the audio"))
            continue
        songs.append(s)
    refs = []
    rdir = reference_dir(lib)
    if use_reference and rdir.exists():
        for d in sorted(p for p in rdir.iterdir() if (p / "chart.json").exists() and (p / "features.npz").exists()):
            try:
                s = _song(d, json.loads((d / "chart.json").read_text()), pro.load_features(d / "features.npz"),
                          reference=True)
            except Exception:  # noqa: BLE001
                s = None
            if s:
                refs.append(s)
    if songs and refs:
        own_beats = sum(sum(t is not None for t in s["truth"]) for s in songs)
        ref_beats = sum(sum(t is not None for t in s["truth"]) for s in refs)
        w = float(np.clip(own_beats / max(1, ref_beats), 0.02, 1.0))
        for s in refs:
            s["weight"] = w
    return songs + refs, skipped
