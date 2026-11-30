// Number Chart — phone-first UI
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e[k] = v;
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false)
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}

// ---------------- state ----------------
const PREF_DEFAULTS = {mode: "numbers", fs: 28, cols: "1", split: "underline", dark: "off", follow: "on"};
const prefs = Object.assign({}, PREF_DEFAULTS, JSON.parse(localStorage.getItem("nc-prefs") || "{}"));
const savePrefs = () => localStorage.setItem("nc-prefs", JSON.stringify(prefs));

const S = {
  charts: [], sets: [], tab: "charts",
  chart: null, id: null, editing: false,
  sel: null, buf: "", fresh: true,
  clip: null, set: null, setIdx: 0, playing: null,
};
const player = $("#player");
const SECTION_PRESETS = ["Intro", "Verse", "Pre-Chorus", "Chorus", "Bridge", "Solo", "Instrumental",
                         "Turnaround", "Interlude", "Tag", "Outro", "Ending"];

// ---------------- api ----------------
async function api(path, opts = {}) {
  if (opts.json !== undefined) {
    opts.body = JSON.stringify(opts.json);
    opts.headers = {"Content-Type": "application/json"};
    delete opts.json;
  }
  const r = await fetch(path, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

let saveTimer = null;
function save() {
  $("#saveState").textContent = "Saving…";
  clearTimeout(saveTimer);
  const id = S.id, chart = S.chart;
  saveTimer = setTimeout(async () => {
    try {
      const body = {...chart}; delete body.id; delete body.has_audio;
      await api(`/api/charts/${id}`, {method: "PUT", json: body});
      $("#saveState").textContent = "Saved";
    } catch (e) { $("#saveState").textContent = "Save failed"; toast(e.message); }
  }, 450);
}
const saveSets = () => api("/api/sets", {method: "PUT", json: S.sets}).catch(e => toast(e.message));

function toast(msg) {
  const t = h("div", {class: "toast", text: msg});
  document.body.append(t);
  setTimeout(() => t.classList.add("show"), 10);
  setTimeout(() => { t.classList.remove("show"); setTimeout(() => t.remove(), 300); }, 2600);
}

// ---------------- routing ----------------
function go(hash) { if (location.hash !== hash) location.hash = hash; else route(); }
window.onhashchange = route;

async function route() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  player.pause();
  S.editing = false; S.sel = null;
  if (parts[0] === "chart" && parts[1]) {
    S.set = null;
    return openChart(parts[1]);
  }
  if (parts[0] === "set" && parts[1]) {
    [S.sets, S.charts] = await Promise.all([api("/api/sets"), api("/api/charts")]);
    S.set = S.sets.find(s => s.id === parts[1]) || null;
    if (!S.set) return go("#/");
    if (parts[2] !== undefined) {
      S.setIdx = Math.max(0, Math.min(+parts[2], S.set.charts.length - 1));
      return openChart(S.set.charts[S.setIdx]);
    }
    return showSet();
  }
  S.set = null;
  showLibrary();
}

function show(id) { $$(".screen").forEach(s => s.hidden = s.id !== id); window.scrollTo(0, 0); }

$$("[data-back]").forEach(b => b.onclick = () => {
  if ($("#chartScreen").hidden === false && S.set) go(`#/set/${S.set.id}`);
  else if ($("#setScreen").hidden === false) { S.tab = "sets"; go("#/"); }
  else go("#/");
});

// ---------------- library ----------------
async function showLibrary() {
  show("libScreen");
  [S.charts, S.sets] = await Promise.all([api("/api/charts"), api("/api/sets")]);
  $$(".tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === S.tab));
  $("#chartsTab").hidden = S.tab !== "charts";
  $("#setsTab").hidden = S.tab !== "sets";
  $("#importsTab").hidden = S.tab !== "imports";
  $("#trainingTab").hidden = S.tab !== "training";
  if (S.tab === "training") renderTraining();
  renderChartList(); renderSetList();
  pollImports();
  api("/api/version").then(v => {
    const ver = v.version ? `Version ${v.version.slice(0, 7)}${v.date ? " · " + v.date.slice(0, 10) : ""}` : "Development version";
    const upd = v.status === "ready" ? " · Update ready: choose Restart to Update in the Mac's menu bar"
      : v.status === "needs_rebuild" ? " · A new version needs a rebuild" : "";
    $("#verLine").textContent = ver + upd;
  }).catch(() => {});
}
$$(".tabs button").forEach(b => b.onclick = () => { S.tab = b.dataset.tab; showLibrary(); });
$("#search").oninput = renderChartList;

function renderChartList() {
  const q = $("#search").value.trim().toLowerCase();
  const ul = $("#chartList"); ul.innerHTML = "";
  const list = S.charts.filter(c => !q || (c.title + " " + c.artist).toLowerCase().includes(q));
  if (!list.length) ul.append(h("li", {class: "empty-li"},
    S.charts.length ? "No matches" : "No charts yet. Tap ✦ Auto Chart and pick a song."));
  for (const c of list) ul.append(h("li", {onclick: () => go(`#/chart/${c.id}`)},
    h("div", {class: "li-main"}, h("div", {class: "li-t"}, c.title, c.verified ? h("span", {class: "vbadge", title: "Verified"}, "✓") : null),
      h("div", {class: "li-s", text: c.artist || ""})),
    h("div", {class: "li-key", text: keyName(c.key)})));
}

function renderSetList() {
  const ul = $("#setList"); ul.innerHTML = "";
  if (!S.sets.length) ul.append(h("li", {class: "empty-li"}, "No sets yet. Make one for your next gig."));
  for (const s of S.sets) ul.append(h("li", {onclick: () => go(`#/set/${s.id}`)},
    h("div", {class: "li-main"}, h("div", {class: "li-t", text: s.name})),
    h("div", {class: "li-key", text: `${s.charts.length} song${s.charts.length === 1 ? "" : "s"}`})));
}

$("#newSetBtn").onclick = async () => {
  const name = prompt("Set name", "Set " + (S.sets.length + 1));
  if (!name) return;
  const s = {id: "set" + Date.now().toString(36), name, charts: []};
  S.sets.push(s); await saveSets(); go(`#/set/${s.id}`);
};

// ---------------- set screen ----------------
function showSet() {
  show("setScreen");
  $("#setTitle").textContent = S.set.name;
  const byId = Object.fromEntries(S.charts.map(c => [c.id, c]));
  const ol = $("#setCharts"); ol.innerHTML = "";
  if (!S.set.charts.length) ol.append(h("li", {class: "empty-li"}, "Empty set. Tap + Add charts."));
  S.set.charts.forEach((cid, i) => {
    const c = byId[cid];
    if (!c) return;
    const move = (d) => { const a = S.set.charts; [a[i], a[i + d]] = [a[i + d], a[i]]; saveSets(); showSet(); };
    ol.append(h("li", {},
      h("div", {class: "li-main", onclick: () => go(`#/set/${S.set.id}/${i}`)},
        h("div", {class: "li-t", text: c.title}), h("div", {class: "li-s", text: keyName(c.key)})),
      h("div", {class: "li-tools"},
        h("button", {class: "icon sm", disabled: i === 0, onclick: () => move(-1)}, "↑"),
        h("button", {class: "icon sm", disabled: i === S.set.charts.length - 1, onclick: () => move(1)}, "↓"),
        h("button", {class: "icon sm", onclick: () => { S.set.charts.splice(i, 1); saveSets(); showSet(); }}, "✕"))));
  });
}
$("#setPlayBtn").onclick = () => S.set.charts.length && go(`#/set/${S.set.id}/0`);
$("#setAddBtn").onclick = async () => {
  S.charts = await api("/api/charts");
  pick("Add charts", S.charts.map(c => ({id: c.id, label: c.title, sub: keyName(c.key)})), true, ids => {
    S.set.charts.push(...ids); saveSets(); showSet();
  });
};
$("#setMenuBtn").onclick = async () => {
  const act = prompt(`Type a new name to rename "${S.set.name}", or type DELETE to delete this set.`, S.set.name);
  if (!act) return;
  if (act === "DELETE") { S.sets = S.sets.filter(s => s !== S.set); await saveSets(); S.tab = "sets"; return go("#/"); }
  S.set.name = act; await saveSets(); showSet();
};

// generic picker
function pick(title, items, multi, onOk) {
  $("#pickTitle").textContent = title;
  const ul = $("#pickList"); ul.innerHTML = "";
  const chosen = new Set();
  for (const it of items) {
    const li = h("li", {onclick: () => {
      if (!multi) { $("#pickDlg").close(); return onOk([it.id]); }
      chosen.has(it.id) ? chosen.delete(it.id) : chosen.add(it.id);
      li.classList.toggle("on", chosen.has(it.id));
    }}, h("div", {class: "li-main"}, h("div", {class: "li-t", text: it.label}), it.sub ? h("div", {class: "li-s", text: it.sub}) : null),
      multi ? h("span", {class: "check"}, "✓") : null);
    ul.append(li);
  }
  $("#pickOk").hidden = !multi;
  $("#pickOk").onclick = () => { $("#pickDlg").close(); onOk([...chosen]); };
  $("#pickDlg").showModal();
}

// ---------------- chart screen ----------------
async function openChart(id) {
  try { S.chart = await api(`/api/charts/${id}`); }
  catch { toast("Chart not found"); return go("#/"); }
  S.id = id;
  show("chartScreen");
  if (S.chart.has_audio) { player.hidden = false; player.src = `/api/charts/${id}/audio`; }
  else { player.hidden = true; player.removeAttribute("src"); }
  $("#saveState").textContent = "";
  fillKeySelect($("#keySel"), S.chart.key);
  renderChart();
  if (S.set) {
    if (!S.charts.length) S.charts = await api("/api/charts");
    const byId = Object.fromEntries(S.charts.map(c => [c.id, c]));
    const prev = S.set.charts[S.setIdx - 1], next = S.set.charts[S.setIdx + 1];
    $("#setNav").hidden = false;
    $("#setPos").textContent = `${S.set.name} · ${S.setIdx + 1}/${S.set.charts.length}`;
    $("#prevSong").disabled = !prev; $("#nextSong").disabled = !next;
    $("#prevSong span").textContent = prev ? byId[prev]?.title || "" : "";
    $("#nextSong span").textContent = next ? byId[next]?.title || "" : "";
  } else $("#setNav").hidden = true;
}
$("#prevSong").onclick = () => go(`#/set/${S.set.id}/${S.setIdx - 1}`);
$("#nextSong").onclick = () => go(`#/set/${S.set.id}/${S.setIdx + 1}`);

// swipe between songs in a set
let touch0 = null;
$("#sheetWrap").addEventListener("touchstart", e => { touch0 = e.touches[0]; }, {passive: true});
$("#sheetWrap").addEventListener("touchend", e => {
  if (!touch0 || !S.set || S.editing) return;
  const t = e.changedTouches[0], dx = t.clientX - touch0.clientX, dy = t.clientY - touch0.clientY;
  touch0 = null;
  if (Math.abs(dx) > 90 && Math.abs(dy) < 60) {
    const n = S.setIdx + (dx < 0 ? 1 : -1);
    if (n >= 0 && n < S.set.charts.length) go(`#/set/${S.set.id}/${n}`);
  }
}, {passive: true});

function fillKeySelect(sel, key) {
  sel.innerHTML = "";
  for (const m of ["major", "minor"]) for (let t = 0; t < 12; t++)
    sel.add(new Option(keyName({tonic: t, mode: m}), `${t}:${m}`));
  if (key) sel.value = `${key.tonic}:${key.mode}`;
}
$("#keySel").onchange = e => {
  const [t, m] = e.target.value.split(":");
  S.chart.key = {tonic: +t, mode: m};
  renderChart(); save();
};
function transpose(n) {
  const shift = k => { if (k) k.tonic = mod12(k.tonic + n); };
  shift(S.chart.key);
  for (const ln of S.chart.lines) {
    shift(ln.key);
    for (const b of ln.bars) for (const c of b.chords) {
      if (c.root !== null) c.root = mod12(c.root + n);
      if (c.bass !== null && c.bass !== undefined) c.bass = mod12(c.bass + n);
    }
  }
  fillKeySelect($("#keySel"), S.chart.key); renderChart(); save();
}
$("#tUp").onclick = () => transpose(1);
$("#tDown").onclick = () => transpose(-1);

$$("#modeSeg button").forEach(b => b.onclick = () => { prefs.mode = b.dataset.mode; savePrefs(); renderChart(); });
$("#editBtn").onclick = () => { S.editing = !S.editing; S.sel = null; renderChart(); };

// ---------------- rendering ----------------
const secName = lab => S.chart.sections[lab] ?? lab;
// Key in force at a line (mid-song key changes live on the line where they start).
function keyAt(li) {
  for (let i = li; i >= 0; i--) if (S.chart.lines[i]?.key) return S.chart.lines[i].key;
  return S.chart.key;
}
const barText = (bar, li) => bar.chords.map(c => chordText(c, keyAt(li), prefs.mode)).join(" ");
const barSig = (bar, li) => barText(bar, li) + JSON.stringify(bar.marks || {});

function chordEl(c, key) {
  const p = chordParts(c, key, prefs.mode);
  return h("span", {class: "ch" + (c.mark ? " " + c.mark : "") + (c.root === null ? " nc" : "")},
    h("span", {class: "core"}, p.root + p.inl, p.sup ? h("sup", {class: "q", text: p.sup}) : null, p.bass));
}

function hairpin(kind) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 60 12"); svg.setAttribute("class", "hairpin");
  const p = document.createElementNS(ns, "path");
  p.setAttribute("d", kind === "<" ? "M58 1 L2 6 L58 11" : "M2 1 L58 6 L2 11");
  svg.append(p);
  return svg;
}

function barEl(bar, li, bi) {
  const key = keyAt(li), m = bar.marks || {};
  const isSel = S.sel && S.sel.li === li && S.sel.bi === bi;
  const inner = !bar.chords.length ? [h("span", {class: "ch empty"}, S.editing ? "·" : "")]
    : bar.chords.length === 1 ? [chordEl(bar.chords[0], key)]
    : [h("span", {class: "split"}, bar.chords.map(c => chordEl(c, key)))];
  const cls = ["bar", isSel && "sel", isSel && S.bad && "bad", m.repStart && "rep-start", m.repEnd && "rep-end",
               m.ending && "ending", (m.ending || m.text || m.fermata) && "has-top",
               (m.dyn || m.hair) && "has-bottom", m.rhythm && "has-rhythm"].filter(Boolean).join(" ");
  const rsvg = m.rhythm ? drawRhythm(m.rhythm, barQuarters(bar, S.chart.beats_per_bar)) : null;
  return h("div", {class: cls, "data-bi": bi, onclick: S.editing ? () => selectBar(li, bi) : null},
    rsvg ? h("div", {class: "rhythm"}, rsvg) : null,
    m.ending ? h("span", {class: "end-label", text: m.ending + "."}) : null,
    m.text ? h("span", {class: "cue", text: m.text}) : null,
    m.fermata ? h("span", {class: "fermata"}) : null,
    m.repStart ? h("span", {class: "rep-sign", text: "‖:"}) : null,
    m.ts ? h("span", {class: "ts", text: m.ts}) : null,
    ...inner,
    m.repEnd ? h("span", {class: "rep-sign", text: ":‖"}) : null,
    m.repEnd > 2 ? h("span", {class: "rep-times", text: `x${m.repEnd}`}) : null,
    m.stop ? h("span", {class: "stop", text: "stop"}) : null,
    (m.dyn || m.hair) ? h("span", {class: "dyn"}, m.dyn ? h("i", {text: m.dyn}) : null, m.hair ? hairpin(m.hair) : null) : null);
}

function renderChart() {
  const c = S.chart;
  $("#chartTitle").textContent = c.title;
  $("#editBtn").textContent = S.editing ? "Done" : "Edit";
  $("#editBtn").classList.toggle("primary", S.editing);
  $$("#modeSeg button").forEach(b => b.classList.toggle("on", b.dataset.mode === prefs.mode));
  document.body.classList.toggle("dark", prefs.dark === "on");

  const sheet = $("#sheet");
  sheet.className = `sheet cols-${prefs.cols} split-${prefs.split}` + (S.editing ? " editing" : "");
  sheet.style.setProperty("--fs", prefs.fs + "px");
  sheet.innerHTML = "";

  const meta = [`Key of ${keyName(c.key)}`, c.tempo ? `${Math.round(c.tempo)} bpm` : null, c.meter || `${c.beats_per_bar}/4`]
    .filter(Boolean).join("  ·  ");
  sheet.append(h("div", {class: "sheet-head"},
    h("div", {}, h("div", {class: "st", text: c.title}), c.artist ? h("div", {class: "sa", text: c.artist}) : null),
    h("div", {class: "sm", text: meta})));

  // group consecutive lines by label into section blocks (a key change also starts a new block)
  const blocks = [];
  c.lines.forEach((ln, li) => {
    const last = blocks.at(-1);
    if (last && last.label === ln.label && !ln.key) last.lis.push(li);
    else blocks.push({label: ln.label, lis: [li]});
  });

  const body = h("div", {class: "blocks"});
  for (const blk of blocks) {
    const first = c.lines[blk.lis[0]];
    const el = h("div", {class: "block"},
      first.key ? h("div", {class: "keychange", text: `Key change → ${keyName(first.key)}`}) : null,
      h("div", {class: "sec-tag", text: secName(blk.label), onclick: S.editing ? () => sectionDialog(blk.label) : null}));
    const lis = blk.lis;
    for (let k = 0; k < lis.length;) {
      const li = lis[k], ln = c.lines[li];
      let reps = 1;
      if (!S.editing) {
        const sig = ln.bars.map(b => barSig(b, li)).join("|");
        while (k + reps < lis.length && c.lines[lis[k + reps]].bars.map(b => barSig(b, lis[k + reps])).join("|") === sig) reps++;
      }
      const row = h("div", {class: "line", "data-from": li, "data-to": lis[k + reps - 1]},
        S.editing ? h("button", {class: "chip", title: "Line options", onclick: () => lineDialog(li)}, ln.label) : null,
        h("div", {class: "bars"}, ln.bars.map((b, bi) => barEl(b, li, bi))),
        h("div", {class: "reps", text: reps > 1 ? `x${reps}` : ""}));
      el.append(row);
      k += reps;
    }
    body.append(el);
  }
  sheet.append(body);

  if (S.editing) sheet.append(h("div", {class: "edit-tools"},
    h("button", {onclick: addLineAtEnd}, "+ Line"),
    h("span", {class: "hint"}, "Tap a bar to enter chords; ⋯ on the keypad has repeats, endings, dynamics and more. Tap a section name to rename it. Tap the letter chip for line options.")));
  sheet.append(h("div", {class: "form", text: "Form: " + blocks.map(b => secName(b.label)).join(" · ")}));
  if (c.notes) sheet.append(h("div", {class: "sheet-notes", text: c.notes}));

  renderKeypad();
}

// ---------------- section + line dialogs ----------------
let secAction = null;
function sectionDialog(label, assignLi = null) {
  const current = assignLi === null ? secName(label) : "";
  $("#secTitle").textContent = assignLi === null ? `Rename every "${current}"` : "Move line to section";
  const box = $("#secPresets"); box.innerHTML = "";
  const existing = assignLi !== null ? [...new Set(Object.values(S.chart.sections))] : [];
  const names = [...new Set([...existing, ...SECTION_PRESETS])];
  for (const n of names) box.append(h("button", {class: "chipbtn" + (n === current ? " on" : ""),
    type: "button", onclick: () => { $("#secCustom").value = n; $$("#secPresets .chipbtn").forEach(x => x.classList.toggle("on", x.textContent === n)); }}, n));
  $("#secCustom").value = current;
  secAction = assignLi === null
    ? name => { S.chart.sections[label] = name; }
    : name => {
        let lab = Object.keys(S.chart.sections).find(k => S.chart.sections[k] === name && S.chart.lines.some(l => l.label === k));
        if (!lab) { lab = nextLabel(); S.chart.sections[lab] = name; }
        S.chart.lines[assignLi].label = lab;
      };
  $("#secDlg").showModal();
}
$("#secSave").onclick = () => {
  const name = $("#secCustom").value.trim();
  if (name && secAction) { secAction(name); renderChart(); save(); }
  $("#secDlg").close();
};
function nextLabel() {
  const used = new Set([...Object.keys(S.chart.sections), ...S.chart.lines.map(l => l.label)]);
  for (let i = 0; ; i++) {
    const l = i < 26 ? String.fromCharCode(65 + i) : "S" + i;
    if (!used.has(l)) return l;
  }
}
const emptyBar = () => ({t: null, chords: []});

function lineDialog(li) {
  const ln = S.chart.lines[li];
  $("#lineTitle").textContent = `${secName(ln.label)} · line`;
  const t0 = ln.bars.find(b => b.t !== null && b.t !== undefined)?.t;
  const blockLis = blockOf(li);
  const acts = [
    ["▶ Play from here", () => { player.currentTime = Math.max(0, t0 - 0.1); player.play(); }, !S.chart.has_audio || t0 === undefined],
    ["Copy line", () => { S.clip = [structuredClone(ln)]; toast("Line copied"); }],
    ["Copy whole section", () => { S.clip = blockLis.map(i => structuredClone(S.chart.lines[i])); toast(`${secName(ln.label)} copied`); }],
    [S.clip ? `Paste ${S.clip.length > 1 ? S.clip.length + " lines" : "line"} after` : "Paste (nothing copied)",
      () => { S.chart.lines.splice(li + 1, 0, ...structuredClone(S.clip)); }, !S.clip],
    ["Duplicate line", () => S.chart.lines.splice(li + 1, 0, structuredClone(ln))],
    ["Insert empty line below", () => S.chart.lines.splice(li + 1, 0, {label: ln.label, bars: [emptyBar(), emptyBar(), emptyBar(), emptyBar()]})],
    ["Move to section…", () => setTimeout(() => sectionDialog(ln.label, li), 50)],
    ["Delete line", () => S.chart.lines.splice(li, 1), false, "danger"],
  ];
  const box = $("#lineActions"); box.innerHTML = "";
  for (const [label, fn, disabled, cls] of acts) box.append(h("button", {class: cls || null, disabled,
    onclick: () => { $("#lineDlg").close(); fn(); S.sel = null; renderChart(); save(); }}, label));
  $("#lineDlg").showModal();
}
function blockOf(li) {
  const lab = S.chart.lines[li].label, out = [li];
  for (let i = li - 1; i >= 0 && S.chart.lines[i].label === lab; i--) out.unshift(i);
  for (let i = li + 1; i < S.chart.lines.length && S.chart.lines[i].label === lab; i++) out.push(i);
  return out;
}
function addLineAtEnd() {
  const lab = S.chart.lines.at(-1)?.label || nextLabel();
  if (!(lab in S.chart.sections)) S.chart.sections[lab] = lab;
  S.chart.lines.push({label: lab, bars: [emptyBar(), emptyBar(), emptyBar(), emptyBar()]});
  selectBar(S.chart.lines.length - 1, 0);
  save();
}

// ---------------- keypad ----------------
const KP = {
  numbers: [["1","2","3","4","5","6","7"], ["b","#","-","7","maj7","sus","°"]],
  letters: [["C","D","E","F","G","A","B"], ["b","#","m","7","maj7","sus","dim"]],
  shared: [["/","◇","^","＋chord","N","⌫"], ["‹","›","+bar","−bar","⋯","Done"]],
};
const ROOT_KEYS = new Set(["1","2","3","4","5","6","7","C","D","E","F","G","A","B"]);

function selectBar(li, bi) {
  S.sel = {li, bi};
  S.buf = barText(S.chart.lines[li].bars[bi], li);
  S.fresh = true; S.bad = false;
  renderChart();
  const el = document.querySelector(`.line[data-from="${li}"] .bar[data-bi="${bi}"]`);
  el?.scrollIntoView({block: "center", behavior: "smooth"});
}

function renderKeypad() {
  const kp = $("#keypad");
  kp.hidden = !(S.editing && S.sel);
  document.body.classList.toggle("kp-open", !kp.hidden);
  if (kp.hidden) return;
  const ln = S.chart.lines[S.sel.li];
  $("#kpWhere").textContent = `${secName(ln.label)} · bar ${S.sel.bi + 1}`;
  $("#kpBuf").textContent = S.buf || "empty";
  $("#kpBuf").className = S.bad ? "bad" : (S.buf ? "" : "muted");
  const grid = $("#kpGrid"); grid.innerHTML = "";
  [...KP[prefs.mode], ...KP.shared].forEach((row, ri) => {
    const r = h("div", {class: "kp-row"});
    for (const k of row) r.append(h("button", {class: "key" + (ri === 0 ? " root" : "") +
      (["Done"].includes(k) ? " accent" : "") + (["‹","›","+bar","−bar","⌫","⋯"].includes(k) ? " nav" : ""),
      onclick: () => press(k)}, k));
    grid.append(r);
  });
}

function lastTokenRange() {
  const m = S.buf.match(/(\S*)$/);
  return [S.buf.length - m[1].length, m[1]];
}

function press(k) {
  const {li, bi} = S.sel;
  const line = S.chart.lines[li];
  switch (k) {
    case "‹": return moveSel(-1);
    case "›": return moveSel(1);
    case "Done": S.sel = null; return renderChart();
    case "⋯": return openBarTools();
    case "+bar":
      line.bars.splice(bi + 1, 0, emptyBar()); save(); return selectBar(li, bi + 1);
    case "−bar":
      line.bars.splice(bi, 1);
      if (!line.bars.length) { S.chart.lines.splice(li, 1); S.sel = null; save(); return renderChart(); }
      save(); return selectBar(li, Math.max(0, bi - 1));
    case "⌫": S.buf = S.buf.slice(0, -1); S.fresh = false; break;
    case "＋chord": if (S.buf && !S.buf.endsWith(" ")) S.buf += " "; S.fresh = false; break;
    case "◇": case "^": {
      const [start, tok] = lastTokenRange();
      const stripped = tok.replace(/^[◇^]/, "");
      S.buf = S.buf.slice(0, start) + (tok.startsWith(k) ? stripped : k + stripped);
      S.fresh = false; break;
    }
    default: typeChar(k);
  }
  applyBuf();
}

function typeChar(k) {
  const starter = ROOT_KEYS.has(k) || k === "N" || (prefs.mode === "numbers" && (k === "b" || k === "#"));
  if (S.fresh && starter) S.buf = k;
  else if (k === "N" && S.buf && !S.buf.endsWith(" ")) S.buf += " N";
  else S.buf += k;
  S.fresh = false;
}

function applyBuf() {
  const bar = S.chart.lines[S.sel.li].bars[S.sel.bi];
  const txt = S.buf.trim();
  if (!txt) { bar.chords = []; S.bad = false; }
  else {
    const parsed = parseBar(txt, keyAt(S.sel.li), S.chart.beats_per_bar);
    S.bad = parsed === null;
    if (parsed) bar.chords = parsed;
  }
  if (!S.bad) save();
  renderChart();
}

function moveSel(d) {
  let {li, bi} = S.sel;
  const lines = S.chart.lines;
  bi += d;
  if (bi >= lines[li].bars.length) {
    if (li + 1 < lines.length) { li++; bi = 0; }
    else if (lines[li].bars.length < 4) { lines[li].bars.push(emptyBar()); save(); }
    else { lines.push({label: lines[li].label, bars: [emptyBar()]}); li++; bi = 0; save(); }
  } else if (bi < 0) {
    if (li > 0) { li--; bi = lines[li].bars.length - 1; } else bi = 0;
  }
  selectBar(li, bi);
}


// ---------------- bar tools (⋯ on the keypad) ----------------
const LETTER_EXTRA = {"-6": "m6", "-9": "m9", "ø": "m7b5", "°7": "dim7", "7sus": "7sus4", "+": "aug"};
const ODD_METERS = ["2/4", "3/4", "5/4", "6/8", "7/8"];
const DYNAMICS = ["pp", "p", "mp", "mf", "f", "ff"];

function curBar() { return S.chart.lines[S.sel.li].bars[S.sel.bi]; }
function setMark(k, v) {
  const bar = curBar();
  const m = {...(bar.marks || {})};
  if (v === null || v === undefined || v === false || v === "") delete m[k]; else m[k] = v;
  if (Object.keys(m).length) bar.marks = m; else delete bar.marks;
  save(); renderChart(); renderBarTools();
}

function openBarTools() { renderBarTools(); $("#barDlg").showModal(); }

function renderBarTools() {
  if (!S.sel) return;
  const {li, bi} = S.sel, bar = curBar(), m = bar.marks || {}, line = S.chart.lines[li];
  $("#barTitle").textContent = `${secName(line.label)} · bar ${bi + 1}`;
  const body = $("#barBody"); body.innerHTML = "";
  const chip = (label, on, fn, extra = "") => h("button", {type: "button", class: "chipbtn" + (on ? " on" : "") + extra, onclick: fn}, label);
  const group = (title, ...kids) => h("div", {class: "tgroup"}, h("div", {class: "tg-title", text: title}), h("div", {class: "chips"}, kids));

  body.append(rhythmEditor(bar, m));

  // chord type for the last chord in the bar
  const last = bar.chords.at(-1);
  if (last && last.root !== null) {
    body.append(group("Chord type (last chord in bar)",
      chip(prefs.mode === "letters" ? "Major" : "Plain", last.quality === "maj", () => setQual("maj")),
      ...EXTRA_QUALS.map(s => {
        const q = QUAL_IN[s];
        const label = prefs.mode === "letters" ? (LETTER_EXTRA[s] || s) : s;
        return chip(label, last.quality === q, () => setQual(q));
      })));
  }

  body.append(group("Repeats & endings",
    chip("‖: Start repeat", m.repStart, () => setMark("repStart", !m.repStart)),
    chip(":‖ End repeat", m.repEnd, () => setMark("repEnd", m.repEnd ? null : 2)),
    ...(m.repEnd ? [3, 4].map(n => chip(`x${n}`, m.repEnd === n, () => setMark("repEnd", m.repEnd === n ? 2 : n))) : []),
    ...[1, 2, 3].map(n => chip(`${n}${["st", "nd", "rd"][n - 1]} ending`, m.ending === n, () => setMark("ending", m.ending === n ? null : n)))));

  body.append(group("Hits",
    chip("𝄐 Fermata", m.fermata, () => setMark("fermata", !m.fermata)),
    chip("Stop", m.stop, () => setMark("stop", !m.stop)),
    chip("◇ Diamond", last?.mark === "diamond", () => setChordMark("diamond")),
    chip("^ Push", last?.mark === "push", () => setChordMark("push"))));

  body.append(group("Odd bar", ...ODD_METERS.map(t => chip(t, m.ts === t, () => setMark("ts", m.ts === t ? null : t)))));

  body.append(group("Dynamics",
    ...DYNAMICS.map(d => chip(d, m.dyn === d, () => setMark("dyn", m.dyn === d ? null : d), " ital")),
    chip("cresc <", m.hair === "<", () => setMark("hair", m.hair === "<" ? null : "<")),
    chip("decresc >", m.hair === ">", () => setMark("hair", m.hair === ">" ? null : ">"))));

  const cue = h("input", {value: m.text || "", placeholder: "e.g. Drums only, Band out, Big ending"});
  cue.onchange = () => setMark("text", cue.value.trim());
  body.append(h("div", {class: "tgroup"}, h("div", {class: "tg-title", text: "Cue text"}), cue,
    h("div", {class: "chips"}, ["Band out", "Drums only", "Build", "Big ending", "Hold", "Vamp"].map(t =>
      chip(t, m.text === t, () => setMark("text", m.text === t ? null : t))))));

  body.append(group("Copy & paste",
    chip("Copy bar", false, () => { S.barClip = structuredClone(bar); toast("Bar copied"); renderBarTools(); }),
    chip("Paste over", false, () => { pasteBar(false); }, S.barClip ? "" : " disabled"),
    chip("Paste after", false, () => { pasteBar(true); }, S.barClip ? "" : " disabled")));

  const ks = h("select", {});
  ks.add(new Option("No key change", ""));
  for (const mo of ["major", "minor"]) for (let t = 0; t < 12; t++) ks.add(new Option(keyName({tonic: t, mode: mo}), `${t}:${mo}`));
  ks.value = line.key ? `${line.key.tonic}:${line.key.mode}` : "";
  ks.onchange = () => {
    if (!ks.value) delete line.key;
    else { const [t, mo] = ks.value.split(":"); line.key = {tonic: +t, mode: mo}; }
    save(); S.buf = barText(curBar(), li); renderChart(); renderBarTools();
  };
  body.append(h("div", {class: "tgroup"}, h("div", {class: "tg-title", text: "Key change starting at this line"}), ks,
    h("p", {class: "hint", text: "Chords keep their sound; numbers from this line on are counted in the new key."})));
}

const RHY_PRESETS = [
  ["Quarters", "q q q q"], ["Hit on 1", "q> qr hr"], ["1 and 3", "q> qr q> qr"], ["Backbeat", "qr q> qr q>"],
  ["Push & of 4", "q q q 8 8>~"], ["Charleston", "q. 8> hr"], ["Hits 1, &2", "q> 8r 8> hr"],
  ["Eighths", "8 8 8 8 8 8 8 8"], ["Triplet 1", "t8 t8 t8 q h"], ["Hold", "w~"],
];
const RHY_KEYS = [["Whole", "w"], ["Half", "h"], ["Qtr", "q"], ["8th", "8"], ["16th", "16"]];
const fmtBeats = x => (Math.round(x * 100) / 100).toString();

function rhythmEditor(bar, m) {
  const code = m.rhythm || "";
  const Q = barQuarters(bar, S.chart.beats_per_bar);
  const parsed = parseRhythm(code);
  const len = parsed.notes ? rhythmLength(parsed.notes) : 0;
  const setCode = c => setMark("rhythm", c.trim().replace(/\s+/g, " "));
  const toks = () => code.trim().split(/\s+/).filter(Boolean);
  const modLast = (fn) => { const t = toks(); if (!t.length) return; t[t.length - 1] = fn(t[t.length - 1]); setCode(t.join(" ")); };
  const toggleSuffix = ch => modLast(tok => tok.includes(ch) ? tok.replace(ch, "") : tok + ch);
  const btn = (label, fn, on = false, cls = "") => h("button", {type: "button", class: "chipbtn" + (on ? " on" : "") + cls, onclick: fn}, label);

  const preview = h("div", {class: "rhy-preview"});
  const svg = drawRhythm(code, Q);
  if (svg) preview.append(svg); else preview.append(h("span", {class: "hint", text: parsed.error || "No rhythm. Tap notes below or pick a preset."}));
  const status = h("span", {class: "rhy-count" + (code && Math.abs(len - Q) > 1e-6 ? " off" : ""),
    text: code ? `${fmtBeats(len)} of ${fmtBeats(Q)} beats` : ""});

  const input = h("input", {value: code, placeholder: "e.g.  q q q 8 8>~", spellcheck: "false", autocapitalize: "off"});
  input.onchange = () => setCode(input.value);

  return h("div", {class: "tgroup"},
    h("div", {class: "tg-title"}, "Rhythm ", status),
    preview,
    h("div", {class: "chips"},
      ...RHY_KEYS.map(([label, d]) => btn(label, () => setCode(code + " " + (S.rhyTrip ? "t" : "") + d + (S.rhyRest ? "r" : "")))),
      btn("Rest", () => { S.rhyRest = !S.rhyRest; renderBarTools(); }, S.rhyRest),
      btn("Triplet", () => { S.rhyTrip = !S.rhyTrip; renderBarTools(); }, S.rhyTrip)),
    h("div", {class: "chips"},
      btn("Dot", () => modLast(t => t.includes(".") ? t.replace(".", "") : t.replace(/^(t?(?:w|h|q|16|8))/, "$1."))),
      btn("Tie ~", () => toggleSuffix("~")),
      btn("Accent >", () => toggleSuffix(">")),
      btn("Choke ^", () => toggleSuffix("^")),
      btn("Staccato", () => toggleSuffix("'")),
      btn("⌫", () => setCode(toks().slice(0, -1).join(" "))),
      btn("Clear", () => setCode(""))),
    h("div", {class: "chips"}, RHY_PRESETS.map(([label, c]) => btn(label, () => setCode(c), code === c, " preset"))),
    input,
    h("p", {class: "hint", text: "Code: w h q 8 16 · t = triplet · . dot · r rest · ~ tie (on the last note = push into next bar) · > accent · ^ choke · ' staccato"}));
}

function setQual(q) {
  const last = curBar().chords.at(-1);
  if (!last) return;
  last.quality = q;
  S.buf = barText(curBar(), S.sel.li);
  save(); renderChart(); renderBarTools();
}
function setChordMark(mk) {
  const last = curBar().chords.at(-1);
  if (!last) return;
  last.mark = last.mark === mk ? null : mk;
  S.buf = barText(curBar(), S.sel.li);
  save(); renderChart(); renderBarTools();
}
function pasteBar(after) {
  if (!S.barClip) return;
  const {li, bi} = S.sel, bars = S.chart.lines[li].bars;
  const copy = structuredClone(S.barClip); copy.t = null;
  if (after) { bars.splice(bi + 1, 0, copy); S.sel = {li, bi: bi + 1}; }
  else { copy.t = bars[bi].t; bars[bi] = copy; }
  S.buf = barText(curBar(), li);
  save(); renderChart(); renderBarTools();
}

// hardware keyboard while editing
document.addEventListener("keydown", e => {
  if (!S.editing || !S.sel || document.querySelector("dialog[open]") || e.target.matches("input, textarea, select")) return;
  if (e.metaKey || e.ctrlKey) return;
  const map = {ArrowRight: "›", Enter: "›", Tab: "›", ArrowLeft: "‹", Backspace: "⌫", Escape: "Done", " ": "＋chord", "<": "◇"};
  if (map[e.key]) { e.preventDefault(); return press(e.shiftKey && e.key === "Tab" ? "‹" : map[e.key]); }
  if (e.key.length === 1) {
    e.preventDefault();
    const k = prefs.mode === "letters" && /[a-gA-G]/.test(e.key) && !(e.key === "b" && S.buf && !S.fresh) ? e.key.toUpperCase() : e.key;
    if (k === "^") press("^"); else { typeChar(k); applyBuf(); }
  }
});

// ---------------- playback follow ----------------
let lastRow = null;
player.ontimeupdate = () => {
  if (!S.chart) return;
  const now = player.currentTime;
  let best = null;
  S.chart.lines.forEach((ln, li) => ln.bars.forEach((b, bi) => {
    if (b.t !== null && b.t !== undefined && b.t <= now + 0.05 && (!best || b.t >= best.t)) best = {t: b.t, li, bi};
  }));
  $$(".bar.playing").forEach(e => e.classList.remove("playing"));
  if (!best || player.paused) return;
  const row = $$(".line").find(r => +r.dataset.from <= best.li && best.li <= +r.dataset.to);
  const bar = row?.querySelector(`.bar[data-bi="${best.bi}"]`);
  bar?.classList.add("playing");
  if (row && row !== lastRow && prefs.follow === "on" && !S.editing) row.scrollIntoView({block: "center", behavior: "smooth"});
  lastRow = row;
};

// ---------------- display sheet ----------------
function syncViewDlg() {
  $("#fsRange").value = prefs.fs;
  for (const [seg, key] of [["colSeg", "cols"], ["splitSeg", "split"], ["darkSeg", "dark"], ["followSeg", "follow"]])
    $$(`#${seg} button`).forEach(b => b.classList.toggle("on", b.dataset.v === prefs[key]));
}
$("#viewBtn").onclick = () => { syncViewDlg(); $("#viewDlg").showModal(); };
$("#fsRange").oninput = e => { prefs.fs = +e.target.value; savePrefs(); renderChart(); };
for (const [seg, key] of [["colSeg", "cols"], ["splitSeg", "split"], ["darkSeg", "dark"], ["followSeg", "follow"]])
  $$(`#${seg} button`).forEach(b => b.onclick = () => { prefs[key] = b.dataset.v; savePrefs(); syncViewDlg(); renderChart(); });

// ---------------- chart menu ----------------
$("#menuBtn").onclick = () => {
  const c = S.chart;
  $("#menuTitle").textContent = c.title;
  $("#mTitle").value = c.title; $("#mArtist").value = c.artist || "";
  $("#mTempo").value = c.tempo ? Math.round(c.tempo) : ""; $("#mBeats").value = c.meter || `${c.beats_per_bar}/4`;
  $("#mNotes").value = c.notes || "";
  $("#mRe").disabled = !c.has_audio;
  syncVerify();
  $("#mRechart").hidden = !c.has_features || c.verified;
  $("#mSource").hidden = !c.source?.url;
  $("#mSource").onclick = () => window.open(c.source.url, "_blank", "noopener");
  $("#menuDlg").showModal();
};
function syncVerify() {
  const v = !!S.chart.verified;
  $("#mVerify").classList.toggle("on", v);
  $("#mVerify").innerHTML = "";
  $("#mVerify").append(h("span", {class: "vcheck"}, v ? "✓" : ""),
    h("span", {}, h("b", {}, v ? "Verified" : "Mark as verified"),
      h("small", {}, v ? "This chart is correct, and Training learns from it." : "Do this once every bar is right, so Training can learn from it.")));
}
$("#mVerify").onclick = () => {
  S.chart.verified = !S.chart.verified;
  syncVerify(); save();
  toast(S.chart.verified ? "Verified. Training will learn from this chart." : "No longer verified");
};
$("#mRechart").onclick = async () => {
  if (!confirm("Re-chart this song using what Training has learned? Your edits to it will be replaced.")) return;
  $("#menuDlg").close();
  try { await api(`/api/charts/${S.id}/rechart`, {method: "POST"}); openChart(S.id); toast("Re-charted"); }
  catch (e) { toast(e.message); }
};
$("#mTitle").oninput = e => { S.chart.title = e.target.value; $("#chartTitle").textContent = e.target.value; save(); };
$("#mArtist").oninput = e => { S.chart.artist = e.target.value; save(); };
$("#mTempo").oninput = e => { S.chart.tempo = +e.target.value || 0; save(); };
$("#mBeats").onchange = e => {
  const m = e.target.value;
  S.chart.meter = m; S.chart.beats_per_bar = { "4/4": 4, "3/4": 3, "2/4": 2, "6/8": 2, "12/8": 4 }[m] || 4;
  save(); renderChart();
};
$("#mNotes").oninput = e => { S.chart.notes = e.target.value; save(); };
$("#menuDlg").addEventListener("close", () => renderChart());

$("#mPrint").onclick = () => { $("#menuDlg").close(); S.editing = false; S.sel = null; renderChart(); setTimeout(() => window.print(), 80); };
$("#mExport").onclick = async () => {
  const body = {...S.chart}; delete body.id; delete body.has_audio;
  await shareFile(body, (S.chart.title || "chart") + ".nchart.json");
};
$("#mAddSet").onclick = async () => {
  $("#menuDlg").close();
  S.sets = await api("/api/sets");
  const items = [{id: "__new", label: "+ New set…"}, ...S.sets.map(s => ({id: s.id, label: s.name, sub: `${s.charts.length} songs`}))];
  pick("Add to set", items, false, async ([sid]) => {
    let s;
    if (sid === "__new") {
      const name = prompt("Set name"); if (!name) return;
      s = {id: "set" + Date.now().toString(36), name, charts: []}; S.sets.push(s);
    } else s = S.sets.find(x => x.id === sid);
    s.charts.push(S.id); await saveSets(); toast(`Added to ${s.name}`);
  });
};
$("#mDelete").onclick = async () => {
  if (!confirm(`Delete "${S.chart.title}"?`)) return;
  await api(`/api/charts/${S.id}`, {method: "DELETE"});
  $("#menuDlg").close(); go("#/");
};
$("#mRe").onclick = () => { $("#menuDlg").close(); $("#reBeats").value = String(S.chart.beats_per_bar); $("#reBpm").value = ""; $("#reStatus").textContent = ""; $("#reDlg").showModal(); };
$("#reForm").onsubmit = async e => {
  e.preventDefault();
  const fd = new FormData();
  fd.append("beats", $("#reBeats").value);
  if ($("#reBpm").value) fd.append("bpm", $("#reBpm").value);
  try {
    await withTimer($("#reStatus"), () => api(`/api/charts/${S.id}/reanalyze`, {method: "POST", body: fd}));
    $("#reDlg").close(); openChart(S.id);
  } catch (err) { $("#reStatus").textContent = "Error: " + err.message; }
};

// ---------------- auto chart / blank / import ----------------
let autoSrc = "link";
function setAutoSrc(v) {
  autoSrc = v;
  $$("#srcSeg button").forEach(b => b.classList.toggle("on", b.dataset.v === v));
  $("#srcLink").hidden = v !== "link"; $("#srcFile").hidden = v !== "file";
  $("#upGo").textContent = v === "link" ? "Import" : "Chart it";
}
$$("#srcSeg button").forEach(b => b.onclick = () => setAutoSrc(b.dataset.v));
$("#autoBtn").onclick = () => {
  $("#autoForm").reset(); $("#fileLabel").textContent = "Choose an audio file";
  $("#upStatus").textContent = ""; $("#upGo").disabled = false;
  setAutoSrc(autoSrc);
  $("#autoDlg").showModal();
};
$("#file").onchange = e => { const f = e.target.files[0]; if (f) $("#fileLabel").textContent = f.name; };
const drop = $("#drop");
drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); $("#file").files = e.dataTransfer.files; $("#file").onchange({target: $("#file")}); };

