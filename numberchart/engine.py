"""Pick an engine, run it, cache what the models heard, and remember the original guess.

settings.json (in the library folder):  {"engine": "auto" | "pro" | "classic", "stems": true}
learned.json  (in the library folder):  what numberchart.learn fitted from verified charts
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from .analyze import analyze as classic_analyze
from .chart import make_chart

DEFAULT_SETTINGS = {"engine": "auto", "stems": True}


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:  # noqa: BLE001
        return copy.deepcopy(default)


def settings(lib: Path) -> dict:
    return {**DEFAULT_SETTINGS, **read_json(lib / "settings.json", {})}


def learned(lib: Path) -> dict | None:
    return read_json(lib / "learned.json", None)


def pro_ready() -> bool:
    from .models import status
    return status()["ready"]


def analyze_file(audio: str, chart_dir: Path, lib: Path, beats: int = 4, bpm: float | None = None,
                 log=print) -> dict:
    """Analysis dict for an audio file. Pro engine when available (and caches features.npz in
    chart_dir), classic otherwise."""
    s = settings(lib)
    want_pro = s["engine"] == "pro" or (s["engine"] == "auto" and pro_ready())
    if want_pro:
        try:
            from . import pro
            feats = pro.extract(audio, stems=s["stems"], log=log)
            pro.save_features(feats, chart_dir / "features.npz")
            return pro.decode(feats, learned=learned(lib), beats_per_bar_hint=beats)
        except Exception as e:  # noqa: BLE001
            log(f"Pro engine failed ({type(e).__name__}: {e}); using the classic engine")
            if s["engine"] == "pro":
                raise
    res = classic_analyze(audio, beats_per_bar=beats, bpm_hint=bpm, log=log)
    res["engine"] = "classic"
    return res


def build_chart(res: dict, title: str, source_file: str = "") -> dict:
    chart = make_chart(res, title, source_file)
    chart["engine"] = res.get("engine", "classic")
    chart["verified"] = False
    # the untouched first guess, so corrections can be measured and learned from later
    chart["auto"] = {"key": copy.deepcopy(chart["key"]), "lines": copy.deepcopy(chart["lines"]),
                     "sections": copy.deepcopy(chart["sections"])}
    return chart


def rechart(chart_dir: Path, lib: Path, old: dict) -> dict:
    """Re-decode a chart from its cached features with whatever has been learned. Fast (no models)."""
    from . import pro
    feats = pro.load_features(chart_dir / "features.npz")
    res = pro.decode(feats, learned=learned(lib), beats_per_bar_hint=old.get("beats_per_bar"))
    chart = build_chart(res, old["title"], old.get("source_file", ""))
    for k in ("artist", "notes", "source", "created"):
        if k in old:
            chart[k] = old[k]
    return chart
