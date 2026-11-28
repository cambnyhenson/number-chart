"""Turn whatever got pasted into a list of songs to fetch, and download one song's audio.

Accepted input (one box, any mix):
  * A link to a video / track:      YouTube, YouTube Music, SoundCloud, Vimeo, Bandcamp… (anything yt-dlp supports)
  * A playlist / album link:        YouTube or YouTube Music playlists, SoundCloud sets, Bandcamp albums…
  * A Spotify playlist/album/track: Spotify audio is DRM-locked, so we read the track list and find each song
                                    on YouTube instead (best effort -- if Spotify changes its page, paste the list)
  * A list of songs, one per line:  "Artist - Title" or just "Title"; each is searched on YouTube
"""
from __future__ import annotations

import json
import os
import random
import re
import time
import urllib.request

from .tools import deno_path, ffmpeg_path

SPOTIFY_RE = re.compile(r"open\.spotify\.com/(?:intl-[a-z]+/)?(playlist|album|track)/([A-Za-z0-9]+)")
URL_RE = re.compile(r"^https?://", re.I)
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
MAX_MINUTES = float(os.environ.get("NUMBERCHART_MAX_MINUTES", "20"))


class SourceError(Exception):
    pass


def _ydl_opts(**extra) -> dict:
    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "retries": 5, "fragment_retries": 5, "extractor_retries": 3, "socket_timeout": 30,
        "noplaylist": True,
    }
    if deno_path():
        opts["js_runtimes"] = {"deno": {"path": deno_path()}}
    if ffmpeg_path():
        opts["ffmpeg_location"] = ffmpeg_path()
    browser = os.environ.get("NUMBERCHART_COOKIES_FROM")  # e.g. "chrome" if YouTube asks you to sign in
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    opts.update(extra)
    return opts


def _search_query(text: str) -> str:
    # Studio "official audio" uploads chart far better than live videos.
    return f"ytsearch1:{text} official audio"


def _clean_line(line: str) -> str:
    line = re.sub(r"^\s*(\d+[.)]|[-*•])\s*", "", line)  # "1. Song", "- Song"
    return line.replace("–", "-").replace("—", "-").strip()


def resolve(text: str) -> dict:
    """Return {"name": str, "items": [{"title", "target"}]} where target is a URL or ytsearch query."""
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
    if not lines:
        raise SourceError("Paste a link or a list of songs.")
    if len(lines) == 1 and URL_RE.match(lines[0]):
        return _resolve_url(lines[0])

    items, name = [], None
    for line in lines:
        if URL_RE.match(line):
            r = _resolve_url(line)
            items += r["items"]
            name = name or r["name"]
        else:
            song = _clean_line(line)
            if song:
                items.append({"title": song, "target": _search_query(song)})
    return {"name": name or f"Song list ({len(items)})", "items": items}


def single_song_url(url: str) -> str:
    """A link to one video stays one video. YouTube adds `&list=…` when you copy a song from a playlist
    or Mix; following that list is how one Johnny Cash song turned into 300."""
    from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
    u = urlparse(url)
    host = u.netloc.lower()
    if "youtube.com" in host and u.path == "/watch":
        q = parse_qs(u.query)
        if "v" in q:
            return urlunparse(u._replace(query=urlencode({"v": q["v"][0]})))
    if host.endswith("youtu.be"):
        return urlunparse(u._replace(query=""))
    if "soundcloud.com" in host and "/sets/" not in u.path:
        return urlunparse(u._replace(query=""))  # ?in=sets/… is the same trick on SoundCloud
    return url


def _resolve_url(url: str) -> dict:
    m = SPOTIFY_RE.search(url)
    if m:
        return _resolve_spotify(m.group(1), m.group(2))
    url = single_song_url(url)
    from urllib.parse import parse_qs, urlparse
    lst = parse_qs(urlparse(url).query).get("list", [""])[0]
    if lst.startswith("RD"):
        raise SourceError("That's a YouTube Mix. Mixes are endless auto-generated radio, not a playlist. "
                          "Paste a single song's link, or a real playlist.")
    import yt_dlp
    try:
        # noplaylist: if a link is both a video and a playlist, take just the video
        with yt_dlp.YoutubeDL(_ydl_opts(noplaylist=True, extract_flat="in_playlist")) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"Couldn't read that link: {_short(e)}")
    if info.get("_type") in ("playlist", "multi_video") or info.get("entries"):
        items = []
        for e in info.get("entries") or []:
            if not e:
                continue
            target = e.get("url") or e.get("webpage_url") or e.get("id")
            if e.get("ie_key") == "Youtube" and e.get("id"):
                target = f"https://www.youtube.com/watch?v={e['id']}"
            title = e.get("title") or target
            if title in ("[Private video]", "[Deleted video]"):
                continue
            items.append({"title": title, "target": target})
        if not items:
            raise SourceError("That playlist looks empty or private.")
        return {"name": info.get("title") or "Playlist", "items": items}
    return {"name": info.get("title") or "Song", "items": [{"title": info.get("title") or url,
                                                             "target": info.get("webpage_url") or url}]}