const STEPS = ["Listening", "Finding the beat", "Hearing the chords", "Finding the one", "Figuring out the key", "Laying out the chart"];
async function withTimer(el, fn) {
  const start = Date.now();
  const tick = setInterval(() => {
    const s = Math.round((Date.now() - start) / 1000);
    el.textContent = `${STEPS[Math.min(STEPS.length - 1, Math.floor(s / 5))]}… ${s}s`;
  }, 400);
  try { return await fn(); } finally { clearInterval(tick); }
}
$("#autoForm").onsubmit = async e => {
  e.preventDefault();
  if (autoSrc === "link") {
    const text = $("#linkText").value.trim();
    if (!text) { $("#upStatus").textContent = "Paste a link or a list of songs"; return; }
    $("#upGo").disabled = true; $("#upStatus").textContent = "Reading the list…";
    try {
      const body = {text, beats: +$("#upBeats").value, bpm: $("#upBpm").value || null};
      let job = await api("/api/imports", {method: "POST", json: body});
      if (job.needs_confirm) {
        if (!confirm(`“${job.name}” has ${job.count} songs. Chart all ${job.count}? That can take hours.`)) {
          $("#upStatus").textContent = "Cancelled. Paste a single song's link to chart just that song.";
          $("#upGo").disabled = false; return;
        }
        job = await api("/api/imports", {method: "POST", json: {...body, confirm: true}});
      }
      $("#autoDlg").close();
      toast(`${job.items.length} song${job.items.length === 1 ? "" : "s"} queued`);
      S.tab = "imports"; go("#/");
    } catch (err) { $("#upStatus").textContent = err.message; $("#upGo").disabled = false; }
    return;
  }
  const f = $("#file").files[0];
  if (!f) { $("#upStatus").textContent = "Pick a file first"; return; }
  const fd = new FormData();
  fd.append("file", f); fd.append("title", $("#upTitle").value); fd.append("beats", $("#upBeats").value);
  if ($("#upBpm").value) fd.append("bpm", $("#upBpm").value);
  $("#upGo").disabled = true;
  try {
    const res = await withTimer($("#upStatus"), () => api("/api/charts", {method: "POST", body: fd}));
    $("#autoDlg").close();
    go(`#/chart/${res.id}`);
    setTimeout(() => toast("Charted. Tap Edit to fix any bars."), 400);
  } catch (err) { $("#upStatus").textContent = "Error: " + err.message; $("#upGo").disabled = false; }
};

