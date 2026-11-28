"""Number Chart for Mac: a menu-bar app that runs the chart server and opens it in your browser.

- Serves on your network too, so an iPad on the same Wi-Fi can use it (menu shows the address + QR page).
- Charts live in ~/Library/Application Support/Number Chart/library.
- Keeps yt-dlp (the YouTube downloader) current: checks PyPI at launch and installs newer versions
  into Application Support, which take priority over the copy bundled in the app.
- Updates itself from GitHub (numberchart/updater.py). This file is both the bootstrap inside the app
  bundle and the main program of each downloaded version: the bundled copy picks which version to run
  and re-launches into it, so the menu-bar app itself is updatable too.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

SUPPORT = Path.home() / "Library" / "Application Support" / "Number Chart"
LIB = SUPPORT / "library"
PYLIB = SUPPORT / "pylib"          # updated yt-dlp lives here
LOG = SUPPORT / "number-chart.log"
for d in (LIB, PYLIB):
    d.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(PYLIB))
BOOTED = os.environ.get("NUMBERCHART_BOOTED") == "1"
# where this code lives: the bundle's Resources/app, or a downloaded version's folder
HERE = Path(os.environ["NUMBERCHART_CODE_DIR"]) if BOOTED else Path(__file__).resolve().parent
BUNDLE_LAUNCHER = os.environ.get("NUMBERCHART_BUNDLE_LAUNCHER") or str(Path(__file__).resolve())
BUNDLE_DIR = Path(BUNDLE_LAUNCHER).parent
sys.path.insert(1, str(HERE))
os.chdir(SUPPORT)   # never the app's own folder: it can vanish if the app is moved or updated while running
os.environ["NUMBERCHART_LIBRARY"] = str(LIB)
os.environ["NUMBERCHART_MODELS"] = str(SUPPORT / "models")
os.environ["NUMBERCHART_LAN"] = "1"

_log = open(LOG, "a", buffering=1)
sys.stdout = sys.stderr = _log
print(f"\n=== Number Chart starting {time.ctime()} ({HERE}) ===")


def relaunch(skip_updates=False):
    """Start over from the bundled launcher (which applies a pending update) in this same process slot."""
    env = {k: v for k, v in os.environ.items() if k not in ("NUMBERCHART_BOOTED", "NUMBERCHART_CODE_DIR")}
    env["NUMBERCHART_BUNDLE_LAUNCHER"] = BUNDLE_LAUNCHER
    if skip_updates:
        env["NUMBERCHART_SKIP_UPDATES"] = "1"
    else:
        env.pop("NUMBERCHART_SKIP_UPDATES", None)
    sys.stdout.flush()
    os.execve(sys.executable, [sys.executable, BUNDLE_LAUNCHER], env)


def boot():
    """Bundled copy only: choose the version to run (applying updates / rolling back) and switch to it."""
    if BOOTED or os.environ.get("NUMBERCHART_SKIP_UPDATES") == "1":
        return
    try:
        from numberchart import updater
        chosen = updater.choose_code(SUPPORT, BUNDLE_DIR)
    except Exception as e:  # noqa: BLE001
        print("updater: boot check failed, running the bundled version:", e)
        return
    if chosen.resolve() != BUNDLE_DIR.resolve() and (chosen / "macos" / "launcher.py").exists():
        print("updater: running downloaded version", chosen.name[:7])
        env = {**os.environ, "NUMBERCHART_BOOTED": "1", "NUMBERCHART_CODE_DIR": str(chosen),
               "NUMBERCHART_BUNDLE_LAUNCHER": BUNDLE_LAUNCHER}
        sys.stdout.flush()
        os.execve(sys.executable, [sys.executable, str(chosen / "macos" / "launcher.py")], env)


def running_instance(port: int):
    """Info from a Number Chart already serving on this port, or None."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=3) as r:
            info = json.loads(r.read())
            return info if "lan_url" in info else None
    except Exception:  # noqa: BLE001
        return None


def stop_instance(port: int):
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", method="POST")
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:  # noqa: BLE001
        pass
    for _ in range(50):  # wait for the port to free up
        time.sleep(0.1)
        if running_instance(port) is None:
            return


def free_port(start: int = 8765) -> int:
    for p in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("0.0.0.0", p))
                return p
            except OSError:
                continue
    raise RuntimeError("No free port")


def lan_ip() -> str | None:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


