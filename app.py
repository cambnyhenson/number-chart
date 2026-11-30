"""Local web app: Auto Chart an audio file, edit it, play it from a set list.

Run:  python app.py      then open http://localhost:8765
Charts live in ./library/<id>/ (chart.json + optional audio); set lists in ./library/sets.json.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from numberchart import engine
from numberchart.chart import blank_chart
from numberchart.imports import ImportManager
from numberchart.reference import ReferenceManager
from numberchart.sources import SourceError

ROOT = Path(__file__).parent
LIB = Path(os.environ.get("NUMBERCHART_LIBRARY", ROOT / "library"))
LIB.mkdir(parents=True, exist_ok=True)
SETS = LIB / "sets.json"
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


def _new_dir(title: str) -> tuple[str, Path]:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "song"
    chart_id = f"{slug}-{int(time.time() * 1000) % 10**10}"
    d = LIB / chart_id
    d.mkdir(parents=True)
    return chart_id, d


def _write(d: Path, chart: dict):
    tmp = d / "chart.json.tmp"
    tmp.write_text(json.dumps(chart, indent=2))
    tmp.replace(d / "chart.json")


def _out(chart_id: str, d: Path, chart: dict) -> dict:
    return {"id": chart_id, "has_audio": _audio(d) is not None,
            "has_features": (d / "features.npz").exists(), **chart}


# ---------- charts ----------
@app.get("/api/charts")
def list_charts():
    out = []
    dirs = [d for d in LIB.iterdir() if d.is_dir() and (d / "chart.json").exists()]
    for d in sorted(dirs, key=lambda p: (p / "chart.json").stat().st_mtime, reverse=True):
        c = json.loads((d / "chart.json").read_text())
        out.append({"id": d.name, "title": c["title"], "artist": c.get("artist", ""),
                    "key": c["key"], "created": c.get("created"), "verified": bool(c.get("verified")),
                    "engine": c.get("engine", "classic")})
    return out


@app.post("/api/charts")
def auto_chart(file: UploadFile = File(...), title: str = Form(""),
               beats: int = Form(4), bpm: float | None = Form(None)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in AUDIO_EXT:
        raise HTTPException(400, f"Unsupported file type {ext or '(none)'}")
    title = title.strip() or Path(file.filename).stem
    chart_id, d = _new_dir(title)
    audio_path = d / f"audio{ext}"
    with audio_path.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    try:
        res = engine.analyze_file(str(audio_path), d, LIB, beats=beats, bpm=bpm or None)
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(422, f"Analysis failed: {e}")
    chart = engine.build_chart(res, title, file.filename or "")
    _write(d, chart)
    return _out(chart_id, d, chart)


@app.post("/api/charts/blank")
def new_blank(payload: dict = Body(...)):
    title = (payload.get("title") or "Untitled").strip()
    key = payload.get("key") or {"tonic": 0, "mode": "major"}
    chart = blank_chart(title, key, int(payload.get("beats", 4)), float(payload.get("tempo") or 0))
    chart_id, d = _new_dir(title)
    _write(d, chart)
    return _out(chart_id, d, chart)


@app.post("/api/charts/import")
def import_chart(chart: dict = Body(...)):
    chart.pop("id", None)
    chart.pop("has_audio", None)
    for k in ("title", "key", "lines", "sections"):
        if k not in chart:
            raise HTTPException(400, f"Not a Number Chart file (missing {k})")
    chart_id, d = _new_dir(chart["title"])
    _write(d, chart)
    return _out(chart_id, d, chart)


@app.post("/api/charts/{chart_id}/reanalyze")
def reanalyze(chart_id: str, beats: int = Form(4), bpm: float | None = Form(None)):
    d = _dir(chart_id)
    old = json.loads((d / "chart.json").read_text())
    audio = _audio(d)
    if not audio:
        raise HTTPException(404, "This chart has no audio to analyze")
    res = engine.analyze_file(str(audio), d, LIB, beats=beats, bpm=bpm or None)
    chart = engine.build_chart(res, old["title"], old.get("source_file", ""))
    for k in ("artist", "notes", "source", "created"):
        if k in old:
            chart[k] = old[k]
    _write(d, chart)
    return _out(chart_id, d, chart)


@app.get("/api/charts/{chart_id}")
def get_chart(chart_id: str):
    d = _dir(chart_id)
    return _out(chart_id, d, json.loads((d / "chart.json").read_text()))


@app.put("/api/charts/{chart_id}")
def save_chart(chart_id: str, chart: dict = Body(...)):
    d = _dir(chart_id)
    for k in ("id", "has_audio", "has_features"):
        chart.pop(k, None)
    for k in ("title", "key", "lines", "sections"):
        if k not in chart:
            raise HTTPException(400, f"missing {k}")
    _write(d, chart)
    return {"ok": True}


@app.delete("/api/charts/{chart_id}")
def delete_chart(chart_id: str):
    shutil.rmtree(_dir(chart_id))
    with SETS_LOCK:
        sets = _read_sets()
        for s in sets:
            s["charts"] = [c for c in s["charts"] if c != chart_id]
        _write_sets(sets)
    return {"ok": True}


@app.get("/api/charts/{chart_id}/audio")
def get_audio(chart_id: str):
    a = _audio(_dir(chart_id))
    if not a:
        raise HTTPException(404, "audio missing")
    return FileResponse(a)


# ---------- set lists ----------
SETS_LOCK = threading.Lock()


def _read_sets() -> list:
    return json.loads(SETS.read_text()) if SETS.exists() else []


def _write_sets(sets: list):
    tmp = SETS.with_suffix(".tmp")
    tmp.write_text(json.dumps(sets, indent=2))
    tmp.replace(SETS)


@app.get("/api/sets")
def get_sets():
    return _read_sets()


@app.put("/api/sets")
def save_sets(sets: list = Body(...)):
    for s in sets:
        if not isinstance(s, dict) or "id" not in s or "name" not in s or "charts" not in s:
            raise HTTPException(400, "bad set")
    with SETS_LOCK:
        _write_sets(sets)
    return {"ok": True}


@app.post("/api/sets/import")
def import_set(payload: dict = Body(...)):
    if payload.get("type") != "nchart-set" or not isinstance(payload.get("charts"), list):
        raise HTTPException(400, "Not a Number Chart set file")
    ids = []
    for chart in payload["charts"]:
        ids.append(import_chart(dict(chart))["id"])
    s = {"id": f"set{int(time.time() * 1000) % 10**10}", "name": payload.get("name") or "Imported set",
         "charts": ids}
    with SETS_LOCK:
        sets = _read_sets()
        sets.append(s)
        _write_sets(sets)
    return s


# ---------- link / playlist / song-list imports ----------
IMPORTS = ImportManager(LIB, _new_dir, SETS_LOCK, _read_sets, _write_sets)


def _imports_busy() -> bool:
    from numberchart.imports import ACTIVE
    return any(it["status"] in ACTIVE for job in IMPORTS.list() for it in job["items"])


REFS = ReferenceManager(LIB, lambda: engine.settings(LIB)["stems"], busy=_imports_busy)


@app.post("/api/imports")
def create_import(payload: dict = Body(...)):
    try:
        return IMPORTS.create(payload.get("text", ""), int(payload.get("beats") or 4),
                              float(payload["bpm"]) if payload.get("bpm") else None,
                              confirm=bool(payload.get("confirm")))
    except SourceError as e:
        raise HTTPException(400, str(e))


@app.get("/api/imports")
def list_imports():
    return IMPORTS.list()


@app.post("/api/imports/{job_id}/retry")
def retry_import(job_id: str):
    IMPORTS.retry(job_id)
    return {"ok": True}


@app.post("/api/imports/{job_id}/cancel")
def cancel_import(job_id: str):
    IMPORTS.cancel(job_id)
    return {"ok": True}


@app.delete("/api/imports/{job_id}")
def remove_import(job_id: str):
    IMPORTS.remove(job_id)
    return {"ok": True}


# ---------- engine settings & training ----------
TRAIN = {"running": False, "log": [], "error": None, "started": None}


@app.post("/api/charts/{chart_id}/rechart")
def rechart(chart_id: str):
    """Re-decode from cached model output with what's been learned (seconds, no audio processing)."""
    d = _dir(chart_id)
    if not (d / "features.npz").exists():
        raise HTTPException(409, "This chart wasn't made with the AI models; use Re-run Auto Chart instead.")
    old = json.loads((d / "chart.json").read_text())
    chart = engine.rechart(d, LIB, old)
    _write(d, chart)
    return _out(chart_id, d, chart)


