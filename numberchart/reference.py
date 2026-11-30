"""Reference songs: McGill Billboard charts, matched to a recording, as extra verified training data.

For each song: search YouTube, keep only a result whose length matches the annotated recording, download,
run the AI models (features.npz), then find the time offset and speed that line the expert chart up with
this recording. If the chords don't line up well enough, it's the wrong recording (a re-recording, a live
take, a different edit) and the song is skipped. The audio is deleted afterwards: only the chart and the
model features (~0.3 MB) are kept, in <library>/../reference/<id>/.

Your own imports always go first: this queue waits while one is running.
"""
from __future__ import annotations

import json
import random
import re
import shutil
import tempfile
import threading
import time
import traceback
from pathlib import Path

import numpy as np

from . import billboard, pro, sources

BAD_WORDS = re.compile(r"\b(live|cover|karaoke|remix|instrumental|reaction|lesson|tutorial|backing track|"
                       r"acoustic|piano version|guitar|bass cover|drum cover|slowed|sped up|8d|lyrics? video)\b", re.I)


# ------------------------------------------------------------------ alignment
def chord_segments(chart: dict):
    """(start, end, root, quality) in the chart's own time, from bar times and chord beats."""
    flat = [b for ln in chart["lines"] for b in ln["bars"]]
    spb = []
    for b1, b2 in zip(flat[:-1], flat[1:]):
        if b1.get("t") is not None and b2.get("t") is not None and b1.get("chords"):
            nb = sum(c["beats"] for c in b1["chords"])
            d = (b2["t"] - b1["t"]) / nb
            if 0.15 < d < 2.5:
                spb.append(d)
    spb = float(np.median(spb)) if spb else 0.5
    out = []
    for i, bar in enumerate(flat):
        t = bar.get("t")
        if t is None or not bar.get("chords"):
            continue
        nb = sum(c["beats"] for c in bar["chords"])
        nxt = flat[i + 1].get("t") if i + 1 < len(flat) else None
        end = nxt if (nxt is not None and 0 < nxt - t < 2 * nb * spb) else t + nb * spb
        pos = t
        for c in bar["chords"]:
            seg = (end - t) * c["beats"] / nb
            out.append((pos, pos + seg, c["root"], c["quality"]))
            pos += seg
    return out


def _group_probs(probs, segs):
    """Per beat, the model's probability for each distinct (root, family) chord in the chart."""
    groups, gid = {}, []
    for _, _, r, q in segs:
        g = ("N",) if r is None else (r, pro.FAM.get(q, "maj"))
        gid.append(groups.setdefault(g, len(groups)))
    G = np.zeros((len(probs), len(groups)), dtype=np.float32)
    fams = [pro.FAM.get(q, "maj") for _, q in pro.STATES]
    roots = np.array([r for r, _ in pro.STATES])
    for g, j in groups.items():
        if g == ("N",):
            G[:, j] = probs[:, pro.N_STATE]
            continue
        r, f = g
        if f == "pow":
            mask = roots == r
        else:
            mask = (roots == r) & np.array([x == f or (f == "dom" and x == "maj") for x in fams])
        G[:, j] = probs[:, :pro.N_STATE][:, mask].sum(axis=1)
    return G, np.array(gid)


