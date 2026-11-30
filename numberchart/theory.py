"""Music theory helpers: chord vocabulary, key spelling, Nashville numbers.

Chords are stored as absolute pitch classes (0=C ... 11=B) so a chart can be
re-keyed or transposed without losing anything. Numbers are computed at render
time relative to the chart's key, always against the major scale of the tonic
(so in A minor charted as 1-, C is b3 and G is b7 -- standard Nashville practice).
"""

SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Major-key tonics that are spelled with flats.
FLAT_MAJOR_TONICS = {5, 10, 3, 8, 1, 6}  # F Bb Eb Ab Db Gb

# quality -> (intervals, number suffix, letter suffix, detection prior or None)
# Qualities with a prior are what Auto Chart listens for; the rest are for hand entry.
QUALITIES = {
    "maj":   ([0, 4, 7],          "",      "",       1.00),
    "min":   ([0, 3, 7],          "-",     "m",      1.00),
    "7":     ([0, 4, 7, 10],      "7",     "7",      0.55),
    "m7":    ([0, 3, 7, 10],      "-7",    "m7",     0.45),
    "maj7":  ([0, 4, 7, 11],      "maj7",  "maj7",   0.35),
    "sus4":  ([0, 5, 7],          "sus",   "sus4",   0.30),
    "dim":   ([0, 3, 6],          "°",     "dim",    0.20),
    "sus2":  ([0, 2, 7],          "sus2",  "sus2",   None),
    "aug":   ([0, 4, 8],          "+",     "+",      None),
    "6":     ([0, 4, 7, 9],       "6",     "6",      None),
    "m6":    ([0, 3, 7, 9],       "-6",    "m6",     None),
    "add9":  ([0, 2, 4, 7],       "add9",  "add9",   None),
    "9":     ([0, 4, 7, 10, 2],   "9",     "9",      None),
    "m9":    ([0, 3, 7, 10, 2],   "-9",    "m9",     None),
    "maj9":  ([0, 4, 7, 11, 2],   "maj9",  "maj9",   None),
    "11":    ([0, 4, 7, 10, 5],   "11",    "11",     None),
    "m11":   ([0, 3, 7, 10, 5],   "-11",   "m11",    None),
    "13":    ([0, 4, 7, 10, 9],   "13",    "13",     None),
    "7sus":  ([0, 5, 7, 10],      "7sus",  "7sus4",  None),
    "m7b5":  ([0, 3, 6, 10],      "ø",     "m7b5",   None),
    "dim7":  ([0, 3, 6, 9],       "°7",    "dim7",   None),
    "7b9":   ([0, 4, 7, 10, 1],   "7b9",   "7b9",    None),
    "7#9":   ([0, 4, 7, 10, 3],   "7#9",   "7#9",    None),
    "alt":   ([0, 4, 10, 1, 3],   "7alt",  "7alt",   None),
    "5":     ([0, 7],             "5",     "5",      None),   # power chord / no 3rd
}
QUALITY_LIST = [q for q, v in QUALITIES.items() if v[3] is not None]  # detection vocabulary

DEGREE = {0: "1", 1: "b2", 2: "2", 3: "b3", 4: "3", 5: "4",
          6: "#4", 7: "5", 8: "b6", 9: "6", 10: "b7", 11: "7"}

# Diatonic chords of a major key: interval from tonic -> allowed qualities
DIATONIC_MAJOR = {
    0: {"maj", "maj7", "sus4"}, 2: {"min", "m7"}, 4: {"min", "m7"},
    5: {"maj", "maj7"}, 7: {"maj", "7", "sus4"}, 9: {"min", "m7"},
    11: {"dim"},
}


def key_uses_flats(tonic: int, mode: str) -> bool:
    major_tonic = tonic if mode == "major" else (tonic + 3) % 12
    return major_tonic in FLAT_MAJOR_TONICS


def note_name(pc: int, flats: bool) -> str:
    return (FLAT_NAMES if flats else SHARP_NAMES)[pc % 12]


def key_name(key: dict) -> str:
    flats = key_uses_flats(key["tonic"], key["mode"])
    return note_name(key["tonic"], flats) + ("m" if key["mode"] == "minor" else "")


MARK_PREFIX = {"diamond": "◇", "push": "^"}  # diamond = whole-note hit/hold, push = anticipation


def chord_number(ch: dict, key: dict) -> str:
    if ch.get("root") is None:
        return "N"
    t = key["tonic"]
    suffix = QUALITIES[ch["quality"]][1]
    if suffix[:1] == "1":  # 11 / 13: keep "5(13)" from reading as "513"
        suffix = f"({suffix})"
    s = DEGREE[(ch["root"] - t) % 12] + suffix
    if ch.get("bass") is not None and ch["bass"] != ch["root"]:
        s += "/" + DEGREE[(ch["bass"] - t) % 12]
    return MARK_PREFIX.get(ch.get("mark"), "") + s


def chord_letter(ch: dict, key: dict) -> str:
    if ch.get("root") is None:
        return "N.C."
    flats = key_uses_flats(key["tonic"], key["mode"])
    s = note_name(ch["root"], flats) + QUALITIES[ch["quality"]][2]
    if ch.get("bass") is not None and ch["bass"] != ch["root"]:
        s += "/" + note_name(ch["bass"], flats)
    return MARK_PREFIX.get(ch.get("mark"), "") + s


def chord_tones(root: int, quality: str) -> set:
    return {(root + i) % 12 for i in QUALITIES[quality][0]}
