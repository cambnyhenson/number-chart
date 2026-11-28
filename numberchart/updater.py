"""Self-updating for the Mac app: new code comes straight from the public GitHub repo.

The app has a shell (bundled Python, PyTorch, ffmpeg - rarely changes, needs a rebuild) and code
(app.py, numberchart/, static/, macos/launcher.py - changes often). Updates replace only the code:

  ~/Library/Application Support/Number Chart/code/<commit>/    downloaded versions
  ~/Library/Application Support/Number Chart/code/state.json   which one is current / pending / bad

A new version starts "on trial". If it never reports healthy (crash, won't start), the next launch
rolls back to the previous version and marks the bad one so it's never retried.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = os.environ.get("NUMBERCHART_REPO", "cambnyhenson/number-chart")
BRANCH = os.environ.get("NUMBERCHART_BRANCH", "main")
KEEP = ("app.py", "VERSION", "requirements.txt", "requirements-ai.txt", "numberchart/", "static/", "macos/launcher.py",
        "macos/menubar.png", "macos/SHELL_VERSION")
UA = {"User-Agent": "NumberChart-Updater", "Accept": "application/vnd.github+json"}

# shared with app.py's /api/version (same process)
STATE = {"running": None, "running_date": None, "latest": None, "pending": None, "status": "idle",
         "needs_rebuild": False, "error": None, "checked": None}


# ---------------------------------------------------------------- versions
def read_version(code_dir: Path) -> tuple[str | None, str | None]:
    """(commit, date) stamped into VERSION by `git archive` / GitHub tarballs; (None, None) for a dev checkout."""
    try:
        txt = (code_dir / "VERSION").read_text().strip()
    except OSError:
        return None, None
    if not txt or "$Format" in txt:
        return None, None
    parts = txt.split()
    return parts[0], (parts[1] if len(parts) > 1 else None)


def shell_version(code_dir: Path) -> int:
    for p in (code_dir / "macos" / "SHELL_VERSION", code_dir / "SHELL_VERSION"):
        try:
            return int(p.read_text().strip())
        except (OSError, ValueError):
            continue
    return 1


# ---------------------------------------------------------------- state file
def _state_path(support: Path) -> Path:
    return support / "code" / "state.json"


def load_state(support: Path) -> dict:
    try:
        return {"current": None, "previous": None, "pending": None, "trying": None, "healthy": None, "bad": [],
                **json.loads(_state_path(support).read_text())}
    except (OSError, ValueError):
        return {"current": None, "previous": None, "pending": None, "trying": None, "healthy": None, "bad": []}


def save_state(support: Path, st: dict):
    p = _state_path(support)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2))
    tmp.replace(p)


def code_dir_for(support: Path, sha: str) -> Path:
    return support / "code" / sha


def choose_code(support: Path, bundle_dir: Path) -> Path:
    """Called at boot: apply a pending update, roll back a failed trial, return the code folder to run."""
    st = load_state(support)
    bundle_shell = shell_version(bundle_dir)

    # last boot tried a version that never reported healthy -> roll back
    if st.get("trying") and st.get("trying") != st.get("healthy"):
        bad = st["trying"]
        st.setdefault("bad", []).append(bad)
        if st.get("current") == bad:
            st["current"] = st.get("previous") if st.get("previous") != bad else None
        st["trying"] = None
        print(f"updater: version {bad[:7]} failed to start last time; rolled back")

    if st.get("pending"):
        if st["pending"] not in st.get("bad", []):
            st["previous"], st["current"] = st.get("current"), st["pending"]
        st["pending"] = None

    cur = st.get("current")
    if cur:
        d = code_dir_for(support, cur)
        bundle_sha, _ = read_version(bundle_dir)
        if (not (d / "app.py").exists() or read_version(d)[0] is None or shell_version(d) > bundle_shell
                or cur in st.get("bad", [])):
            st["current"] = None
        elif bundle_sha and _commit_is_older(cur, bundle_dir, d):
            st["current"] = None  # a freshly built app is newer than the downloaded code
        else:
            st["trying"] = cur
            save_state(support, st)
            return d
    save_state(support, st)
    return bundle_dir


def _commit_is_older(sha: str, bundle_dir: Path, code_dir: Path) -> bool:
    _, bdate = read_version(bundle_dir)
    _, cdate = read_version(code_dir)
    return bool(bdate and cdate and cdate < bdate)


def mark_healthy(support: Path, sha: str | None):
    st = load_state(support)
    if sha and st.get("trying") == sha:
        st["healthy"], st["trying"] = sha, None
        save_state(support, st)
        # tidy: keep only current, previous and pending
        keep = {st.get("current"), st.get("previous"), st.get("pending")}
        for d in (support / "code").iterdir():
            if d.is_dir() and d.name not in keep:
                shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- checking & downloading
def latest() -> dict:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}", headers=UA)
    d = json.loads(urllib.request.urlopen(req, timeout=20).read())
    return {"sha": d["sha"], "date": d["commit"]["committer"]["date"],
            "message": d["commit"]["message"].split("\n")[0][:120]}


def download(support: Path, sha: str) -> Path:
    url = f"https://codeload.github.com/{REPO}/tar.gz/{sha}"
    data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
    dest = code_dir_for(support, sha)
    (support / "code").mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=support / "code", prefix=".dl-"))
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for m in tf.getmembers():
            parts = m.name.split("/", 1)
            if len(parts) < 2 or not (m.isfile() or m.isdir()):
                continue
            rel = parts[1]
            if not rel or rel.startswith("/") or ".." in Path(rel).parts:
                continue
            if not any(rel == k or rel.startswith(k) for k in KEEP):
                continue
            target = tmp / rel
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with tf.extractfile(m) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    if dest.exists():
        shutil.rmtree(dest)
    tmp.replace(dest)
    return dest


def verify(code_dir: Path, pylib: Path | None = None) -> str | None:
    """Load the new code in a separate Python. Returns an error message, or None if it's fine."""
    with tempfile.TemporaryDirectory() as lib:
        env = {**os.environ, "NUMBERCHART_LIBRARY": lib, "PYTHONDONTWRITEBYTECODE": "1"}
        if pylib:
            env["PYTHONPATH"] = str(pylib)
        r = subprocess.run([sys.executable, "-c",
                            "import sys; sys.path.insert(0, sys.argv[1]); import app; "
                            "from numberchart import pro, learn, engine, chart; print('ok')", str(code_dir)],
                           capture_output=True, text=True, timeout=300, env=env)
    if r.returncode != 0 or "ok" not in r.stdout:
        return (r.stderr or r.stdout).strip().splitlines()[-1][:300] if (r.stderr or r.stdout) else "failed to load"
    return None