$("#blankBtn").onclick = () => { $("#blankForm").reset(); fillKeySelect($("#bKey"), {tonic: 0, mode: "major"}); $("#blankDlg").showModal(); };
$("#blankForm").onsubmit = async e => {
  e.preventDefault();
  const [t, m] = $("#bKey").value.split(":");
  const res = await api("/api/charts/blank", {method: "POST", json: {title: $("#bTitle").value, key: {tonic: +t, mode: m}, beats: +$("#bBeats").value}});
  $("#blankDlg").close();
  go(`#/chart/${res.id}`);
  setTimeout(() => { S.editing = true; selectBar(0, 0); }, 300);
};

$("#importFile").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  try {
    const data = JSON.parse(await f.text());
    if (data.type === "nchart-set") {
      const s = await api("/api/sets/import", {method: "POST", json: data});
      toast(`Imported set "${s.name}" (${s.charts.length} charts)`);
      go(`#/set/${s.id}`);
    } else {
      const res = await api("/api/charts/import", {method: "POST", json: data});
      go(`#/chart/${res.id}`); toast("Imported");
    }
  } catch (err) { toast("Couldn't import: " + err.message); }
  e.target.value = "";
};

async function shareFile(obj, name) {
  const file = new File([JSON.stringify(obj, null, 2)], name.replace(/[^\w\- .]+/g, ""), {type: "application/json"});
  if (navigator.canShare?.({files: [file]})) {
    try { await navigator.share({files: [file], title: name}); return; } catch {}
  }
  const a = h("a", {href: URL.createObjectURL(file), download: file.name});
  document.body.append(a); a.click(); a.remove();
}

