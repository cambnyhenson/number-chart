"""Number Chart for Mac: a menu-bar app that runs the chart server and opens it in your browser.

- Serves on your network too, so an iPad on the same Wi-Fi can use it (menu shows the address + QR page).
- Charts live in ~/Library/Application Support/Number Chart/library.
- Keeps yt-dlp (the YouTube downloader) current: checks PyPI at launch and installs newer versions
  into Application Support, which take priority over the copy bundled in the app.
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
HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE))
os.chdir(HERE)
os.environ["NUMBERCHART_LIBRARY"] = str(LIB)
os.environ["NUMBERCHART_LAN"] = "1"

_log = open(LOG, "a", buffering=1)
sys.stdout = sys.stderr = _log
print(f"\n=== Number Chart starting {time.ctime()} ===")


def port_in_use_by_us(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=1.5) as r:
            return "lan_url" in json.loads(r.read())
    except Exception:  # noqa: BLE001
        return False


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
    # Already running? Just open it.
    if port_in_use_by_us(8765):
        webbrowser.open("http://localhost:8765")
        return

    port = free_port()
    import uvicorn
    from app import app as fastapp

    server = uvicorn.Server(uvicorn.Config(fastapp, host="0.0.0.0", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    threading.Thread(target=update_ytdlp, daemon=True).start()

    local = f"http://localhost:{port}"
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    webbrowser.open(local)

    import rumps

    ip = lan_ip()
    ipad_url = f"http://{ip}:{port}" if ip else "not on a network"

    class NumberChartApp(rumps.App):
        def __init__(self):
            icon = HERE / "menubar.png"
            super().__init__("Number Chart", icon=str(icon) if icon.exists() else None,
                             title=None if icon.exists() else "145", template=True, quit_button=None)
            self.ipad_item = rumps.MenuItem(f"iPad: {ipad_url}")
            self.menu = [
                rumps.MenuItem("Open Number Chart", callback=lambda _: webbrowser.open(local)),
                rumps.MenuItem("Connect an iPad…", callback=lambda _: webbrowser.open(local + "/ipad.html")),
                self.ipad_item,
                None,
                rumps.MenuItem("Show Charts in Finder", callback=lambda _: subprocess.run(["open", str(LIB)])),
                rumps.MenuItem("Show Log", callback=lambda _: subprocess.run(["open", "-a", "Console", str(LOG)])),
                None,
                rumps.MenuItem("Quit Number Chart", callback=self.quit),
            ]

        @rumps.timer(30)
        def refresh_ip(self, _):
            new_ip = lan_ip()
            self.ipad_item.title = f"iPad: http://{new_ip}:{port}" if new_ip else "iPad: not on a network"

        def quit(self, _):
            server.should_exit = True
            rumps.quit_application()

    NumberChartApp().run()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        raise
