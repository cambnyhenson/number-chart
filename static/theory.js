// Mirror of numberchart/theory.py for rendering, parsing and transposing in the browser.
const SHARP = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"];
const FLAT  = ["C","Db","D","Eb","E","F","Gb","G","Ab","A","Bb","B"];
const FLAT_MAJOR_TONICS = new Set([5,10,3,8,1,6]);
const QUAL = {
  maj:  {num:"",     let:""},
  min:  {num:"-",    let:"m"},
  "7":  {num:"7",    let:"7"},
  m7:   {num:"-7",   let:"m7"},
  maj7: {num:"maj7", let:"maj7"},
  sus4: {num:"sus",  let:"sus4"},
  dim:  {num:"°",    let:"dim"},
};
const DEG = {0:"1",1:"b2",2:"2",3:"b3",4:"3",5:"4",6:"#4",7:"5",8:"b6",9:"6",10:"b7",11:"7"};
const DEG_SEMI = {1:0,2:2,3:4,4:5,5:7,6:9,7:11};
const LETTER_PC = {C:0,D:2,E:4,F:5,G:7,A:9,B:11};
const QUAL_IN = {"":"maj","-":"min","m":"min","7":"7","-7":"m7","m7":"m7","maj7":"maj7",
                 "sus":"sus4","sus4":"sus4","dim":"dim","°":"dim"};

const mod12 = n => ((n % 12) + 12) % 12;
const usesFlats = key => FLAT_MAJOR_TONICS.has(key.mode === "major" ? key.tonic : mod12(key.tonic + 3));
const noteName = (pc, flats) => (flats ? FLAT : SHARP)[mod12(pc)];
const keyName = key => noteName(key.tonic, usesFlats(key)) + (key.mode === "minor" ? "m" : "");

const MARK = {diamond: "◇", push: "^"};

// Plain chord text without marks.
function chordCore(ch, key, mode) {
  if (ch.root === null || ch.root === undefined) return mode === "letters" ? "N.C." : "N";
  const slash = ch.bass !== null && ch.bass !== undefined && ch.bass !== ch.root;
  if (mode === "letters") {
    const f = usesFlats(key);
    return noteName(ch.root, f) + QUAL[ch.quality].let + (slash ? "/" + noteName(ch.bass, f) : "");
  }
  return DEG[mod12(ch.root - key.tonic)] + QUAL[ch.quality].num +
         (slash ? "/" + DEG[mod12(ch.bass - key.tonic)] : "");
}

// Editable text: marks as prefixes (◇4, ^5).
function chordText(ch, key, mode) {
  return (MARK[ch.mark] || "") + chordCore(ch, key, mode);
}

const NUM_RE = /^([b#]?)([1-7])(maj7|-7|m7|sus4|sus|dim|°|-|m|7)?(?:\/([b#]?)([1-7]))?$/;
const LET_RE = /^([A-G])([#b]?)(maj7|m7|-7|sus4|sus|dim|°|m|-|7)?(?:\/([A-G])([#b]?))?$/;
const acc = a => a === "#" ? 1 : a === "b" ? -1 : 0;

// Parse one chord token ("4", "5/7", "2-", "b7", "G/B", "Em7", "N") into absolute pitch classes.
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
