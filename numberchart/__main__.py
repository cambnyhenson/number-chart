"""Command line: python -m numberchart song.mp3 [--letters] [--json out.json]"""
import argparse
import json
import os
import sys

from .analyze import analyze
from .chart import make_chart, render_text


def main():
    p = argparse.ArgumentParser(description="Write a Nashville number chart from an audio file.")
    p.add_argument("audio")
    p.add_argument("--beats", type=int, default=4, help="beats per bar (default 4)")
    p.add_argument("--bpm", type=float, default=None, help="tempo hint if bars come out doubled/halved")
    p.add_argument("--letters", action="store_true", help="print letter chords instead of numbers")
    p.add_argument("--json", help="also write the chart JSON here")
    a = p.parse_args()

    log = lambda m: print(m, file=sys.stderr)
    res = analyze(a.audio, beats_per_bar=a.beats, bpm_hint=a.bpm, log=log)
    title = os.path.splitext(os.path.basename(a.audio))[0]
    chart = make_chart(res, title, os.path.basename(a.audio))
    print(render_text(chart, letters=a.letters))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(chart, f, indent=2)


if __name__ == "__main__":
    main()
