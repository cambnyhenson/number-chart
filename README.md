# Number Chart

Drop in an audio file, get a Nashville number chart. It detects the key, tempo, bar lines, chords,
slash basses, split bars, and repeated sections. Then you fix what it got wrong in an editor built
for that, and print it.

It runs on your own computer. There are no accounts and no cloud, and your songs never leave your machine.

## What it does

**✦ Auto Chart.** Pick an MP3, WAV, FLAC, OGG or M4A file, or paste a link (below). It detects the key, tempo,
downbeats, chords (triads, 7, -7, maj7, sus, dim), slash chords from the bass register, two-chord
bars, and repeating phrases. It names the sections itself (Intro / Verse / Chorus / Bridge / Outro);
those names are a guess, and you can rename them.

**✦ Auto Chart from links and playlists.** Paste into the *Link or playlist* box:
- a YouTube, YouTube Music, SoundCloud, Bandcamp or Vimeo link, or a playlist or album from any of those
- a **Spotify** playlist, album or track. Spotify audio is locked, so the app reads the track list and
  finds each song's official audio on YouTube. This is best effort; if Spotify changes its page, paste the list instead.
- a **list of songs**, one per line (`Artist - Title`; numbering and bullets are fine), the way an MD emails a set

The songs download and chart one at a time in the background. Watch them in the **Imports** tab, where each
finished song is tappable. A playlist becomes a **set in playlist order**. Songs already in your library
aren't downloaded again. Failed songs show the reason and have a **Retry** button. If you close the app
mid-playlist, it picks back up next launch. Downloads are spaced a few seconds apart so YouTube doesn't flag you.

Things to know:
- **Downloading from YouTube is against YouTube's Terms of Service.** It's on you to decide if that's okay
  for your situation.
- YouTube keeps changing things to block downloaders. The run script updates yt-dlp (the downloader) every launch,
  which fixes most breakages. If imports suddenly fail with "blocked", restart the app.
- If YouTube says **"Sign in to confirm you're not a bot"**, or a song is age-restricted, start the app with your
  browser's YouTube login: `NUMBERCHART_COOKIES_FROM=chrome ./run.sh` (or `firefox`, `safari`, `edge`).
  On Windows, run `set NUMBERCHART_COOKIES_FROM=chrome` first, then `run.bat`.
- Anything over 20 minutes is skipped as "probably not a single song". Change that with `NUMBERCHART_MAX_MINUTES`.
- Studio uploads chart better than live videos. Song-list searches ask for "official audio" for that reason.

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

## AI models engine and training

Number Chart has two charting engines:

- **AI models** (the default in the Mac app): [Beat This](https://github.com/CPJKU/beat_this) finds the
  beats and every downbeat, so odd 2/4 bars are detected rather than shifting the grid.
  [BTC](https://github.com/jayg996/BTC-ISMIR19) recognizes 170 chord types, and
  [Demucs](https://github.com/adefossez/demucs) can isolate the bass for cleaner slash chords
  (optional, slower). The weights (about 200 MB) download on first launch.
- **Classic**: the original template matcher. It's used automatically if the models aren't available.

**Training.** Fix a chart until every bar is right, then in its ⋯ menu tap **Mark as verified**. In the
**Training** tab, **Learn from my verified charts** fits three things from your verified songs: your progressions (in
Nashville numbers, so every key teaches the same lesson), corrections for chord types the models over-
or under-call on your music, and the decoder's settings. With 5 or more songs, it reports accuracy before and
after on songs held out of training, so the numbers are honest. Unverified AI charts get a **Re-chart with what it
learned** option, which takes seconds because the models' output is cached per song in `features.npz`.

**Key changes and 12/8.** The AI engine marks key changes (a new line in the new key, numbered in that key) and
tells straight time from 12/8 and 6/8 feel, including when the beat tracker counts eighth notes. Key changes are
judged bar by bar against every key, with a cost for changing that's lower for the usual moves (in the Billboard
songs: up a half step 39%, up a whole step 25%, up a 4th or 5th only 5%). A detour to the 4 or 5 that comes back
home is treated as a bridge leaning there, not a key change.

**Reference songs.** In the Training tab, **Add 25 / 100 / all** pulls in expert charts from the
[McGill Billboard](https://ddmal.music.mcgill.ca/research/The_McGill_Billboard_Project_(Chord_Analysis_Dataset)/)
set (about 740 Hot 100 songs, 1958–1991, CC0; bundled in `numberchart/data`). For each one the app finds a YouTube
upload whose length matches the charted recording, runs the models, and searches offsets and speeds (±30 s, ±5%)
for the best fit of chart to audio. If the model's chords and the chart's don't line up (a re-recording, a
live take, another edit), the song is skipped. It keeps only the chart and the features (about 0.3 MB a song,
in `reference/` next to `library/`); the audio is deleted. Songs with key changes or odd meters go first. When
you train, your own verified charts count for at least half, and the held-out score is on your songs once you
have 5. Your imports always run first; reference songs wait.

From the command line: `python tests/make_dataset.py /tmp/ds 10` builds a synthetic verified library to try it on,
and `python tests/render_chart.py 0399 out.wav 2.5 1.02` renders a Billboard chart (here Elvis, "One Night")
to synthetic audio, shifted and sped up, to test alignment.

Licenses: Beat This (MIT, code and weights), Demucs (MIT code; pretrained weights may carry research-only
terms), BTC (MIT code, vendored in `numberchart/vendor/btc`; its weights are shared for non-commercial use).
All fine for personal use; check the weights' terms before selling anything built on them.

## Mac app (recommended on a Mac)

Double-click **Build Number Chart.command** in this folder (or run `bash macos/build_dmg.sh`). In
about 5 minutes you get `dist/Number Chart.dmg`. Open it and drag Number Chart to Applications. The
app carries its own Python, ffmpeg and Deno; nothing else needs installing. It's built for the Mac it's
built on (Apple Silicon or Intel). Each friend should build their own, or the first launch from
someone else's DMG needs right-click → Open, because it isn't Apple-notarized.

The app lives in the **menu bar** (a **145** icon) and opens Number Chart in your browser. The menu
has *Open*, *Connect an iPad…*, the iPad address, *Show Charts in Finder* and *Quit*. Charts are kept in
`~/Library/Application Support/Number Chart/library`. yt-dlp updates itself at each launch.

**iPad:** open *Connect an iPad…*, scan the QR code with the iPad's camera, then in Safari use
Share → **Add to Home Screen**. The iPad uses your Mac over Wi-Fi, so it works while the Mac is awake,
running Number Chart, and on the same network. Anyone on that Wi-Fi can open it, so stick to networks you trust.

### Use it from anywhere (Tailscale)

Install [Tailscale](https://tailscale.com) (free for personal use) on the Mac and the iPad, signed in to the same
account. Then choose **Turn On Remote Access…** in the menu-bar icon, or the button on the *Use on iPad* page. The
first time, Tailscale asks you to approve HTTPS for your account. You get a private address like
`https://your-mac.your-tailnet.ts.net` that works on any Wi-Fi or cellular connection. Only devices signed in to
your Tailscale account can open it, and nothing is exposed to the public internet. The Mac still does the
charting, so it has to be awake with Number Chart running: turn on *Prevent automatic sleeping* and *Wake for network
access* in System Settings → Energy, and add Number Chart to Login Items.

## Install

You need **Python 3.10+**, and that's it. ffmpeg and Deno (which the YouTube downloader needs) are
installed automatically inside the app's own environment.

- Mac: `brew install python` (or the installer from python.org)
- Windows: install Python from python.org (tick "Add to PATH")
- Linux: `sudo apt install python3 python3-venv`

Then clone and run:

```bash
git clone https://github.com/<you>/number-chart.git
cd number-chart
./run.sh          # Mac / Linux
run.bat           # Windows (double-click works)
```

The first run creates a virtual environment and installs dependencies (a few minutes; Deno alone is ~100 MB).
Every launch after that checks for updates, which takes a few seconds.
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
