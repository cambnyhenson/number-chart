"""Locate external binaries. Everything is pip-installable, so nothing needs installing by hand:
ffmpeg comes from imageio-ffmpeg and Deno (yt-dlp's YouTube challenge solver) from the `deno` package,
unless the system already has them."""
from __future__ import annotations

import shutil
from functools import lru_cache


@lru_cache(maxsize=1)
def ffmpeg_path() -> str | None:
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


@lru_cache(maxsize=1)
def deno_path() -> str | None:
    p = shutil.which("deno")
    if p:
        return p
    try:
        from deno import find_deno_bin
        return find_deno_bin()
    except Exception:  # noqa: BLE001
        return None
