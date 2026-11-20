# Number Chart

Drop in an audio file, get a Nashville number chart. It detects the key, tempo, bar lines, chords,
slash basses, split bars, and repeated sections. Then you fix what it got wrong in an editor built
for that, and print it.

It runs on your own computer. There are no accounts and no cloud, and your songs never leave your machine.

## What it does

**✦ Auto Chart.** Pick an MP3, WAV, FLAC, OGG or M4A (M4A needs ffmpeg). It detects the key, tempo,
downbeats, chords (triads, 7, -7, maj7, sus, dim), slash chords from the bass register, two-chord
bars, and repeating phrases. It names the sections itself (Intro / Verse / Chorus / Bridge / Outro);
those names are a guess, and you can rename them.

**Chart view (performance mode).** Tap Edit to change anything; otherwise the chart can't be edited by accident.
- Repeats collapse to `x2` / `x4`, with the form line at the bottom
- **Aa** menu: text size, 1 or 2 columns, underlined or boxed split bars, dark mode for the stage,
  transpose, and "follow audio", which auto-scrolls and highlights the bar that's playing
- Numbers / letters toggle, and a Key picker to fix a wrong key (letters stay, numbers change)

**Edit mode** has a number keypad:
- Tap a bar, then tap `4`. Tap `›` for the next bar. Typing a number replaces the bar; quality
  keys (`-`, `7`, `maj7`, `sus`, `°`) add to it, so tapping `6` then `-` gives `6-`.
- `/` for slash chords, `＋chord` for a split bar (`2- 5`), `◇` for a diamond (hit and hold),
  `^` for a push, `N` for no chord, `+bar` / `−bar`
- Switch to letters and the keypad shows C D E F G A B
- A hardware keyboard works too: type `5/7`, Enter for the next bar
- Tap a section name to rename every instance of it
- Tap a line's letter chip to copy the line or the whole section, paste, duplicate, insert, move to another section, delete, or play from there