@app.get("/api/settings")
def get_settings():
    from numberchart.models import status
    return {**engine.settings(LIB), "models": status()}


@app.put("/api/settings")
def put_settings(payload: dict = Body(...)):
    s = engine.settings(LIB)
    if payload.get("engine") in ("auto", "pro", "classic"):
        s["engine"] = payload["engine"]
    if "stems" in payload:
        s["stems"] = bool(payload["stems"])
    (LIB / "settings.json").write_text(json.dumps(s, indent=2))
    return s


@app.get("/api/training")
def training_status():
    charts = []
    for d in LIB.iterdir():
        f = d / "chart.json"
        if d.is_dir() and f.exists():
            c = json.loads(f.read_text())
            if c.get("verified"):
                charts.append({"id": d.name, "title": c["title"], "has_audio": _audio(d) is not None,
                               "has_features": (d / "features.npz").exists()})
    learned = engine.learned(LIB)
    return {"verified": sorted(charts, key=lambda c: c["title"].lower()), "reference": REFS.status(),
            "learned": {k: learned.get(k) for k in ("report", "trained_on", "created", "params")} if learned else None,
            "job": {**TRAIN, "log": TRAIN["log"][-12:]}}


@app.post("/api/training/learn")
def training_learn():
    if TRAIN["running"]:
        raise HTTPException(409, "Already learning")

    def run():
        from numberchart import learn
        log = lambda m: TRAIN["log"].append(f"{time.strftime('%H:%M:%S')}  {m}")  # noqa: E731
        try:
            songs, skipped = learn.collect(LIB, log=log)
            for title, why in skipped:
                log(f"Skipped “{title}”: {why}")
            if len(songs) < 3:
                raise RuntimeError(f"Need at least 3 verified songs with audio (have {len(songs)}).")
            nref = sum(1 for s in songs if s.get("reference"))
            log(f"Learning from {len(songs) - nref} of your charts" + (f" + {nref} reference songs…" if nref else "…"))
            learned = learn.train(songs, log=log)
            (LIB / "learned.json").write_text(json.dumps(learned))
            log("Done.")
        except Exception as e:  # noqa: BLE001
            TRAIN["error"] = str(e)
            log(f"Stopped: {e}")
        finally:
            TRAIN["running"] = False

    TRAIN.update(running=True, log=[], error=None, started=time.time())
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True}