$("#setShareBtn").onclick = async () => {
  const charts = await Promise.all(S.set.charts.map(id => api(`/api/charts/${id}`)));
  for (const c of charts) { delete c.id; delete c.has_audio; }
  await shareFile({type: "nchart-set", version: 1, name: S.set.name, charts}, `${S.set.name}.nset.json`);
};

// ---------------- imports ----------------
const ST_ICON = {queued: "·", downloading: "↓", charting: "♪", done: "✓", failed: "!", cancelled: "–"};
let pollTimer = null;
async function pollImports() {
  clearTimeout(pollTimer);
  let jobs = [];
  try { jobs = await api("/api/imports"); } catch { return; }
  const active = jobs.reduce((n, j) => n + j.items.filter(i => ["queued", "downloading", "charting"].includes(i.status)).length, 0);
  $("#impBadge").hidden = !active; $("#impBadge").textContent = active;
  if (!$("#libScreen").hidden && S.tab === "imports") renderImports(jobs);
  if (!$("#libScreen").hidden && active) {
    pollTimer = setTimeout(async () => {
      if (S.tab === "charts") { S.charts = await api("/api/charts"); renderChartList(); }
      pollImports();
    }, 2000);
  }
}

function renderImports(jobs) {
  const box = $("#impList"); box.innerHTML = "";
  if (!jobs.length) {
    box.append(h("div", {class: "empty-card"},
      h("p", {}, "Paste a YouTube or SoundCloud playlist, a Spotify playlist, or a list of songs into ✦ Auto Chart."),
      h("p", {class: "hint"}, "Each song downloads and charts in the background, and a playlist becomes a set in order.")));
    return;
  }
  for (const j of jobs) {
    const n = j.items.length, done = j.items.filter(i => i.status === "done").length;
    const failed = j.items.filter(i => i.status === "failed").length;
    const busy = j.items.some(i => ["queued", "downloading", "charting"].includes(i.status));
    const card = h("div", {class: "imp-card"},
      h("div", {class: "imp-head"},
        h("div", {class: "li-main"}, h("div", {class: "li-t", text: j.name}),
          h("div", {class: "li-s", text: `${done} of ${n} charted` + (failed ? ` · ${failed} failed` : "") + (busy ? "" : " · finished")})),
        j.set_id ? h("button", {class: "pill", onclick: () => go(`#/set/${j.set_id}`)}, "Open set") : null),
      h("div", {class: "progress"}, h("div", {style: `width:${Math.round(100 * done / Math.max(1, n))}%`})),
      h("ol", {class: "imp-items"}, j.items.map(it => h("li", {class: "st-" + it.status,
          onclick: it.chart_id ? () => go(`#/chart/${it.chart_id}`) : null},
        h("span", {class: "st-icon", text: ST_ICON[it.status] || "·"}),
        h("div", {class: "li-main"}, h("div", {class: "imp-title", text: it.title}),
          it.error ? h("div", {class: "imp-err", text: it.error}) : it.note ? h("div", {class: "li-s", text: it.note}) : null),
        h("span", {class: "st-text", text: it.status === "downloading" ? `${it.progress || 0}%` : it.status === "charting" ? "charting" : it.status === "queued" ? "waiting" : ""})))),
      h("div", {class: "imp-actions"},
        failed ? h("button", {onclick: async () => { await api(`/api/imports/${j.id}/retry`, {method: "POST"}); pollImports(); }}, `Retry ${failed} failed`) : null,
        busy ? h("button", {onclick: async () => { await api(`/api/imports/${j.id}/cancel`, {method: "POST"}); pollImports(); }}, "Stop") : null,
        !busy ? h("button", {class: "danger", onclick: async () => { await api(`/api/imports/${j.id}`, {method: "DELETE"}); pollImports(); }}, "Remove from list") : null));
    box.append(card);
  }
}

