"""Local web app: upload audio, get a number chart, fix it, print it.

Run:  python app.py      then open http://localhost:8765
Charts and audio live in ./library/<id>/ (chart.json + the audio file).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from numberchart import analyze, make_chart

ROOT = Path(__file__).parent
LIB = Path(os.environ.get("NUMBERCHART_LIBRARY", ROOT / "library"))
LIB.mkdir(parents=True, exist_ok=True)
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".aif", ".aiff", ".wma", ".opus"}

app = FastAPI(title="Number Chart")


def _dir(chart_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9\-]+", chart_id):
        raise HTTPException(400, "bad id")
    d = LIB / chart_id
    if not (d / "chart.json").exists():
        raise HTTPException(404, "chart not found")
    return d


def _audio(d: Path) -> Path | None:
    for p in d.iterdir():
        if p.stem == "audio":
            return p
    return None


@app.get("/api/charts")
def list_charts():
    out = []
    for d in sorted(LIB.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        f = d / "chart.json"
        if f.exists():
            c = json.loads(f.read_text())
            out.append({"id": d.name, "title": c["title"], "artist": c.get("artist", ""),
                        "key": c["key"], "created": c.get("created")})
    return out


@app.post("/api/charts")
def create_chart(file: UploadFile = File(...), title: str = Form(""),
                 beats: int = Form(4), bpm: float | None = Form(None)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in AUDIO_EXT:
        raise HTTPException(400, f"Unsupported file type {ext or '(none)'}")
    title = title.strip() or Path(file.filename).stem
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "song"
    chart_id = f"{slug}-{int(time.time())}"
    d = LIB / chart_id
    d.mkdir(parents=True)
    audio_path = d / f"audio{ext}"
    with audio_path.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    try:
        res = analyze(str(audio_path), beats_per_bar=beats, bpm_hint=bpm or None)
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(422, f"Analysis failed: {e}")
    chart = make_chart(res, title, file.filename or "")
    (d / "chart.json").write_text(json.dumps(chart, indent=2))
    return {"id": chart_id, **chart}


@app.post("/api/charts/{chart_id}/reanalyze")
def reanalyze(chart_id: str, beats: int = Form(4), bpm: float | None = Form(None)):
    d = _dir(chart_id)
    old = json.loads((d / "chart.json").read_text())
    audio = _audio(d)
    if not audio:
        raise HTTPException(404, "audio missing")
    res = analyze(str(audio), beats_per_bar=beats, bpm_hint=bpm or None)
    chart = make_chart(res, old["title"], old.get("source_file", ""))
    chart["artist"] = old.get("artist", "")
    chart["notes"] = old.get("notes", "")
    (d / "chart.json").write_text(json.dumps(chart, indent=2))
    return {"id": chart_id, **chart}


@app.get("/api/charts/{chart_id}")
def get_chart(chart_id: str):
    d = _dir(chart_id)
    return {"id": chart_id, **json.loads((d / "chart.json").read_text())}


@app.put("/api/charts/{chart_id}")
def save_chart(chart_id: str, chart: dict):
    d = _dir(chart_id)
    chart.pop("id", None)
    for k in ("title", "key", "lines", "sections"):
        if k not in chart:
            raise HTTPException(400, f"missing {k}")
    (d / "chart.json").write_text(json.dumps(chart, indent=2))
    return {"ok": True}


@app.delete("/api/charts/{chart_id}")
def delete_chart(chart_id: str):
    shutil.rmtree(_dir(chart_id))
    return {"ok": True}


@app.get("/api/charts/{chart_id}/audio")
def get_audio(chart_id: str):
    a = _audio(_dir(chart_id))
    if not a:
        raise HTTPException(404, "audio missing")
    return FileResponse(a)


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8765"))
    print(f"\n  Number Chart running at http://localhost:{port}\n")
    uvicorn.run(app, host=host, port=port)
