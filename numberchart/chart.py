"""Bars -> chart lines with repeat detection, and plain-text rendering."""
from __future__ import annotations

import string
from datetime import datetime, timezone

from .theory import chord_number, chord_letter, key_name


def _bar_token(bar) -> str:
    return "|".join(f"{c['root']}:{c['quality']}/{c['bass']}" for c in bar["chords"])


def _similar(a, b) -> float:
    if not a or not b:
        return 0.0
    n = max(len(a), len(b))
    return sum(1 for x, y in zip(a, b) if x == y) / n


def _cluster(phrases, threshold=0.75):
    reps, labels = [], []
    for ph in phrases:
        toks = [_bar_token(b) for b in ph]
        for i, rep in enumerate(reps):
            if len(rep) == len(toks) and _similar(rep, toks) >= threshold:
                labels.append(i)
                break
        else:
            reps.append(toks)
            labels.append(len(reps) - 1)
    return labels


def _letter(i: int) -> str:
    letters = string.ascii_uppercase
    return letters[i] if i < 26 else letters[i // 26 - 1] + letters[i % 26]


def build_lines(bars, bars_per_line=4):
    """Chunk bars into lines, choosing the offset whose phrases repeat most exactly.

    Each full phrase is scored by how closely it matches its best twin elsewhere in the song;
    the offset with the highest average wins. A loose "3 of 4 bars alike" count is not enough:
    shifting the grid by two bars often still looks repetitive that way."""
    best = None
    for off in range(min(bars_per_line, max(1, len(bars)))):
        phrases = ([bars[:off]] if off else []) + \
                  [bars[i:i + bars_per_line] for i in range(off, len(bars), bars_per_line)]
        toks = [[_bar_token(b) for b in ph] for ph in phrases]
        full = [i for i, ph in enumerate(phrases) if len(ph) == bars_per_line]
        sims = []
        for i in full:
            others = [_similar(toks[i], toks[j]) for j in full if j != i]
            sims.append(max(others) if others else 0.0)
        labels = _cluster(phrases)
        score = (sum(sims) / len(sims) if sims else 0.0) * 10 - 0.25 * len(set(labels))
        if best is None or score > best[0] + 1e-9:
            best = (score, phrases, labels)
    _, phrases, labels = best

    # relabel in order of first appearance: A, B, C...
    order = {}
    for lab in labels:
        order.setdefault(lab, _letter(len(order)))
    return [{"label": order[lab], "bars": ph} for ph, lab in zip(phrases, labels)]


def guess_section_names(lines) -> dict:
    """Best guess at Intro / Verse / Chorus / Bridge / Outro from how phrases repeat.

    Chorus = the phrase that comes back in the most separate places; Verse = the earliest
    other phrase that recurs; Bridge = a one-time phrase after the first chorus.
    It's a guess -- rename in the app."""
    order, lines_per, runs = [], {}, {}
    prev = None
    for ln in lines:
        lab = ln["label"]
        if lab not in order:
            order.append(lab)
        lines_per[lab] = lines_per.get(lab, 0) + 1
        if lab != prev:
            runs[lab] = runs.get(lab, 0) + 1
        prev = lab
    names = {lab: lab for lab in order}
    if len(lines) < 3:
        return names
    used = set()
    first, last = lines[0]["label"], lines[-1]["label"]
    if runs[first] == 1:
        names[first] = "Intro"
        used.add(first)
    if runs[last] == 1 and last != first:
        names[last] = "Outro"
        used.add(last)
    rest = [lab for lab in order if lab not in used]
    if not rest:
        return names
    chorus = max(rest, key=lambda l: (runs[l], lines_per[l], order.index(l)))
    if runs[chorus] < 2:
        return names
    names[chorus] = "Chorus"
    verse = next((l for l in rest if l != chorus and runs[l] >= 2), None)
    if verse:
        names[verse] = "Verse"
    first_chorus = next(i for i, ln in enumerate(lines) if ln["label"] == chorus)
    for lab in rest:
        if lab in (chorus, verse) or runs[lab] != 1:
            continue
        idx = next(i for i, ln in enumerate(lines) if ln["label"] == lab)
        if idx > first_chorus and "Bridge" not in names.values():
            names[lab] = "Bridge"
    return names


def _split_key_changes(lines):
    """A key change starts its own line, and the line carries the new key."""
    out = []
    for ln in lines:
        cur = {"label": ln["label"], "bars": []}
        for b in ln["bars"]:
            k = b.pop("key", None)
            if k is not None:
                if cur["bars"]:
                    out.append(cur)
                    cur = {"label": ln["label"], "bars": []}
                cur["key"] = k
            cur["bars"].append(b)
        if cur["bars"]:
            out.append(cur)
    return out


def make_chart(analysis: dict, title: str, source_file: str = "") -> dict:
    lines = _split_key_changes(build_lines(analysis["bars"]))
    return {
        "version": 1,
        "title": title,
        "artist": "",
        "source_file": source_file,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "key": analysis["key"],
        "detected_key": analysis["key"],
        "tempo": analysis["tempo"],
        "beats_per_bar": analysis["beats_per_bar"],
        "meter": analysis.get("meter") or f"{analysis['beats_per_bar']}/4",
        "duration": analysis["duration"],
        "sections": guess_section_names(lines),  # phrase label -> display name
        "lines": lines,
        "notes": "",
    }


def blank_chart(title: str, key: dict, beats_per_bar: int = 4, tempo: float = 0) -> dict:
    empty = lambda: {"t": None, "chords": []}
    return {
        "version": 1, "title": title, "artist": "", "source_file": "",
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "key": key, "detected_key": None, "tempo": tempo, "beats_per_bar": beats_per_bar,
        "duration": 0, "sections": {"A": "Intro", "B": "Verse", "C": "Chorus"},
        "lines": [{"label": lab, "bars": [empty() for _ in range(4)]} for lab in ("A", "B", "C")],
        "notes": "",
    }


def render_text(chart: dict, letters: bool = False) -> str:
    fmt = chord_letter if letters else chord_number

    def bar_str(bar, key):
        parts = [fmt(c, key) for c in bar["chords"]]
        core = "·" if not parts else parts[0] if len(parts) == 1 else "(" + " ".join(parts) + ")"
        m = bar.get("marks") or {}
        if m.get("ts"):
            core = f"[{m['ts']}]" + core
        if m.get("ending"):
            core = f"{m['ending']}." + core
        if m.get("repStart"):
            core = "|:" + core
        if m.get("repEnd"):
            core += ":|" + (f"x{m['repEnd']}" if m["repEnd"] > 2 else "")
        if m.get("fermata"):
            core += "(ferm)"
        if m.get("stop"):
            core += "(stop)"
        if m.get("dyn"):
            core += f"({m['dyn']})"
        if m.get("text"):
            core += f' "{m["text"]}"'
        if m.get("rhythm"):
            core += " {" + m["rhythm"] + "}"
        return core

    key = chart["key"]
    out = [chart["title"],
           f"Key: {key_name(key)}   Tempo: {round(chart['tempo'])}   "
           f"{chart.get('meter') or str(chart['beats_per_bar']) + '/4'}", ""]
    lines = chart["lines"]
    i = 0
    prev_label = None
    form = []
    while i < len(lines):
        ln = lines[i]
        if ln.get("key"):
            key = ln["key"]
            out.append(f"-> Key of {key_name(key)}")
        sig = [bar_str(b, key) for b in ln["bars"]]
        text = "  ".join(f"{s:<8}" for s in sig).rstrip()
        reps = 1
        while i + reps < len(lines) and lines[i + reps]["label"] == ln["label"] and \
                not lines[i + reps].get("key") and \
                [bar_str(b, key) for b in lines[i + reps]["bars"]] == sig:
            reps += 1
        name = chart["sections"].get(ln["label"], ln["label"])
        if ln["label"] != prev_label:
            out.append(f"[{name}]")
            form.append(name)
        out.append(text + (f"   x{reps}" if reps > 1 else ""))
        prev_label = ln["label"]
        i += reps
    out += ["", "Form: " + " ".join(form)]
    return "\n".join(out)