def _requirement_lines(code_dir: Path) -> list[str]:
    out = []
    for f in ("requirements.txt", "requirements-ai.txt"):
        try:
            for line in (code_dir / f).read_text().splitlines():
                line = line.split("#")[0].strip()
                if line:
                    out.append(line)
        except OSError:
            pass
    return out


def missing_requirements(code_dir: Path) -> list[str]:
    try:
        from packaging.requirements import Requirement
    except ImportError:
        from pip._vendor.packaging.requirements import Requirement
    import importlib.metadata as md
    missing = []
    for line in _requirement_lines(code_dir):
        try:
            req = Requirement(line)
        except Exception:  # noqa: BLE001
            continue
        try:
            have = md.version(req.name)
        except md.PackageNotFoundError:
            missing.append(line)
            continue
        if req.specifier and have not in req.specifier:
            missing.append(line)
    return missing


def install(lines: list[str], pylib: Path):
    if lines:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "--target", str(pylib),
                        "--no-warn-script-location", *lines], check=True, timeout=1800)


# ---------------------------------------------------------------- the whole check
def check_and_prepare(support: Path, running_dir: Path, bundle_dir: Path, pylib: Path, log=print) -> dict:
    """Look for a newer version and get it ready to apply on the next restart."""
    STATE.update(status="checking", error=None)
    try:
        info = latest()
        STATE.update(latest=info, checked=time.strftime("%Y-%m-%d %H:%M"))
        st = load_state(support)
        running_sha, running_date = read_version(running_dir)
        newer = not running_date or info["date"] > running_date  # never "update" to something older
        if info["sha"] == running_sha or info["sha"] in st.get("bad", []) or not newer:
            STATE["status"] = "current"
            return STATE
        if st.get("pending") == info["sha"]:
            STATE.update(status="ready", pending=info)
            return STATE
        STATE["status"] = "downloading"
        log(f"updater: downloading {info['sha'][:7]} ({info['message']})")
        d = download(support, info["sha"])
        if shell_version(d) > shell_version(bundle_dir):
            STATE.update(status="needs_rebuild", needs_rebuild=True)
            return STATE
        need = missing_requirements(d)
        if need:
            STATE["status"] = "installing"
            log(f"updater: installing {need}")
            install(need, pylib)
        STATE["status"] = "verifying"
        err = verify(d, pylib)
        if err:
            st = load_state(support)
            st.setdefault("bad", []).append(info["sha"])
            save_state(support, st)
            STATE.update(status="error", error=f"New version didn't load: {err}")
            return STATE
        st = load_state(support)
        st["pending"] = info["sha"]
        save_state(support, st)
        STATE.update(status="ready", pending=info)
        log(f"updater: {info['sha'][:7]} ready; restart to apply")
    except Exception as e:  # noqa: BLE001
        STATE.update(status="error", error=f"{type(e).__name__}: {e}"[:300])
    return STATE
