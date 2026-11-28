"""Background import queue: links, playlists and song lists -> charts (and a set for playlists).

One worker thread processes songs in order: download -> analyze -> save chart -> add to the set.
The queue is saved to library/imports.json, so closing the app mid-playlist picks back up next launch.
Songs already in the library (same video) are reused instead of downloaded again.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import time
import traceback
from pathlib import Path

from . import engine
from . import sources

ACTIVE = ("queued", "downloading", "charting")
CONFIRM_OVER = 40  # bigger imports ask first
JUNK = re.compile(r"\s*[\(\[\{][^\)\]\}]*(official|audio|video|lyric|visuali[sz]er|hd|hq|4k|remaster|live|mv)[^\)\]\}]*[\)\]\}]",
                  re.I)


def tidy_title(meta: dict) -> tuple[str, str]:
    """('Song', 'Artist') from download metadata, cleaning up YouTube-style titles."""
    title, artist = meta["title"], meta.get("artist") or ""
    title = JUNK.sub("", title).split(" | ")[0].strip()
    if not artist and " - " in title:
        a, t = title.split(" - ", 1)
        artist, title = a.strip(), t.strip()
    if not artist:
        artist = re.sub(r"\s*-\s*Topic$|VEVO$", "", meta.get("uploader") or "").strip()
    return title or meta["title"], artist


class ImportManager:
    def __init__(self, lib: Path, new_chart_dir, sets_lock: threading.Lock, read_sets, write_sets):
        self.lib = lib
        self.file = lib / "imports.json"
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.new_chart_dir = new_chart_dir
        self.sets_lock, self.read_sets, self.write_sets = sets_lock, read_sets, write_sets
        self.jobs = json.loads(self.file.read_text()) if self.file.exists() else []
        for job in self.jobs:  # anything mid-flight when the app closed goes back in the queue
            for it in job["items"]:
                if it["status"] in ("downloading", "charting"):
                    it["status"], it["progress"] = "queued", 0
        self._save()
        threading.Thread(target=self._worker, daemon=True).start()

    # ---------- public ----------
    def create(self, text: str, beats: int = 4, bpm: float | None = None, confirm: bool = False) -> dict:
        resolved = sources.resolve(text)
        if len(resolved["items"]) > CONFIRM_OVER and not confirm:
            return {"needs_confirm": True, "count": len(resolved["items"]), "name": resolved["name"]}
        job = {
            "id": f"imp{int(time.time() * 1000) % 10**10}",
            "name": resolved["name"], "created": time.time(), "beats": beats, "bpm": bpm,
            "set_id": None,
            "items": [{"title": it["title"], "target": it["target"], "status": "queued",
                       "progress": 0, "error": None, "chart_id": None} for it in resolved["items"]],
        }
        if len(job["items"]) > 1:
            job["set_id"] = f"set{int(time.time() * 1000) % 10**10}"
            with self.sets_lock:
                sets = self.read_sets()
                sets.append({"id": job["set_id"], "name": job["name"], "charts": [], "import_id": job["id"]})
                self.write_sets(sets)
        with self.lock:
            self.jobs.insert(0, job)
            self._save()
        self.wake.set()
        return job

    def list(self) -> list:
        with self.lock:
            return json.loads(json.dumps(self.jobs))

    def retry(self, job_id: str):
        with self.lock:
            for it in self._job(job_id)["items"]:
                if it["status"] in ("failed", "cancelled"):
                    it.update(status="queued", error=None, progress=0)
            self._save()
        self.wake.set()

    def cancel(self, job_id: str):
        with self.lock:
            for it in self._job(job_id)["items"]:
                if it["status"] == "queued":
                    it["status"] = "cancelled"
            self._save()

    def remove(self, job_id: str):
        with self.lock:
            self.cancel(job_id)
            self.jobs = [j for j in self.jobs if j["id"] != job_id]
            self._save()

    # ---------- internals ----------
    def _job(self, job_id):
        for j in self.jobs:
            if j["id"] == job_id:
                return j
        raise KeyError(job_id)

    def _save(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.jobs, indent=1))
        tmp.replace(self.file)

    def _next(self):
        with self.lock:
            for job in reversed(self.jobs):  # oldest job first
                for i, it in enumerate(job["items"]):
                    if it["status"] == "queued":
                        return job, i
        return None, None

    def _set_item(self, job, i, **kw):
        with self.lock:
            job["items"][i].update(kw)
            self._save()

    def _existing_chart(self, source_id: str):
        for d in self.lib.iterdir():
            f = d / "chart.json"
            if f.exists():
                try:
                    c = json.loads(f.read_text())
                except Exception:  # noqa: BLE001
                    continue
                if (c.get("source") or {}).get("id") == source_id:
                    return d.name
        return None

    def _sync_set(self, job):
        """Set order follows the playlist; charts added to the set by hand are kept at the end."""
        if not job.get("set_id"):
            return
        with self.sets_lock:
            sets = self.read_sets()
            for s in sets:
                if s["id"] == job["set_id"]:
                    from_job = [it["chart_id"] for it in job["items"] if it.get("chart_id")]
                    extra = [c for c in s["charts"] if c not in from_job]
                    s["charts"] = from_job + extra
            self.write_sets(sets)

    def _worker(self):
        did_one = False
        while True:
            job, i = self._next()
            if job is None:
                self.wake.wait(timeout=5)
                self.wake.clear()
                continue
            if did_one:
                sources.polite_pause()
            did_one = True
            self._process(job, i)

    def _process(self, job, i):
        it = job["items"][i]
        tmp = tempfile.mkdtemp(prefix="nc-dl-")
        try:
            yt = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/|music\.youtube\.com/watch\?v=)([\w-]{11})", it["target"])
            existing = self._existing_chart(f"Youtube:{yt.group(1)}") if yt else None
            if existing:  # already charted: don't download again
                self._set_item(job, i, status="done", chart_id=existing, progress=100, note="Already in your library")
                self._sync_set(job)
                return
            self._set_item(job, i, status="downloading", progress=0)
            meta = sources.download(it["target"], tmp, progress=lambda p: self._set_item(job, i, progress=p))

            existing = self._existing_chart(meta["source_id"])
            if existing:
                self._set_item(job, i, status="done", chart_id=existing, progress=100, note="Already in your library")
                self._sync_set(job)
                return

            # Song lists / Spotify: the name you typed beats a messy video title. Feeds/odd sites: the
            # playlist's title beats a file name.
            if it["target"].startswith("ytsearch") or (not meta.get("artist") and len(it["title"]) > len(meta["title"])):
                meta = {**meta, "title": it["title"], "artist": ""}
            title, artist = tidy_title(meta)
            self._set_item(job, i, status="charting", title=f"{artist} - {title}" if artist else title, progress=100)
            chart_id, d = self.new_chart_dir(title)
            audio = d / ("audio" + Path(meta["path"]).suffix)
            shutil.move(meta["path"], audio)
            try:
                res = engine.analyze_file(str(audio), d, self.lib, beats=job.get("beats", 4), bpm=job.get("bpm"),
                                          log=lambda m: self._set_item(job, i, stage=m))
            except Exception:
                shutil.rmtree(d, ignore_errors=True)
                raise
            chart = engine.build_chart(res, title, Path(meta["path"]).name)
            chart["artist"] = artist
            chart["source"] = {"url": meta["url"], "id": meta["source_id"]}
            (d / "chart.json").write_text(json.dumps(chart, indent=2))
            self._set_item(job, i, status="done", chart_id=chart_id)
            self._sync_set(job)
        except sources.SourceError as e:
            self._set_item(job, i, status="failed", error=str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._set_item(job, i, status="failed", error=f"{type(e).__name__}: {e}"[:240])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