def update_ytdlp():
    """Install a newer yt-dlp into PYLIB if PyPI has one. Quiet no-op when offline."""
    try:
        latest = json.loads(urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=10).read())["info"]["version"]
        import importlib.metadata as md
        current = md.version("yt-dlp")
        if current == latest:
            print(f"yt-dlp {current} is current")
            return
        print(f"updating yt-dlp {current} -> {latest}")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "--target", str(PYLIB),
                        "--no-warn-script-location", f"yt-dlp[default]=={latest}"], check=True, timeout=600)
        print("yt-dlp updated (takes effect for the next import)")
    except Exception as e:  # noqa: BLE001
        print("yt-dlp update check skipped:", e)


def main():
    # Already running? If it's this same, healthy copy, just open it. If it's an older copy, or one
    # whose files were moved/deleted while it ran (e.g. started from the DMG, then ejected), replace it.
    other = running_instance(8765)
    if other:
        if other.get("files_ok") and Path(other.get("app_dir", "")).resolve() == HERE.resolve():
            webbrowser.open("http://localhost:8765")
            return
        print("replacing a stale running copy:", other.get("app_dir"))
        stop_instance(8765)

    port = free_port()
    import uvicorn
    from app import app as fastapp
    from numberchart import updater
    running_sha, running_date = updater.read_version(HERE)
    updater.STATE.update(running=running_sha, running_date=running_date)

    server = uvicorn.Server(uvicorn.Config(fastapp, host="0.0.0.0", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    threading.Thread(target=update_ytdlp, daemon=True).start()

    def prefetch_models():  # first launch downloads ~200 MB of AI models; later launches just load them
        try:
            from numberchart import engine, models
            if models.torch_available():
                models.prefetch(log=lambda m: print("models:", m), stems=engine.settings(LIB)["stems"])
        except Exception as e:  # noqa: BLE001
            print("model prefetch skipped:", e)
    threading.Thread(target=prefetch_models, daemon=True).start()

    local = f"http://localhost:{port}"
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    if not server.started:
        raise RuntimeError("server didn't start")
    import rumps   # before marking healthy, so a broken menu bar counts as a failed start
    updater.mark_healthy(SUPPORT, running_sha)   # this version works: no rollback next time
    webbrowser.open(local)

    ip = lan_ip()
    ipad_url = f"http://{ip}:{port}" if ip else "not on a network"

    class NumberChartApp(rumps.App):
        def __init__(self):
            icon = next((p for p in (HERE / "menubar.png", HERE / "macos" / "menubar.png") if p.exists()),
                        HERE / "menubar.png")
            super().__init__("Number Chart", icon=str(icon) if icon.exists() else None,
                             title=None if icon.exists() else "145", template=True, quit_button=None)
            self.ipad_item = rumps.MenuItem(f"iPad: {ipad_url}")
            self.remote_item = rumps.MenuItem("Anywhere: checking…")
            self.remote_btn = rumps.MenuItem("Turn On Remote Access…", callback=self.remote_on)
            ver = f"{running_sha[:7]}" if running_sha else "development build"
            when = f" · {running_date[:10]}" if running_date else ""
            self.version_item = rumps.MenuItem(f"Version {ver}{when}")
            self.update_btn = rumps.MenuItem("Check for Updates", callback=self.check_updates)
            self.notified = None
            self.menu = [
                rumps.MenuItem("Open Number Chart", callback=lambda _: webbrowser.open(local)),
                rumps.MenuItem("Connect an iPad…", callback=lambda _: webbrowser.open(local + "/ipad.html")),
                self.ipad_item,
                self.remote_item,
                self.remote_btn,
                None,
                rumps.MenuItem("Show Charts in Finder", callback=lambda _: subprocess.run(["open", str(LIB)])),
                None,
                self.version_item,
                self.update_btn,
                rumps.MenuItem("Show Log", callback=lambda _: subprocess.run(["open", "-a", "Console", str(LOG)])),
                None,
                rumps.MenuItem("Quit Number Chart", callback=self.quit),
            ]
            self.refresh_ip(None)

        @rumps.timer(30)
        def refresh_ip(self, _):
            new_ip = lan_ip()
            self.ipad_item.title = f"iPad: http://{new_ip}:{port}" if new_ip else "iPad: not on a network"
            from numberchart import remote
            st = remote.status(port)
            if st["serving"]:
                self.remote_item.title = f"Anywhere: {st['url']}"
                self.remote_btn.title = "Remote Access Is On"
                self.remote_btn.set_callback(None)
            else:
                self.remote_item.title = ("Anywhere: off" if st["running"] else
                                          "Anywhere: needs Tailscale" if not st["installed"] else
                                          "Anywhere: open Tailscale and sign in")
                self.remote_btn.title = "Turn On Remote Access…" if st["running"] else "Set Up Remote Access…"
                self.remote_btn.set_callback(self.remote_on)

        def remote_on(self, _):
            from numberchart import remote
            st = remote.status(port)
            if not st["running"]:  # walk them through installing / signing in
                webbrowser.open(local + "/ipad.html#remote")
                return
            r = remote.turn_on(port)
            if r.get("consent_url"):
                rumps.alert("One-time approval", "Tailscale will open a page asking to allow HTTPS for your account. "
                            "Approve it, then choose Turn On Remote Access again.")
                webbrowser.open(r["consent_url"])
            elif r.get("url"):
                rumps.notification("Number Chart", "Remote access is on", r["url"])
                self.refresh_ip(None)
            else:
                rumps.alert("Couldn't turn on remote access", r.get("error", "Unknown error"))

        # ---------------- updates ----------------
        @rumps.timer(60 * 60 * 24)
        def daily_check(self, _):
            threading.Thread(target=self._check, args=(False,), daemon=True).start()

        def check_updates(self, _):
            st = updater.STATE
            if st["status"] == "ready" and st.get("pending"):
                return self.restart_to_update()
            self.update_btn.title = "Checking for Updates…"
            threading.Thread(target=self._check, args=(True,), daemon=True).start()

        def _check(self, manual):
            st = updater.check_and_prepare(SUPPORT, HERE, BUNDLE_DIR, PYLIB, log=print)
            s = st["status"]
            if s == "ready":
                p = st["pending"]
                self.update_btn.title = f"Restart to Update ({p['date'][:10]})"
                if self.notified != p["sha"]:
                    rumps.notification("Number Chart", "Update ready", p["message"] + "\nChoose Restart to Update in the menu bar.")
                    self.notified = p["sha"]
            elif s == "current":
                self.update_btn.title = "Check for Updates"
                if manual:
                    rumps.notification("Number Chart", "You're up to date", "")
            elif s == "needs_rebuild":
                self.update_btn.title = "New Version Needs a Rebuild"
                if manual:
                    rumps.alert("New version needs a rebuild",
                                "This update changes the app's built-in parts. Double-click Build Number Chart.command "
                                "in your number-chart folder (after a git pull), then reinstall.")
            else:
                self.update_btn.title = "Check for Updates"
                if manual:
                    rumps.alert("Couldn't check for updates", st.get("error") or "Unknown error")

        def restart_to_update(self):
            try:  # don't yank the rug out from under an import or a training run
                busy = json.loads(urllib.request.urlopen(f"{local}/api/imports", timeout=3).read())
                active = sum(1 for j in busy for i in j["items"] if i["status"] in ("queued", "downloading", "charting"))
                tr = json.loads(urllib.request.urlopen(f"{local}/api/training", timeout=3).read())
                if active or tr.get("job", {}).get("running"):
                    what = f"{active} song(s) are still importing" if active else "Training is running"
                    if rumps.alert("Restart now?", f"{what}. Restarting stops it; you can Retry afterwards.",
                                   ok="Restart Anyway", cancel="Later") != 1:
                        return
            except Exception:  # noqa: BLE001
                pass
            server.should_exit = True
            time.sleep(0.5)
            relaunch()

        def quit(self, _):
            server.should_exit = True
            rumps.quit_application()

    app_ui = NumberChartApp()
    threading.Timer(90, lambda: app_ui._check(False)).start()  # first check shortly after launch
    app_ui.run()


if __name__ == "__main__":
    boot()
    try:
        main()
    except (KeyboardInterrupt, GeneratorExit):
        raise
    except BaseException as exc:  # noqa: BLE001  (SystemExit too: a bad version can call exit())
        if isinstance(exc, SystemExit) and exc.code in (0, None):
            raise
        import traceback
        traceback.print_exc()
        if BOOTED:  # a downloaded version failed to start: mark it bad and fall back to the bundled one
            try:
                from numberchart import updater
                st = updater.load_state(SUPPORT)
                bad = HERE.name
                st.setdefault("bad", []).append(bad)
                st["current"] = st.get("previous") if st.get("previous") != bad else None
                st["trying"] = None
                updater.save_state(SUPPORT, st)
            except Exception:  # noqa: BLE001
                pass
            relaunch(skip_updates=True)
        raise
