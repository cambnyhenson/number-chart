"""McGill Billboard chord annotations -> this app's charts.

The McGill Billboard set (CC0, see data/BILLBOARD-LICENSE.txt) is ~740 expert-transcribed Billboard
Hot 100 songs, 1958-1991: chords, bar lines, meter, key (incl. key changes) and form, timed to a
specific recording. We ship the annotations; the audio is found and downloaded on your Mac.

Format of one annotation line:
    <seconds>\\t[<letter>, <function>, ]| C:maj . G:maj/3 . | (2/4) F:maj | x2[, ->][, (instrument]
'.' repeats the previous chord for one more slot of the bar, slots split a bar evenly,
'(n/d)' sets that bar's meter, 'xN' repeats the line's bars, '# tonic: D' / '# metre: 6/8' between
lines change key or meter from there on.
"""
from __future__ import annotations

import gzip
import json
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "billboard.json.gz"
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
INTERVAL = {"1": 0, "b2": 1, "2": 2, "#2": 3, "b3": 3, "3": 4, "4": 5, "#4": 6, "b5": 6, "5": 7, "#5": 8,
            "b6": 8, "6": 9, "bb7": 9, "b7": 10, "7": 11, "b9": 1, "9": 2, "#9": 3, "11": 5, "#11": 6,
            "b13": 8, "13": 9, "b1": 11, "b11": 4, "#13": 10, "b4": 4}
BASE = {"maj": "maj", "min": "min", "7": "7", "min7": "m7", "maj7": "maj7", "5": "5", "1": "5",
        "sus4": "sus4", "sus2": "sus2", "maj6": "6", "min6": "m6", "9": "9", "min9": "m9", "maj9": "maj9",
        "11": "11", "min11": "m11", "13": "13", "min13": "m9", "maj13": "maj9", "dim": "dim", "dim7": "dim7",
        "hdim7": "m7b5", "aug": "aug", "minmaj7": "min", "sus4(b7)": "7sus"}
FUNCTION = {"intro": "Intro", "verse": "Verse", "chorus": "Chorus", "bridge": "Bridge", "outro": "Outro",
            "pre-chorus": "Pre-Chorus", "prechorus": "Pre-Chorus", "instrumental": "Instrumental",
            "solo": "Solo", "interlude": "Interlude", "coda": "Coda", "fadeout": "Outro", "fade out": "Outro",
            "trans": "Turnaround", "transition": "Turnaround", "key change": "Key Change", "vamp": "Vamp",
            "refrain": "Refrain", "theme": "Theme", "main theme": "Theme", "head": "Head"}
# beats in one bar, counted the way you'd tap your foot (12/8 = 4 dotted-quarter beats)
METER_BEATS = {"4/4": 4, "2/4": 2, "3/4": 3, "5/4": 5, "6/4": 6, "7/4": 7, "12/8": 4, "6/8": 2, "9/8": 3,
               "3/8": 1, "5/8": 2, "7/8": 3, "2/2": 2, "1/4": 1}


class ParseError(ValueError):
    pass


@lru_cache(maxsize=1)
def catalog() -> dict:
    """id -> {title, artist, date, peak, text, spotify} for every annotated chart slot."""
    raw = json.loads(gzip.decompress(DATA.read_bytes()))
    for sid, e in raw.items():
        head = dict(re.findall(r"^# (\w+): (.*)$", e["text"], re.M))
        e["id"] = sid
        e["title"], e["artist"] = head.get("title", "").strip(), head.get("artist", "").strip()
    return raw


def songs() -> list[dict]:
    """One entry per distinct song (the same song can fill several chart slots), oldest chart date first."""
    seen, out = set(), []
    for e in sorted(catalog().values(), key=lambda e: (e.get("date") or "", e["id"])):
        k = (re.sub(r"\W+", "", e["title"].lower()), re.sub(r"\W+", "", e["artist"].lower()))
        if k in seen or not e["title"]:
            continue
        seen.add(k)
        out.append(e)
    return out