@app.get("/api/reference")
def reference_status():
    return REFS.status()


@app.post("/api/reference/start")
def reference_start(payload: dict = Body(default={})):
    if not engine.pro_ready():
        raise HTTPException(409, "Reference songs need the AI models (the Mac app has them).")
    REFS.start(int(payload.get("count") or 25))
    return REFS.status()


@app.post("/api/reference/stop")
def reference_stop():
    REFS.stop()
    return REFS.status()


@app.delete("/api/reference")
def reference_delete():
    REFS.remove_all()
    return REFS.status()


@app.post("/api/training/reset")
def training_reset():
    f = LIB / "learned.json"
    if f.exists():
        f.unlink()
    return {"ok": True}


# ---------- connecting other devices (iPad / phone) ----------
def _lan_ip() -> str | None:
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no packet is sent; just picks the Wi-Fi/Ethernet interface
        ip = s.getsockname()[0]
        s.close()
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


@app.get("/api/info")
def info(request: Request):
    ip = _lan_ip()
    port = request.url.port or 80
    lan_open = os.environ.get("HOST", "127.0.0.1") not in ("127.0.0.1", "localhost") or os.environ.get("NUMBERCHART_LAN") == "1"
    return {"lan_url": f"http://{ip}:{port}" if ip else None, "lan_open": lan_open,
            "library": str(LIB), "app_dir": str(ROOT),
            # False when this copy's files were deleted or moved out from under it while running
            "files_ok": (ROOT / "static" / "index.html").exists()}


def _from_this_mac(request: Request) -> bool:
    """True only for requests made on this Mac. Tailscale Serve forwards remote devices through
    localhost, but it labels them with Tailscale-User-* / X-Forwarded-For headers."""
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        return False
    h = request.headers
    return not (h.get("tailscale-user-login") or h.get("x-forwarded-for") or h.get("tailscale-headers-info"))


@app.post("/api/shutdown")
def shutdown(request: Request):
    """Lets a freshly opened copy of the Mac app replace an old or broken one. Only from this Mac."""
    if not _from_this_mac(request):
        raise HTTPException(403, "only from this computer")
    threading.Timer(0.3, lambda: os._exit(0)).start()
    return {"ok": True}


@app.get("/api/version")
def version():
    from numberchart import updater
    sha, date = updater.read_version(ROOT)
    st = updater.STATE
    return {"version": sha, "date": date, "status": st["status"], "pending": st.get("pending"),
            "latest": st.get("latest"), "error": st.get("error"), "checked": st.get("checked")}


@app.get("/api/remote")
def remote_status(request: Request):
    from numberchart import remote
    return remote.status(request.url.port or 8765)


@app.post("/api/remote/on")
def remote_on(request: Request):
    """Turn on Tailscale Serve for this app. Only from this Mac itself."""
    if not _from_this_mac(request):
        raise HTTPException(403, "Turn this on from the Mac itself.")
    from numberchart import remote
    return remote.turn_on(request.url.port or 8765)


@app.get("/api/qr.svg")
def qr(text: str):
    import io
    import segno
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=10, border=2, dark="#16130f", light="#ffffff")
    return Response(buf.getvalue(), media_type="image/svg+xml")


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8765"))
    print(f"\n  Number Chart running at http://localhost:{port}\n")
    uvicorn.run(app, host=host, port=port)
