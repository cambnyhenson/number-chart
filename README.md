# Number Chart

Drop in an audio file, get a Nashville number chart. It detects the key, tempo, bar lines, chords,
slash basses, split bars, and repeated sections. Then you fix what it got wrong in an editor built
for that, and print it.

It runs on your own computer. There are no accounts and no cloud, and your songs never leave your machine.

## What it does

- **Upload** MP3, WAV, FLAC, OGG, M4A/AAC (M4A needs ffmpeg, see below)
- **Detects** key, tempo, downbeats, chords per beat (triads, 7, -7, maj7, sus, dim), slash chords
  from the bass register, and two-chord bars
- **Groups** bars into 4-bar lines and labels repeating phrases (A, B, C…). Rename them Verse,
  Chorus and so on, and every matching section updates.
- **Edit**: click any bar and type `4`, `5/7`, `2- 5`, `b7`, `1maj7`, or letters like `G/B`, `Em7`.
  Tab moves to the next bar.
- **Key**: fix a wrong key detection (letters stay, numbers change), or **transpose** (numbers
  stay, letters change)
- **Numbers / letters** toggle
- **Playback**: the current bar lights up as the song plays, and ▶ on any line jumps there.
  That's the fastest way to check a bar.
- **Chart view** collapses identical repeats (`x2`, `x4`) and adds the form. **Print / PDF** gives a clean page.
- Charts are saved as plain JSON in `library/`, so you can back up the folder or put it in Dropbox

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