// ---------------- training ----------------
let trainTimer = null;
const pct = x => (x === undefined || x === null) ? "–" : Math.round(x * 1000) / 10 + "%";
async function renderTraining() {
  clearTimeout(trainTimer);
  let st, tr;
  try { [st, tr] = await Promise.all([api("/api/settings"), api("/api/training")]); } catch (e) { return; }
  const box = $("#trainBody"); box.innerHTML = "";
  const m = st.models;

  // engine card
  const engSeg = h("span", {class: "seg wide"}, ...[["auto", "Auto"], ["pro", "AI models"], ["classic", "Classic"]].map(([v, l]) =>
    h("button", {class: st.engine === v ? "on" : null, onclick: async () => { await api("/api/settings", {method: "PUT", json: {engine: v}}); renderTraining(); }}, l)));
  const ready = m.ready;
  const status = !m.torch ? "AI models aren't installed in this copy (the Mac app includes them)."
    : (m.btc && m.beat_this) ? "AI models are ready." : "AI models download automatically the first time (about 200 MB).";
  const stems = h("label", {class: "toggle"}, h("input", {type: "checkbox", checked: st.stems ? true : null,
      onchange: async e => { await api("/api/settings", {method: "PUT", json: {stems: e.target.checked}}); }}),
    h("span", {}, h("b", {}, "Separate the bass"), h("small", {}, "Better slash chords (G/B, 4/5). Adds 20–60 seconds per song.")));
  box.append(h("div", {class: "imp-card"},
    h("div", {class: "tg-title", text: "Charting engine"}), engSeg,
    h("p", {class: "hint", text: status + (st.engine === "auto" ? " Auto uses the AI models when they're ready." : "")}),
    ready ? stems : null));

  // verified songs
  const v = tr.verified;
  const usable = v.filter(c => c.has_audio || c.has_features).length;
  box.append(h("div", {class: "imp-card"},
    h("div", {class: "tg-title", text: `Verified songs · ${v.length}`}),
    v.length ? h("ul", {class: "imp-items"}, v.map(c => h("li", {class: "st-done", onclick: () => go(`#/chart/${c.id}`)},
        h("span", {class: "st-icon", text: "✓"}), h("div", {class: "li-main"}, h("div", {class: "imp-title", text: c.title}),
          !(c.has_audio || c.has_features) ? h("div", {class: "imp-err", text: "No audio, so it can't be used for learning"}) : null))))
      : h("p", {class: "hint", text: "None yet. Auto Chart a song, fix every bar, then open the chart's ⋯ menu and tap Mark as verified. 20–30 songs is a good start; 3 is the minimum."})));

  // reference songs (McGill Billboard)
  const R = tr.reference;
  if (R) {
    const left = R.available - R.done - R.failed;
    const rc = h("div", {class: "imp-card"},
      h("div", {class: "tg-title", text: `Reference songs · ${R.done} ready`}),
      h("p", {class: "hint", text: "Expert chord charts of about 740 Billboard hits (1958–1991), with key changes, 12/8 and odd bars marked. The app finds each recording on YouTube, checks the chart really lines up with it, and keeps only the chart and what the AI heard (no audio). About 1–2 minutes a song; your own imports always go first. Your charts still count for at least half of what it learns."}));
    if (R.running) {
      const cur = R.current;
      rc.append(h("p", {class: "hint", text: R.waiting_for_imports ? "Waiting for your imports to finish…"
          : cur ? `Now: ${cur.title} (${cur.artist}) · ${cur.step}` : "Starting…"}),
        h("p", {class: "hint", text: `${R.done} of ${R.wanted} done${R.failed ? ` · ${R.failed} skipped` : ""}`}),
        h("div", {class: "imp-actions"}, h("button", {onclick: async () => { await api("/api/reference/stop", {method: "POST"}); renderTraining(); }}, "Pause")));
    } else if (left > 0) {
      const add = n => async () => {
        try { await api("/api/reference/start", {method: "POST", json: {count: n}}); renderTraining(); } catch (e) { toast(e.message); } };
      rc.append(h("div", {class: "imp-actions"},
        ...[[25, "Add 25"], [100, "Add 100"], [left, `Add all (${left})`]].filter(([n], i) => i === 2 || n < left).map(([n, l]) =>
          h("button", {class: n === 25 ? "primary" : null, disabled: !ready ? true : null, onclick: add(n)}, l)),
        R.done ? h("button", {class: "danger", onclick: async () => { if (confirm("Delete all downloaded reference songs?")) { await api("/api/reference", {method: "DELETE"}); renderTraining(); } }}, "Remove") : null));
      if (R.failed) rc.append(h("p", {class: "hint", text: `${R.failed} skipped (no matching recording, or a different version than the one charted).`}));
    }
    if (R.recent && R.recent.length) {
      rc.append(h("ul", {class: "imp-items"}, R.recent.slice(0, 5).map(it => h("li", {class: it.status === "done" ? "st-done" : "st-failed"},
        h("span", {class: "st-icon", text: it.status === "done" ? "✓" : "✕"}),
        h("div", {class: "li-main"}, h("div", {class: "imp-title", text: `${it.title} · ${it.artist}`}),
          it.error ? h("div", {class: "imp-err", text: it.error}) : null)))));
    }
    box.append(rc);
    if (R.running) trainTimer = setTimeout(() => { if (!$("#libScreen").hidden && S.tab === "training") renderTraining(); }, 3000);
  }

  // learn
  const job = tr.job, L = tr.learned;
  const usableAll = usable + (R ? R.done : 0);
  const card = h("div", {class: "imp-card"}, h("div", {class: "tg-title", text: "Learn from your charts"}));
  if (job.running) {
    card.append(h("p", {class: "hint", text: "Learning… you can keep using the app."}),
      h("pre", {class: "trainlog", text: job.log.join("\n")}));
    trainTimer = setTimeout(() => { if (!$("#libScreen").hidden && S.tab === "training") renderTraining(); }, 2000);
  } else {
    card.append(h("p", {class: "hint", text: "Learns your progressions, corrects the chord types the models get wrong on your music, and tunes the decoder. Then it checks itself on songs it didn't train on."}),
      h("div", {class: "imp-actions"},
        h("button", {class: "primary", disabled: usableAll < 3 || !ready ? true : null, onclick: async () => {
          try { await api("/api/training/learn", {method: "POST"}); renderTraining(); } catch (e) { toast(e.message); } }},
          usableAll < 3 ? `Learn (need ${3 - usableAll} more)` : R && R.done ? "Learn from my charts + reference songs" : "Learn from my verified charts"),
        L ? h("button", {class: "danger", onclick: async () => { if (confirm("Forget everything learned and go back to the stock models?")) { await api("/api/training/reset", {method: "POST"}); renderTraining(); } }}, "Reset") : null));
    if (job.error) card.append(h("p", {class: "imp-err", text: job.error}));
  }
  if (L && L.report) {
    const r = L.report, hb = r.heldout_before, ha = r.heldout_after;
    const before = hb || r.before_all, after = ha || r.after_all;
    const rows = [["Chords (root + type family)", "chord"], ["Exact chord type", "exact"], ["Root", "root"],
                  ["Bass / slash", "bass"], ["The “1” (downbeats)", "downbeat"], ["Key (incl. key changes)", "key"],
                  ["Feel (straight / 12/8 / 3/4)", "meter"]];
    card.append(h("div", {class: "tg-title", text: `Last trained ${L.created} on ${L.trained_on} songs`}),
      h("table", {class: "report"}, h("tr", {}, h("th", {}, ""), h("th", {}, "Before"), h("th", {}, "After")),
        rows.filter(([, k]) => before[k] !== undefined).map(([label, k]) => {
          const d = (after[k] ?? 0) - (before[k] ?? 0);
          return h("tr", {}, h("td", {}, label), h("td", {}, pct(before[k])),
            h("td", {class: d > 0.005 ? "up" : d < -0.005 ? "down" : null}, pct(after[k])));
        })),
      h("p", {class: "hint", text: hb ? (r.own >= 5 ? "Scored on your own songs, each held out of its own training (cross-validated), so these are honest numbers."
          : "Scored on held-out songs (cross-validated). Until you have 5 verified charts of your own, most of these are reference songs.")
        : "Scored on the training songs themselves, which flatters it. With 5+ verified songs it also tests on held-out songs."}));
  }
  box.append(card);
}

// ---------------- dialogs: close buttons + backdrop ----------------
$$("dialog").forEach(d => {
  d.addEventListener("click", e => { if (e.target === d) d.close(); });
  d.querySelectorAll("[data-close]").forEach(b => b.onclick = () => d.close());
});

// ---------------- boot ----------------
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
document.body.classList.toggle("dark", prefs.dark === "on");
route();