# ------------------------------------------------------------------ chords
def parse_chord(tok: str):
    """'G:maj/3' -> (root, quality, bass) with pitch classes; None root for N / &pause."""
    if tok in ("N", "&pause", "X"):
        return None, "maj", None
    m = re.match(r"^([A-G])([b#]*):([^/]*)(?:/(.+))?$", tok)
    if not m:
        raise ParseError(f"bad chord {tok!r}")
    root = (NOTE[m.group(1)] + m.group(2).count("#") - m.group(2).count("b")) % 12
    qual_s, bass_s = m.group(3), m.group(4)
    q = BASE.get(qual_s)
    if q is None:
        mm = re.match(r"^([a-z0-9]*)(?:\((.*)\))?$", qual_s)
        base, ext = (mm.group(1), mm.group(2) or "") if mm else ("maj", "")
        exts = set(ext.split(",")) if ext else set()
        q = BASE.get(base or "maj", "maj")
        if q == "maj" and "b7" in exts:
            q = "7"
        if q == "min" and "b7" in exts:
            q = "m7"
        if q == "maj" and "9" in exts:
            q = "add9"
        if q == "sus4" and "b7" in exts:
            q = "7sus"
        if q == "7" and "#9" in exts:
            q = "7#9"
        elif q == "7" and "b9" in exts:
            q = "7b9"
        if q == "m7" and "11" in exts:
            q = "m11"
        elif q == "m7" and "9" in exts:
            q = "m9"
        if q == "5" and "b7" in exts:
            q = "7"
    bass = None
    if bass_s:
        iv = INTERVAL.get(bass_s)
        bass = None if iv is None else (root + iv) % 12
        if bass == root:
            bass = None
    return root, q, bass


def _split_beats(total: int, slots: list[int]) -> list[int]:
    """Whole beats per chord, proportional to its slots, never zero (largest remainder)."""
    n = sum(slots)
    exact = [total * s / n for s in slots]
    out = [max(1, int(x)) for x in exact]
    while sum(out) < total:
        i = max(range(len(out)), key=lambda j: exact[j] - out[j])
        out[i] += 1
    while sum(out) > total and max(out) > 1:
        i = max(range(len(out)), key=lambda j: out[j] - exact[j])
        out[i] -= 1
    return out