def _resolve_spotify(kind: str, sid: str) -> dict:
    """Read a Spotify list from its public embed page. Best effort: Spotify can change this page anytime."""
    try:
        req = urllib.request.Request(f"https://open.spotify.com/embed/{kind}/{sid}", headers={"User-Agent": UA})
        html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
        data = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S).group(1))
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"Couldn't read that Spotify link ({_short(e)}). Paste the song list instead.")

    entity = _find_key(data, "entity") or {}
    name = entity.get("name") or entity.get("title") or "Spotify"
    tracks = entity.get("trackList") or _find_key(data, "trackList") or []
    items = []
    for t in tracks:
        title, artist = t.get("title") or t.get("name"), t.get("subtitle") or ""
        if title:
            song = f"{artist.split(',')[0].strip()} - {title}" if artist else title
            items.append({"title": song, "target": _search_query(song)})
    if not items and kind == "track":
        artists = ", ".join(a.get("name", "") for a in entity.get("artists", []) if isinstance(a, dict))
        song = f"{artists} - {name}" if artists else name
        items.append({"title": song, "target": _search_query(song)})
    if not items:
        raise SourceError("Couldn't find the tracks on that Spotify page. Paste the song list instead.")
    return {"name": name, "items": items}


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def _short(e: Exception) -> str:
    msg = str(e).replace("ERROR: ", "")
    msg = re.sub(r"\x1b\[[0-9;]*m", "", msg)
    low = msg.lower()
    login_fix = ("Set NUMBERCHART_COOKIES_FROM=chrome (or firefox / safari / edge) and restart, "
                 "so it can use your browser's YouTube login.")
    if "sign in to confirm" in low or "not a bot" in low:
        return "YouTube wants a sign-in check. " + login_fix
    if "age" in low and ("restrict" in low or "confirm your age" in low):
        return "Age-restricted video. " + login_fix
    if "private video" in low:
        return "That video is private."
    if "video unavailable" in low or "has been removed" in low or "404" in low:
        return "Not found (removed, private, or a bad link)."
    if "not available in your country" in low or "geo" in low:
        return "Blocked in your country."
    if "members-only" in low or "join this channel" in low:
        return "Members-only video."
    if "unable to connect" in low or "timed out" in low or "getaddrinfo" in low or "network is unreachable" in low:
        return "Couldn't reach the site. Check your internet connection, then hit Retry."
    if "http error 403" in low or "challenge" in low:
        return "YouTube blocked the download. Restart the app (it updates the downloader on launch), then Retry."
    return msg.split("\n")[0][:240]


def download(target: str, dest_dir: str, progress=None) -> dict:
    """Download the best audio for one item into dest_dir/audio.<ext>. Returns metadata."""
    import yt_dlp

    def hook(d):
        if progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                progress(min(99, int(100 * d.get("downloaded_bytes", 0) / total)))

    def too_long(info, *, incomplete):
        dur = info.get("duration")
        if dur and dur > MAX_MINUTES * 60:
            return f"Longer than {int(MAX_MINUTES)} min (probably not a single song)"
        return None

    opts = _ydl_opts(
        format="bestaudio[ext=m4a]/bestaudio/best",
        outtmpl=os.path.join(dest_dir, "audio.%(ext)s"),
        progress_hooks=[hook], match_filter=too_long,
    )
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=True)
    except Exception as e:  # noqa: BLE001
        raise SourceError(_short(e))
    if info.get("entries"):  # ytsearch returns a playlist of 1
        info = info["entries"][0] if info["entries"] else None
    if not info:
        raise SourceError("No match found.")
    files = [f for f in os.listdir(dest_dir) if f.startswith("audio.") and not f.endswith(".part")]
    if not files:
        raise SourceError(info.get("__match_filter_reason") or "Skipped (too long, or no audio).")
    return {
        "path": os.path.join(dest_dir, files[0]),
        "title": info.get("track") or info.get("title") or "Untitled",
        "artist": info.get("artist") or info.get("creator") or "",
        "uploader": info.get("uploader") or "",
        "url": info.get("webpage_url") or target,
        "source_id": f"{info.get('extractor_key', '')}:{info.get('id', '')}",
        "duration": info.get("duration"),
    }


def polite_pause():
    """A short random gap between downloads so a 40-song playlist doesn't look like a bot."""
    time.sleep(random.uniform(1.5, 4.0))
