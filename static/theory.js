// Mirror of numberchart/theory.py for rendering, parsing and transposing in the browser.
const SHARP = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"];
const FLAT  = ["C","Db","D","Eb","E","F","Gb","G","Ab","A","Bb","B"];
const FLAT_MAJOR_TONICS = new Set([5,10,3,8,1,6]);

// quality -> number suffix, letter suffix, accepted spellings when typing
const QUAL = {
  maj:  {num: "",     let: "",      in: [""]},
  min:  {num: "-",    let: "m",     in: ["-", "m", "min"]},
  "7":  {num: "7",    let: "7",     in: ["7"]},
  m7:   {num: "-7",   let: "m7",    in: ["-7", "m7", "min7"]},
  maj7: {num: "maj7", let: "maj7",  in: ["maj7", "Δ", "Δ7", "M7"]},
  sus4: {num: "sus",  let: "sus4",  in: ["sus", "sus4"]},
  dim:  {num: "°",    let: "dim",   in: ["°", "dim", "o"]},
  sus2: {num: "sus2", let: "sus2",  in: ["sus2", "2"]},
  aug:  {num: "+",    let: "+",     in: ["+", "aug"]},
  "6":  {num: "6",    let: "6",     in: ["6"]},
  m6:   {num: "-6",   let: "m6",    in: ["-6", "m6"]},
  add9: {num: "add9", let: "add9",  in: ["add9", "add2"]},
  "9":  {num: "9",    let: "9",     in: ["9"]},
  m9:   {num: "-9",   let: "m9",    in: ["-9", "m9"]},
  maj9: {num: "maj9", let: "maj9",  in: ["maj9", "Δ9"]},
  "11": {num: "11",   let: "11",    in: ["11"]},
  m11:  {num: "-11",  let: "m11",   in: ["-11", "m11"]},
  "13": {num: "13",   let: "13",    in: ["13"]},
  "7sus": {num: "7sus", let: "7sus4", in: ["7sus", "7sus4"]},
  m7b5: {num: "ø",    let: "m7b5",  in: ["ø", "-7b5", "m7b5", "ø7"]},
  dim7: {num: "°7",   let: "dim7",  in: ["°7", "dim7", "o7"]},
  "7b9": {num: "7b9", let: "7b9",   in: ["7b9"]},
  "7#9": {num: "7#9", let: "7#9",   in: ["7#9"]},
  alt:  {num: "7alt", let: "7alt",  in: ["7alt", "alt"]},
};
// Extra chord types offered in the Bar tools sheet (the keypad has the common ones).
const EXTRA_QUALS = ["6", "-6", "9", "-9", "maj9", "add9", "11", "13", "sus2", "7sus", "+", "ø", "°7", "7b9", "7#9", "7alt"];

const QUAL_IN = {};
for (const [q, v] of Object.entries(QUAL)) for (const s of v.in) QUAL_IN[s] = q;
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const QALT = Object.keys(QUAL_IN).filter(Boolean).sort((a, b) => b.length - a.length).map(esc).join("|");

const DEG = {0:"1",1:"b2",2:"2",3:"b3",4:"3",5:"4",6:"#4",7:"5",8:"b6",9:"6",10:"b7",11:"7"};
const DEG_SEMI = {1:0,2:2,3:4,4:5,5:7,6:9,7:11};
const LETTER_PC = {C:0,D:2,E:4,F:5,G:7,A:9,B:11};

const mod12 = n => ((n % 12) + 12) % 12;
const usesFlats = key => FLAT_MAJOR_TONICS.has(key.mode === "major" ? key.tonic : mod12(key.tonic + 3));
const noteName = (pc, flats) => (flats ? FLAT : SHARP)[mod12(pc)];
const keyName = key => noteName(key.tonic, usesFlats(key)) + (key.mode === "minor" ? "m" : "");

const MARK = {diamond: "◇", push: "^"};

