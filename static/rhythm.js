// Rhythm figures drawn above a bar, Nashville style.
//
// A rhythm is a short code, one token per note:
//   w h q 8 16      whole, half, quarter, eighth, sixteenth
//   t prefix        triplet (t8 t8 t8 = a beat of eighth-note triplets, tq tq tq = half note's worth)
//   .               dotted            (q.)
//   r               rest              (qr, 8r)
//   ~               tie to the next note (a ~ on the last note ties into the next bar: a push)
//   >  ^  '         accent, choke/marcato, staccato
// Example:  "q q q 8 8>~"   = three quarters, then a pushed eighth tied over the bar line.
const RHY_LEN = {w: 4, h: 2, q: 1, "8": 0.5, "16": 0.25};
const RHY_RE = /^(t?)(w|h|q|8|16)(\.?)(r?)([~>^']*)$/;

function parseRhythm(code) {
  const toks = (code || "").trim().split(/\s+/).filter(Boolean);
  const notes = [];
  for (const tok of toks) {
    const m = tok.match(RHY_RE);
    if (!m) return {error: `Don't understand "${tok}"`};
    notes.push({trip: !!m[1], dur: m[2], dot: !!m[3], rest: !!m[4],
                tie: m[5].includes("~"), accent: m[5].includes(">"), choke: m[5].includes("^"), stacc: m[5].includes("'")});
  }
  return {notes};
}

const noteLen = n => RHY_LEN[n.dur] * (n.dot ? 1.5 : 1) * (n.trip ? 2 / 3 : 1);
const rhythmLength = notes => notes.reduce((a, n) => a + noteLen(n), 0);

// Quarter-note beats in a bar, honoring an odd-meter mark (6/8 = 3, 7/8 = 3.5).
function barQuarters(bar, beatsPerBar) {
  const ts = bar.marks?.ts;
  if (!ts) return beatsPerBar;
  const [n, d] = ts.split("/").map(Number);
  return n * 4 / d;
}

const _rhyCache = new Map();

// Returns an <svg> element (or null if the code is empty/invalid). Uses currentColor, so dark mode works.
function drawRhythm(code, quarters) {
  const parsed = parseRhythm(code);
  if (!code || parsed.error || !parsed.notes.length || !window.Vex) return null;
  const cacheKey = code + "|" + quarters;
  if (!_rhyCache.has(cacheKey)) _rhyCache.set(cacheKey, renderRhythmSVG(parsed.notes, quarters));
  const holder = document.createElement("div");
  holder.innerHTML = _rhyCache.get(cacheKey);
  return holder.firstElementChild;
}

function renderRhythmSVG(notes, quarters) {
  const VF = Vex.Flow;
  const div = document.createElement("div");
  const width = Math.round(18 * Math.max(quarters, rhythmLength(notes)) + 8 * notes.length + 16);
  const renderer = new VF.Renderer(div, VF.Renderer.Backends.SVG);
  renderer.resize(width + 20, 110);
  const ctx = renderer.getContext();
  ctx.setFillStyle("currentColor");
  ctx.setStrokeStyle("currentColor");

  const stave = new VF.Stave(0, 10, width + 10);
  stave.setConfigForLines([0, 1, 2, 3, 4].map(() => ({visible: false})));
  stave.setContext(ctx);

  const vfNotes = notes.map(n => {
    const sn = new VF.StaveNote({keys: ["b/4"], duration: n.dur + (n.dot ? "d" : "") + (n.rest ? "r" : ""),
                                 auto_stem: false, stem_direction: 1});
    sn.setStyle({fillStyle: "currentColor", strokeStyle: "currentColor"});
    if (n.dot) VF.Dot.buildAndAttach([sn], {all: true});
    if (!n.rest) {
      const below = VF.Modifier.Position.BELOW;
      if (n.accent) sn.addModifier(new VF.Articulation("a>").setPosition(below), 0);
      if (n.choke) sn.addModifier(new VF.Articulation("a^").setPosition(below), 0);
      if (n.stacc) sn.addModifier(new VF.Articulation("a.").setPosition(below), 0);
    }
    return sn;
  });

  // triplets: group consecutive triplet notes by a full beat-group (3 eighths = 1 beat, 3 quarters = 2 beats…)
  const tuplets = [];
  for (let i = 0; i < notes.length;) {
    if (!notes[i].trip) { i++; continue; }
    const group = [];
    let len = 0;
    const target = RHY_LEN[notes[i].dur] * 2;  // three triplet notes fill two of the plain value
    while (i < notes.length && notes[i].trip && len < target - 1e-9) { group.push(vfNotes[i]); len += noteLen(notes[i]); i++; }
    if (group.length > 1) tuplets.push(new VF.Tuplet(group, {num_notes: 3, notes_occupied: 2, bracketed: true}));
  }

  const total = rhythmLength(notes);
  const voice = new VF.Voice({num_beats: Math.max(1, Math.round(total * 4)), beat_value: 16}).setMode(VF.Voice.Mode.SOFT);
  voice.addTickables(vfNotes);
  const beams = VF.Beam.generateBeams(vfNotes, {groups: [new VF.Fraction(1, 4)], stem_direction: 1, beam_rests: false});
  new VF.Formatter().joinVoices([voice]).format([voice], width - 20);
  voice.draw(ctx, stave);
  beams.forEach(b => b.setStyle({fillStyle: "currentColor", strokeStyle: "currentColor"}).setContext(ctx).draw());
  tuplets.forEach(t => t.setContext(ctx).draw());

  notes.forEach((n, i) => {
    if (!n.tie) return;
    const next = vfNotes[i + 1];
    new VF.StaveTie({first_note: vfNotes[i], last_note: next || null,
                     first_indices: [0], last_indices: [0]}).setContext(ctx).draw();
  });

  const svg = div.querySelector("svg");
  // crop to the notes: stems go up from the middle line, ties/accents hang below
  const mid = stave.getYForLine(2);
  svg.setAttribute("viewBox", `0 ${mid - 41} ${width + 14} 58`);
  svg.removeAttribute("width"); svg.removeAttribute("height");
  svg.setAttribute("class", "rhythm-svg");
  svg.setAttribute("preserveAspectRatio", "xMinYMid meet");
  svg.style.cssText = "";
  return svg.outerHTML;
}