def _bar(body: str, meter: str):
    """One bar's text -> (bar dict without t, beats). Returns chords [] for an unreadable '*' bar."""
    toks = body.split()
    m = re.match(r"^\((\d+/\d+)\)$", toks[0]) if toks else None
    bar_meter = meter
    if m:
        bar_meter = m.group(1)
        toks = toks[1:]
    beats = METER_BEATS.get(bar_meter) or max(1, int(bar_meter.split("/")[0]) // (3 if bar_meter.endswith("/8") else 1))
    marks = {"ts": bar_meter} if bar_meter != meter else {}
    chords, slots = [], []
    for t in toks:
        if t in (".", "*") and chords:
            slots[-1] += 1
            continue
        if t == "*":
            return {"chords": [], **({"marks": marks} if marks else {})}, beats
        r, q, b = parse_chord(t)
        if chords and (chords[-1]["root"], chords[-1]["quality"], chords[-1]["bass"]) == (r, q, b):
            slots[-1] += 1
            continue
        chords.append({"root": r, "quality": q, "bass": b})
        slots.append(1)
    for c, n in zip(chords, _split_beats(beats, slots)):
        c["beats"] = n
    bar = {"chords": chords}
    if marks:
        bar["marks"] = marks
    return bar, beats


def _mode(chords_in_key, tonic) -> str:
    maj = min_ = 0
    for c in chords_in_key:
        if c["root"] == tonic:
            if c["quality"] in ("min", "m7", "m6", "m9", "m11"):
                min_ += c["beats"]
            elif c["quality"] not in ("5",):
                maj += c["beats"]
    return "minor" if min_ > maj else "major"


# ------------------------------------------------------------------ whole song
def parse(entry: dict) -> dict:
    """A Billboard annotation -> chart dict (verified, bars timed to the annotated recording)."""
    text = entry["text"]
    meter, tonic = "4/4", None
    rows = []  # (time, label, function, bars, meter, tonic)
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            m = re.match(r"^# (\w+): (.*)$", line)
            if m and m.group(1) == "metre":
                meter = m.group(2).strip()
            elif m and m.group(1) == "tonic":
                t = m.group(2).strip()
                if t not in ("?", ""):
                    tonic = (NOTE[t[0]] + t[1:].count("#") - t[1:].count("b")) % 12
            continue
        ts, _, rest = line.partition("\t")
        t = float(ts)
        label = func = None
        lm = re.match(r"^([A-Z]'*|Z'*),\s*([^,|]+),\s*", rest)
        if lm:
            label, func = lm.group(1), lm.group(2).strip().lower()
            rest = rest[lm.end():]
        if "|" not in rest:
            rows.append((t, label, func, None, meter, tonic))
            continue
        a, b = rest.index("|"), rest.rindex("|")
        bodies = rest[a + 1:b].split("|")
        tail = rest[b + 1:]
        rep = re.search(r"\bx(\d+)\b", tail)
        bars = [_bar(x, meter) for x in bodies]
        if rep:
            bars = bars * int(rep.group(1))
        rows.append((t, label, func, bars, meter, tonic))
    if not rows:
        raise ParseError("empty annotation")
    if tonic is None:
        raise ParseError("no key given")

    lines, sections, out_bars = [], {}, 0
    cur_label, cur_key = "A", None
    first_key = None
    by_key: dict = {}
    for i, (t, label, func, bars, meter_i, tonic_i) in enumerate(rows):
        if label:
            cur_label = label.replace("'", "") if label != "Z" else "Z"
            if func and cur_label not in sections:
                sections[cur_label] = FUNCTION.get(func, func.title())
        if not bars:
            continue
        t_end = next((r[0] for r in rows[i + 1:]), t + sum(b[1] for b in bars) * 0.5)
        total_beats = sum(b[1] for b in bars)
        sec_per_beat = (t_end - t) / max(1, total_beats)
        steady = 0.2 <= sec_per_beat <= 2.0  # else a held chord / free time: keep it, but untimed
        pos = t
        timed = []
        for bar, beats in bars:
            b = json.loads(json.dumps(bar))
            b["t"] = round(pos, 3) if steady else None
            pos += beats * sec_per_beat
            timed.append(b)
            by_key.setdefault(tonic_i, []).extend(b["chords"])
        key_change = cur_key is not None and tonic_i != cur_key
        for j in range(0, len(timed), 4):
            ln = {"label": cur_label, "bars": timed[j:j + 4]}
            if key_change and j == 0:
                ln["key"] = {"tonic": tonic_i}
            lines.append(ln)
        cur_key = tonic_i
        first_key = first_key if first_key is not None else tonic_i
        out_bars += len(timed)
    if out_bars < 8:
        raise ParseError("too short")
    for ln in lines:  # modes need every chord of the key region, so they're filled in last
        if ln.get("key"):
            ln["key"]["mode"] = _mode(by_key[ln["key"]["tonic"]], ln["key"]["tonic"])
    key = {"tonic": first_key, "mode": _mode(by_key[first_key], first_key)}

    meters = [r[4] for r in rows if r[3]]
    main_meter = max(set(meters), key=meters.count)
    bpb = METER_BEATS.get(main_meter, 4)
    times = [b["t"] for ln in lines for b in ln["bars"] if b["t"] is not None]
    if len(times) < 8:
        raise ParseError("no steady tempo")
    tempo = 60.0 * bpb * (len(times) - 1) / max(1e-6, times[-1] - times[0]) if len(times) > 1 else 0
    end = next((r[0] for r in rows if r[3] is None and r[0] > times[-1]), times[-1])
    for lab in {ln["label"] for ln in lines}:
        sections.setdefault(lab, lab)
    return {
        "version": 1, "title": entry["title"], "artist": entry["artist"], "source_file": "",
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "key": key, "detected_key": None, "tempo": round(tempo, 1), "beats_per_bar": bpb,
        "meter": main_meter, "duration": round(end, 2), "sections": sections, "lines": lines,
        "notes": f"McGill Billboard reference chart #{entry['id']} (chart date {entry.get('date') or '?'}).",
        "verified": True, "reference": {"source": "billboard", "id": entry["id"]},
    }
