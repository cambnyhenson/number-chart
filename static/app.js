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
    S.sets = await api("/api/sets");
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
  renderChartList(); renderSetList();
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
    h("div", {class: "li-main"}, h("div", {class: "li-t", text: c.title}),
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
  S.chart.key.tonic = mod12(S.chart.key.tonic + n);
  for (const ln of S.chart.lines) for (const b of ln.bars) for (const c of b.chords) {
    if (c.root !== null) c.root = mod12(c.root + n);
    if (c.bass !== null && c.bass !== undefined) c.bass = mod12(c.bass + n);
  }
  fillKeySelect($("#keySel"), S.chart.key); renderChart(); save();
}
$("#tUp").onclick = () => transpose(1);
$("#tDown").onclick = () => transpose(-1);

$$("#modeSeg button").forEach(b => b.onclick = () => { prefs.mode = b.dataset.mode; savePrefs(); renderChart(); });
$("#editBtn").onclick = () => { S.editing = !S.editing; S.sel = null; renderChart(); };

// ---------------- rendering ----------------
const secName = lab => S.chart.sections[lab] ?? lab;
const barText = bar => bar.chords.map(c => chordText(c, S.chart.key, prefs.mode)).join(" ");

function chordEl(c) {
  return h("span", {class: "ch" + (c.mark ? " " + c.mark : "") + (c.root === null ? " nc" : "")},
    h("span", {class: "core", text: chordCore(c, S.chart.key, prefs.mode)}));
}

function barEl(bar, li, bi) {
  const isSel = S.sel && S.sel.li === li && S.sel.bi === bi;
  const inner = !bar.chords.length ? [h("span", {class: "ch empty"}, S.editing ? "·" : "")]
    : bar.chords.length === 1 ? [chordEl(bar.chords[0])]
    : [h("span", {class: "split"}, bar.chords.map(chordEl))];
  return h("div", {class: "bar" + (isSel ? " sel" : "") + (isSel && S.bad ? " bad" : ""),
    "data-bi": bi, onclick: S.editing ? () => selectBar(li, bi) : null}, inner);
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

  const meta = [`Key of ${keyName(c.key)}`, c.tempo ? `${Math.round(c.tempo)} bpm` : null, `${c.beats_per_bar}/4`]
    .filter(Boolean).join("  ·  ");
  sheet.append(h("div", {class: "sheet-head"},
    h("div", {}, h("div", {class: "st", text: c.title}), c.artist ? h("div", {class: "sa", text: c.artist}) : null),
    h("div", {class: "sm", text: meta})));

  // group consecutive lines by label into section blocks
  const blocks = [];
  c.lines.forEach((ln, li) => {
    const last = blocks.at(-1);
    if (last && last.label === ln.label) last.lis.push(li);
    else blocks.push({label: ln.label, lis: [li]});
  });

  const body = h("div", {class: "blocks"});
  for (const blk of blocks) {
    const tag = h("div", {class: "sec-tag", text: secName(blk.label),
      onclick: S.editing ? () => sectionDialog(blk.label) : null});
    const el = h("div", {class: "block"}, tag);
    const lis = blk.lis;
    for (let k = 0; k < lis.length;) {
      const li = lis[k], ln = c.lines[li];
      let reps = 1;
      if (!S.editing) {
        const sig = ln.bars.map(barText).join("|");
        while (k + reps < lis.length && c.lines[lis[k + reps]].bars.map(barText).join("|") === sig) reps++;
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
    h("span", {class: "hint"}, "Tap a bar to enter chords. Tap a section name to rename it. Tap the letter chip for line options.")));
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
  shared: [["/","◇","^","＋chord","N","⌫"], ["‹","›","+bar","−bar","Done"]],
};
const ROOT_KEYS = new Set(["1","2","3","4","5","6","7","C","D","E","F","G","A","B"]);

function selectBar(li, bi) {
  S.sel = {li, bi};
  S.buf = barText(S.chart.lines[li].bars[bi]);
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
      (["Done"].includes(k) ? " accent" : "") + (["‹","›","+bar","−bar","⌫"].includes(k) ? " nav" : ""),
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
    const parsed = parseBar(txt, S.chart.key, S.chart.beats_per_bar);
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
  $("#mTempo").value = c.tempo ? Math.round(c.tempo) : ""; $("#mBeats").value = String(c.beats_per_bar);
  $("#mNotes").value = c.notes || "";
  $("#mRe").disabled = !c.has_audio;
  $("#menuDlg").showModal();
};
$("#mTitle").oninput = e => { S.chart.title = e.target.value; $("#chartTitle").textContent = e.target.value; save(); };
$("#mArtist").oninput = e => { S.chart.artist = e.target.value; save(); };
$("#mTempo").oninput = e => { S.chart.tempo = +e.target.value || 0; save(); };
$("#mBeats").onchange = e => { S.chart.beats_per_bar = +e.target.value; save(); };
$("#mNotes").oninput = e => { S.chart.notes = e.target.value; save(); };
$("#menuDlg").addEventListener("close", () => renderChart());

$("#mPrint").onclick = () => { $("#menuDlg").close(); S.editing = false; S.sel = null; renderChart(); setTimeout(() => window.print(), 80); };
$("#mExport").onclick = async () => {
  const body = {...S.chart}; delete body.id; delete body.has_audio;
  const name = (S.chart.title || "chart").replace(/[^\w\- ]+/g, "") + ".nchart.json";
  const file = new File([JSON.stringify(body, null, 2)], name, {type: "application/json"});
  if (navigator.canShare?.({files: [file]})) {
    try { await navigator.share({files: [file], title: S.chart.title}); return; } catch {}
  }
  const a = h("a", {href: URL.createObjectURL(file), download: name});
  document.body.append(a); a.click(); a.remove();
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
$("#autoBtn").onclick = () => {
  $("#autoForm").reset(); $("#fileLabel").textContent = "Choose an audio file";
  $("#upStatus").textContent = ""; $("#upGo").disabled = false;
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
    const res = await api("/api/charts/import", {method: "POST", json: JSON.parse(await f.text())});
    go(`#/chart/${res.id}`); toast("Imported");
  } catch (err) { toast("Couldn't import: " + err.message); }
  e.target.value = "";
};

// ---------------- dialogs: close buttons + backdrop ----------------
$$("dialog").forEach(d => {
  d.addEventListener("click", e => { if (e.target === d) d.close(); });
  d.querySelectorAll("[data-close]").forEach(b => b.onclick = () => d.close());
});

// ---------------- boot ----------------
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
document.body.classList.toggle("dark", prefs.dark === "on");
route();