// Plain chord text without marks.
function chordCore(ch, key, mode) {
  if (ch.root === null || ch.root === undefined) return mode === "letters" ? "N.C." : "N";
  const q = QUAL[ch.quality] || QUAL.maj;
  const slash = ch.bass !== null && ch.bass !== undefined && ch.bass !== ch.root;
  if (mode === "letters") {
    const f = usesFlats(key);
    return noteName(ch.root, f) + q.let + (slash ? "/" + noteName(ch.bass, f) : "");
  }
  return DEG[mod12(ch.root - key.tonic)] + q.num + (slash ? "/" + DEG[mod12(ch.bass - key.tonic)] : "");
}

// Pieces for display: root, inline quality (-, °, +, ø), raised extension (7, 13, maj7, sus…), bass.
function chordParts(ch, key, mode) {
  if (ch.root === null || ch.root === undefined) return {root: mode === "letters" ? "N.C." : "N", inl: "", sup: "", bass: ""};
  const q = (QUAL[ch.quality] || QUAL.maj)[mode === "letters" ? "let" : "num"];
  const f = usesFlats(key);
  const name = pc => mode === "letters" ? noteName(pc, f) : DEG[mod12(pc - key.tonic)];
  const m = q.match(/^([-°+ø]|m(?!aj))?(.*)$/);
  const slash = ch.bass !== null && ch.bass !== undefined && ch.bass !== ch.root;
  return {root: name(ch.root), inl: m[1] || "", sup: m[2] || "", bass: slash ? "/" + name(ch.bass) : ""};
}

// Editable text: marks as prefixes (◇4, ^5).
function chordText(ch, key, mode) {
  return (MARK[ch.mark] || "") + chordCore(ch, key, mode);
}

const NUM_RE = new RegExp(`^([b#]?)([1-7])(${QALT})?(?:\\/([b#]?)([1-7]))?$`);
const LET_RE = new RegExp(`^([A-G])([#b]?)(${QALT})?(?:\\/([A-G])([#b]?))?$`);
const acc = a => a === "#" ? 1 : a === "b" ? -1 : 0;

// Parse one chord token ("4", "5/7", "2-", "b7", "1maj7", "5alt", "G/B", "Em7", "N") into absolute pitch classes.
function parseChord(tok, key) {
  let mark = null;
  if (/^[◇<]/.test(tok)) { mark = "diamond"; tok = tok.replace(/^[◇<]/, "").replace(/>$/, ""); }
  else if (/^[\^>]/.test(tok)) { mark = "push"; tok = tok.slice(1); }
  if (/^(n|nc|n\.c\.)$/i.test(tok)) return {root: null, quality: "maj", bass: null, mark: null};
  let m = tok.match(NUM_RE);
  if (m) {
    const root = mod12(key.tonic + DEG_SEMI[m[2]] + acc(m[1]));
    const bass = m[5] ? mod12(key.tonic + DEG_SEMI[m[5]] + acc(m[4])) : null;
    return {root, quality: QUAL_IN[m[3] || ""], bass, mark};
  }
  m = tok.match(LET_RE);
  if (m) {
    const root = mod12(LETTER_PC[m[1]] + acc(m[2]));
    const bass = m[4] ? mod12(LETTER_PC[m[4]] + acc(m[5])) : null;
    return {root, quality: QUAL_IN[m[3] || ""], bass, mark};
  }
  return null;
}

// Parse a whole bar ("2- 5") -> chords with beats split evenly. Returns null on error.
function parseBar(text, key, beatsPerBar) {
  const toks = text.trim().split(/\s+/).filter(Boolean);
  if (!toks.length) return [];
  const chords = toks.map(t => parseChord(t, key));
  if (chords.some(c => c === null)) return null;
  const base = Math.floor(beatsPerBar / chords.length);
  let extra = beatsPerBar - base * chords.length;
  return chords.map(c => ({...c, beats: Math.max(1, base + (extra-- > 0 ? 1 : 0))}));
}
