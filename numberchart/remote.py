"""Reach Number Chart from anywhere through Tailscale (a private network between your own devices).

Nothing here opens anything to the public internet: `tailscale serve` only answers devices signed in to
your own Tailscale account, over HTTPS, at https://<this-mac>.<your-tailnet>.ts.net
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

CANDIDATES = [
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",  # Mac App Store / standalone app
    "/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale", "/usr/bin/tailscale",
]


def cli() -> str | None:
    p = shutil.which("tailscale")
    if p:
        return p
    for c in CANDIDATES:
        if Path(c).exists():
            return c
    return None


def _run(args, timeout=8):
    c = cli()
    if not c:
        return None
    try:
        r = subprocess.run([c, *args], capture_output=True, text=True, timeout=timeout)
        return r
    except Exception:  # noqa: BLE001
        return None


def status(port: int) -> dict:
    """{'installed', 'running', 'host', 'serving', 'url'} for the Number Chart server on `port`."""
    out = {"installed": cli() is not None, "running": False, "host": None, "serving": False, "url": None}
    r = _run(["status", "--json"])
    if not r or r.returncode != 0:
        return out
    try:
        st = json.loads(r.stdout)
    except ValueError:
        return out
    out["running"] = st.get("BackendState") == "Running"
    host = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
    out["host"] = host or None
    r = _run(["serve", "status", "--json"])
    if r and r.returncode == 0 and r.stdout.strip():
        try:
            sv = json.loads(r.stdout)
        except ValueError:
            sv = {}
        for hostport, web in (sv.get("Web") or {}).items():
            for handler in (web.get("Handlers") or {}).values():
                if re.search(rf":{port}\b", handler.get("Proxy", "")):
                    out["serving"] = True
                    h = hostport.rsplit(":", 1)
                    out["url"] = f"https://{h[0]}" + ("" if len(h) == 1 or h[1] == "443" else f":{h[1]}")
    return out


def turn_on(port: int) -> dict:
    """Start `tailscale serve` for this port in the background. If Tailscale needs you to allow HTTPS
    for your account first, returns {'consent_url': ...} to open in a browser."""
    c = cli()
    if not c:
        return {"error": "Tailscale isn't installed on this Mac."}
    try:
        p = subprocess.Popen([c, "serve", "--bg", str(port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True)
        try:
            out, _ = p.communicate(timeout=15)
        except subprocess.TimeoutExpired:  # it's waiting on a consent page
            p.kill()
            out, _ = p.communicate()
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    m = re.search(r"https://login\.tailscale\.com/\S+", out or "")
    if m:
        return {"consent_url": m.group(0)}
    st = status(port)
    if st["serving"]:
        return {"url": st["url"]}
    return {"error": (out or "Tailscale didn't say why.").strip()[:300]}