def align(chart: dict, feats: dict, max_shift: float = 30.0, step: float = 0.05,
          scales=tuple(np.round(np.arange(0.95, 1.0501, 0.005), 3))) -> dict:
    """Best (offset, scale) so that recording_time = scale * chart_time + offset, and how sure we are."""
    segs = chord_segments(chart)
    if len(segs) < 8:
        return {"ok": False, "why": "chart too short"}
    beats, probs = feats["beats"].astype(np.float64), feats["probs"]
    # each beat's chord probabilities cover beat -> next beat, so judge it at the middle of that span
    mids = beats + 0.5 * np.diff(np.append(beats, beats[-1] + np.median(np.diff(beats))))
    G, gid = _group_probs(probs, segs)
    starts = np.array([s[0] for s in segs])
    ends = np.array([s[1] for s in segs])
    rows = np.arange(len(beats))[None, :]
    offsets = np.arange(-max_shift, max_shift + 1e-9, step)
    best = (-1.0, 0.0, 1.0)
    curve_best = None
    span = ends[-1] - starts[0]
    for s in scales:
        A = (mids[None, :] - offsets[:, None]) / s            # chart time of every beat, per offset
        idx = np.searchsorted(starts, A, side="right") - 1
        valid = (idx >= 0) & (A < ends[np.clip(idx, 0, len(ends) - 1)])
        val = G[rows.repeat(len(offsets), 0), gid[np.clip(idx, 0, len(gid) - 1)]] * valid
        cover = valid.sum(axis=1)
        need = 0.85 * span * s / max(1e-6, np.median(np.diff(beats)))
        score = np.where(cover >= min(need, cover.max()), val.sum(axis=1) / np.maximum(1, cover), 0)
        k = int(score.argmax())
        if score[k] > best[0]:
            # every offset inside one beat scores about the same: take the middle of that plateau
            lo = k
            while lo > 0 and score[lo - 1] >= score[k] - 0.01:
                lo -= 1
            hi = k
            while hi < len(score) - 1 and score[hi + 1] >= score[k] - 0.01:
                hi += 1
            best = (float(score[k]), float(offsets[(lo + hi) // 2]), float(s))
            curve_best = score
    sc, off, s = best
    # how much better the best spot is than a typical wrong one
    others = curve_best[np.abs(np.arange(-max_shift, max_shift + 1e-9, step) - off) > 2.0]
    others = others[others > 0]
    margin = sc - (float(np.median(others)) if len(others) else 0.0)
    # plain-language check: how often is the model's top chord root the chart's root, at this alignment
    A = (mids - off) / s
    idx = np.searchsorted(starts, A, side="right") - 1
    ok_beats = hits = 0
    top = probs[:, :pro.N_STATE].argmax(axis=1)
    for b, i in enumerate(idx):
        if i < 0 or A[b] >= ends[i] or segs[i][2] is None:
            continue
        ok_beats += 1
        hits += pro.STATES[top[b]][0] == segs[i][2]
    root_acc = hits / max(1, ok_beats)
    ok = root_acc >= 0.5 and margin >= 0.12
    return {"ok": bool(ok), "offset": round(off, 3), "scale": s, "score": round(sc, 3),
            "margin": round(margin, 3), "root_acc": round(root_acc, 3),
            "why": None if ok else "the recording found doesn't match the chart (different version?)"}


def apply_alignment(chart: dict, offset: float, scale: float) -> dict:
    c = json.loads(json.dumps(chart))
    for ln in c["lines"]:
        for b in ln["bars"]:
            if b.get("t") is not None:
                b["t"] = round(scale * b["t"] + offset, 3)
    c["tempo"] = round(c["tempo"] / scale, 1)
    c["duration"] = round(scale * c["duration"] + offset, 2)
    return c


# ------------------------------------------------------------------ finding the recording
def find_recording(entry: dict, expected: float) -> list[dict]:
    """YouTube results whose length matches the annotated recording, best first."""
    import yt_dlp
    q = f"ytsearch8:{entry['artist']} {entry['title']}"
    with yt_dlp.YoutubeDL(sources._ydl_opts(extract_flat="in_playlist", skip_download=True)) as ydl:
        info = ydl.extract_info(q, download=False)
    tol = max(4.0, 0.03 * expected)
    out = []
    for e in info.get("entries") or []:
        dur, title = e.get("duration"), e.get("title") or ""
        if not dur or BAD_WORDS.search(title) and not BAD_WORDS.search(entry["title"]):
            continue
        diff = abs(dur - expected)
        if diff <= tol:
            url = e.get("url") or f"https://www.youtube.com/watch?v={e.get('id')}"
            topic = 1 if (e.get("channel") or e.get("uploader") or "").endswith("- Topic") else 0
            out.append({"url": url, "title": title, "duration": dur, "rank": (diff - 2 * topic, len(out))})
    return sorted(out, key=lambda x: x["rank"])


# ------------------------------------------------------------------ queue
def _order() -> list[dict]:
    """Most useful first: songs with key changes or not in 4/4, then the rest in a fixed shuffle."""
    special, rest = [], []
    for e in billboard.songs():
        t = e["text"]
        body = t[t.find("\n0"):] if "\n0" in t else t
        if "# tonic" in body or re.search(r"# metre: (?!4/4)", t):
            special.append(e)
        else:
            rest.append(e)
    random.Random(42).shuffle(rest)
    return special + rest


class ReferenceManager:
    def __init__(self, lib: Path, stems_setting, busy=lambda: False):
        self.dir = lib.parent / "reference"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.file = self.dir / "reference.json"
        self.stems_setting, self.busy = stems_setting, busy
        self.lock = threading.RLock()
        self.wake = threading.Event()
        st = {"wanted": 0, "running": False, "items": {}}
        try:
            st.update(json.loads(self.file.read_text()))
        except Exception:  # noqa: BLE001
            pass
        self.state = st
        self.current = None
        threading.Thread(target=self._worker, daemon=True).start()

    # ---------- public ----------
    def status(self) -> dict:
        with self.lock:
            items = self.state["items"]
            done = sum(1 for v in items.values() if v["status"] == "done")
            failed = sum(1 for v in items.values() if v["status"] == "failed")
            recent = sorted(items.values(), key=lambda v: -v.get("at", 0))[:8]
            return {"running": self.state["running"], "wanted": self.state["wanted"], "done": done,
                    "failed": failed, "available": len(billboard.songs()), "current": self.current,
                    "recent": recent, "waiting_for_imports": bool(self.state["running"] and self.busy())}

    def start(self, more: int):
        with self.lock:
            done = sum(1 for v in self.state["items"].values() if v["status"] == "done")
            self.state["wanted"] = done + max(1, int(more))
            self.state["running"] = True
            self._save()
        self.wake.set()

    def stop(self):
        with self.lock:
            self.state["running"] = False
            self._save()

    def remove_all(self):
        with self.lock:
            self.state = {"wanted": 0, "running": False, "items": {}}
            for d in self.dir.iterdir():
                if d.is_dir():
                    shutil.rmtree(d, ignore_errors=True)
            self._save()

    # ---------- internals ----------
    def _save(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.file)

    def _next(self):
        with self.lock:
            st = self.state
            done = sum(1 for v in st["items"].values() if v["status"] == "done")
            if not st["running"] or done >= st["wanted"]:
                if st["running"]:
                    st["running"] = False
                    self._save()
                return None
            for e in _order():
                if e["id"] not in st["items"]:
                    return e
            st["running"] = False
            self._save()
            return None

    def _worker(self):
        while True:
            e = self._next()
            if e is None:
                self.wake.wait(30)
                self.wake.clear()
                continue
            if self.busy():
                time.sleep(15)
                continue
            rec = {"id": e["id"], "title": e["title"], "artist": e["artist"], "status": "working", "at": time.time()}
            self.current = {"title": e["title"], "artist": e["artist"], "step": "Finding the recording…"}
            try:
                rec.update(self.process(e))
            except Exception as ex:  # noqa: BLE001
                rec.update(status="failed", error=sources._short(ex) if isinstance(ex, Exception) else str(ex))
                traceback.print_exc()
            rec["at"] = time.time()
            self.current = None
            with self.lock:
                self.state["items"][e["id"]] = rec
                self._save()
            sources.polite_pause()

    def _step(self, text):
        if self.current:
            self.current["step"] = text

    def process(self, e: dict) -> dict:
        try:
            chart = billboard.parse(e)
        except billboard.ParseError as ex:
            return {"status": "failed", "error": f"couldn't read the chart ({ex})"}
        expected = chart["duration"]
        cands = find_recording(e, expected)
        if not cands:
            return {"status": "failed", "error": "no recording found with the right length"}
        last = "the recording found doesn't match the chart"
        for c in cands[:2]:
            tmp = Path(tempfile.mkdtemp(prefix="nc-ref-"))
            try:
                self._step("Downloading…")
                meta = sources.download(c["url"], str(tmp))
                self._step("Listening with the AI models…")
                feats = pro.extract(meta["path"], stems=self.stems_setting(), log=lambda m: None)
                self._step("Lining the chart up with the recording…")
                al = align(chart, feats)
                if not al["ok"]:
                    last = f"{al['why']} (match {al.get('root_acc', 0):.0%})"
                    continue
                final = apply_alignment(chart, al["offset"], al["scale"])
                final["reference"].update(url=meta["url"], align=al)
                final["source_file"] = meta["url"]
                d = self.dir / f"bb{e['id']}"
                stage = self.dir / f".bb{e['id']}.tmp"
                shutil.rmtree(stage, ignore_errors=True)
                stage.mkdir()
                pro.save_features(feats, stage / "features.npz")
                (stage / "chart.json").write_text(json.dumps(final))
                shutil.rmtree(d, ignore_errors=True)
                stage.rename(d)
                return {"status": "done", "match": al["root_acc"], "url": meta["url"]}
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return {"status": "failed", "error": last}