**Rhythm notation.** Write the exact hits above any bar, drawn as real notation by
[VexFlow](https://www.vexflow.com) (MIT licensed, bundled, works offline). In Bar tools → Rhythm:
- Tap **Whole / Half / Qtr / 8th / 16th** to add notes. **Rest** and **Triplet** toggle the next note,
  and **Dot / Tie / Accent / Choke / Staccato** change the last one.
- **Presets**: quarters, hit on 1, 1 and 3, backbeat, push on the & of 4, Charleston, hits on 1 and &2,
  eighths, a triplet, and hold
- A beat counter turns red when the figure doesn't fill the bar
- Or type the code directly: `w h q 8 16`, `t` prefix for triplets, `.` dot, `r` rest, `~` tie
  (a `~` on the last note ties over the bar line, which is a push), `>` accent, `^` choke, `'` staccato.
  Example: `q q q 8 8>~`
- Figures scale with the text-size setting and follow dark mode

**Bar tools.** ⋯ on the keypad opens tools for the selected bar:
- **Chord types** beyond the keypad: 6, -6, 9, -9, maj9, add9, 11, 13, sus2, 7sus, +, ø, °7, 7b9, 7#9, 7alt.
  Extensions display raised (5¹³), and you can type them directly too (`5alt`, `2-9`, `G13`).
- **Repeats & endings**: ‖: start, :‖ end (x2/x3/x4), and 1st, 2nd and 3rd ending brackets
- **Hits**: fermata, stop, diamond, push
- **Odd bars**: 2/4, 3/4, 5/4, 6/8, 7/8
- **Dynamics**: pp through ff, crescendo and decrescendo hairpins
- **Cue text** over the bar ("Band out", "Drums only", "Big ending", or your own)
- **Copy / paste** a single bar
- **Key change** starting at that line. Chords keep their sound and numbers are counted in the new
  key from there on. Transpose moves every key change along with the chart.

**Sets.** Build a set list, reorder it, then **▶ Play set**. Swipe or tap ‹ › to move between songs.

**Sharing.** The chart ⋯ menu has **Share file**, which exports a `.nchart.json`. **Share set**, on a set's
page, sends the whole set list and every chart in it as one file. Bandmates load either with
**Import chart or set**. **Print / PDF** is in the chart menu too.

**Blank charts.** Write a chart from scratch with the keypad, with no audio needed.

**Install on your phone.** Open it in Chrome on your phone, then use ⋮ → **Add to Home screen**. It gets
its own icon and opens full screen.

Charts are saved as plain JSON in `library/`, so you can back up the folder or put it in Dropbox.

## Be realistic about accuracy

On clean, mainstream pop/country/rock you should get the bones right: key, most chords, the form.
You'll still fix bars. Known weak spots:

- **Extensions** (9ths, 13ths, add9) get simplified to the nearest triad or 7th
- **Slash chords** are detected but err on the side of not marking them. Passing bass walks won't show.
- **Pushes / anticipations** aren't marked. Chords are snapped to the beat.
- **Tempo doubling**: if every bar looks like two bars (or half), hit **Re-analyze** with a tempo hint
- **Modal / bluesy songs** sometimes get keyed a 4th or 5th off. Fix it with the Key dropdown, and
  every number updates.
- **Phrase grouping** assumes 4-bar phrases. Odd-length sections (a 2-bar turnaround, a 6-bar
  bridge) can shift the grid. Use the line tools (duplicate / insert / delete / + bar) to fix it.

## Install

You need **Python 3.10+**. **ffmpeg** is optional but recommended; it's needed for M4A/AAC files.

- Mac: `brew install python ffmpeg`
- Windows: install Python from python.org (tick "Add to PATH"), then `winget install ffmpeg`
- Linux: `sudo apt install python3 python3-venv ffmpeg`

Then clone and run:

```bash
git clone https://github.com/<you>/number-chart.git
cd number-chart
./run.sh          # Mac / Linux
run.bat           # Windows (double-click works)
```

The first run creates a virtual environment and installs dependencies (a couple of minutes).
Then open **http://localhost:8765**.

### Sharing with the band on your network

To let bandmates on the same Wi-Fi use your copy:

```bash
HOST=0.0.0.0 ./run.sh
```

Then they open `http://<your-computer's-IP>:8765`. There's no login, so only do this on a network you trust.

## Command line

```bash
python -m numberchart song.mp3              # print a number chart
python -m numberchart song.mp3 --letters    # letter chords
python -m numberchart song.mp3 --beats 3    # 3/4
python -m numberchart song.mp3 --bpm 72     # tempo hint
python -m numberchart song.mp3 --json out.json
```

## How it works

`numberchart/analyze.py`:

1. Harmonic/percussive split (so drums don't pollute harmony)
2. Beat tracking
3. Beat-synced chroma from C3 up (harmony) and a separate low-register chroma (bass)
4. Each beat is scored against chord templates, then Viterbi-smoothed so chords don't flicker
5. Downbeats: picks the bar phase where chord changes and low-end hits line up
6. Key: scores all 24 keys by how diatonic the detected chords are, plus a Krumhansl profile
7. Beats → bars, quantized to whole or half bars. A slash bass is marked when the bass register clearly disagrees with the root.

`numberchart/chart.py` chunks bars into 4-bar lines, choosing the offset that makes the most
phrases repeat, then clusters similar phrases into labeled sections.

Chords are stored as absolute pitches; numbers are computed from the key at display time. Numbers
are always relative to the major scale of the tonic (in A minor charted as `1-`, C is `b3`). If
you'd rather chart minor songs as `6-`, set the key to the relative major.

## Test

```bash
python tests/make_test_song.py test.wav   # synthesizes a song with a known chart
python -m numberchart test.wav            # should print the chart in the docstring
```

## Upgrade ideas

- **Demucs stem separation** before analysis: cleaner bass line, better slash chords and harmony
  (needs PyTorch, ~2 GB, much better with a GPU)
- A neural beat/downbeat tracker (e.g. Beat This) for tricky grooves
- Push/anticipation detection from onsets just ahead of a downbeat
- Setlists and a stage view (large type, auto-scroll with playback)
