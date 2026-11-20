// Number Chart UI
const $ = s => document.querySelector(s);
const uploadDlg = $("#uploadDlg"), reDlg = $("#reDlg"), player = $("#player");
let chart = null, chartId = null;
let mode = localStorage.getItem("nc-mode") || "numbers";
let view = "edit";
let saveTimer = null;

// ---------- API ----------
async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

async function loadLibrary() {
  const list = await api("/api/charts");
  const ul = $("#libList");
  ul.innerHTML = "";
  if (!list.length) ul.innerHTML = '<li class="muted">No charts yet</li>';
  for (const c of list) {
    const li = document.createElement("li");
    li.className = c.id === chartId ? "active" : "";
    li.innerHTML = `<div class="t"></div><div class="s"></div>`;
    li.querySelector(".t").textContent = c.title;
    li.querySelector(".s").textContent = [keyName(c.key), c.artist].filter(Boolean).join(" · ");
    li.onclick = () => openChart(c.id);
    ul.appendChild(li);
  }
}

async function openChart(id) {
  chart = await api(`/api/charts/${id}`);
  chartId = id;
  delete chart.id;
  location.hash = id;
  $("#empty").hidden = true;
  $("#editor").hidden = false;
  $("#title").value = chart.title;
  $("#artist").value = chart.artist || "";
  $("#notes").value = chart.notes || "";
  player.src = `/api/charts/${id}/audio`;
  fillKeySelect();
  render();
  loadLibrary();
}

function save() {
  $("#saveState").textContent = "Saving…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    try {
      await api(`/api/charts/${chartId}`, {method: "PUT",
        headers: {"Content-Type": "application/json"}, body: JSON.stringify(chart)});
      $("#saveState").textContent = "Saved";
      loadLibrary();
    } catch (e) { $("#saveState").textContent = "Save failed: " + e.message; }
  }, 500);
}

// ---------- Key / transpose ----------
function fillKeySelect() {
  const sel = $("#keySel");
  sel.innerHTML = "";
  for (const m of ["major", "minor"]) for (let t = 0; t < 12; t++) {
    const k = {tonic: t, mode: m};
    const o = new Option(keyName(k), `${t}:${m}`);
    sel.add(o);
  }
  sel.value = `${chart.key.tonic}:${chart.key.mode}`;
}

$("#keySel").onchange = e => {
  const [t, m] = e.target.value.split(":");
  chart.key = {tonic: +t, mode: m};
  render(); save();
};

function transpose(n) {
  chart.key.tonic = mod12(chart.key.tonic + n);
  for (const ln of chart.lines) for (const b of ln.bars) for (const c of b.chords) {
    if (c.root !== null) c.root = mod12(c.root + n);
    if (c.bass !== null && c.bass !== undefined) c.bass = mod12(c.bass + n);
  }
  fillKeySelect(); render(); save();
}
$("#tUp").onclick = () => transpose(1);
$("#tDown").onclick = () => transpose(-1);

// ---------- Toggles ----------
function setSeg(segId, attr, val) {
  document.querySelectorAll(`#${segId} button`).forEach(b => b.classList.toggle("on", b.dataset[attr] === val));
}
document.querySelectorAll("#modeSeg button").forEach(b => b.onclick = () => {
  mode = b.dataset.mode; localStorage.setItem("nc-mode", mode); setSeg("modeSeg", "mode", mode); render();
});
document.querySelectorAll("#viewSeg button").forEach(b => b.onclick = () => {
  view = b.dataset.view; setSeg("viewSeg", "view", view); render();
});
setSeg("modeSeg", "mode", mode);

$("#title").oninput = e => { chart.title = e.target.value; save(); };
$("#artist").oninput = e => { chart.artist = e.target.value; save(); };
$("#notes").oninput = e => { chart.notes = e.target.value; save(); };
$("#printBtn").onclick = () => { view = "chart"; setSeg("viewSeg", "view", view); render(); setTimeout(() => window.print(), 50); };
$("#delBtn").onclick = async () => {
  if (!confirm(`Delete "${chart.title}" and its audio?`)) return;
  await api(`/api/charts/${chartId}`, {method: "DELETE"});
  chart = null; chartId = null; location.hash = "";
  $("#editor").hidden = true; $("#empty").hidden = false;
  loadLibrary();
};

// ---------- Rendering ----------
const barText = bar => bar.chords.map(c => chordText(c, chart.key, mode)).join(" ");
const sectionName = label => chart.sections[label] ?? label;

function barEl(bar, li, bi) {
  const d = document.createElement("div");
  d.className = "bar";
  d.dataset.li = li; d.dataset.bi = bi;
  if (bar.chords.length > 1) {
    const g = document.createElement("span");
    g.className = "split";
    g.textContent = barText(bar);
    d.appendChild(g);
  } else {
    d.textContent = barText(bar);
    if (bar.chords[0]?.root === null) d.classList.add("nc");
  }
  return d;
}

function render() {
  const area = $("#chartArea");
  area.innerHTML = "";
  area.className = view === "chart" ? "chart-view" : "edit-view";

  const head = document.createElement("div");
  head.className = "chart-head";
  const bpb = chart.beats_per_bar;
  head.innerHTML = `<div class="ct"></div><div class="meta"></div>`;
  head.querySelector(".ct").textContent = chart.title + (chart.artist ? ` — ${chart.artist}` : "");
  head.querySelector(".meta").textContent = `Key of ${keyName(chart.key)}  ·  ${Math.round(chart.tempo)} bpm  ·  ${bpb}/4`;
  area.appendChild(head);

  view === "chart" ? renderChart(area) : renderEdit(area);
}

function renderChart(area) {
  const lines = chart.lines, form = [];
  let prev = null;
  for (let i = 0; i < lines.length;) {
    const ln = lines[i];
    const sig = ln.bars.map(barText).join("|");
    let reps = 1;
    while (i + reps < lines.length && lines[i + reps].label === ln.label &&
           lines[i + reps].bars.map(barText).join("|") === sig) reps++;
    if (ln.label !== prev) {
      const h = document.createElement("div");
      h.className = "sec";
      h.textContent = sectionName(ln.label);
      area.appendChild(h);
      form.push(sectionName(ln.label));
    }
    const row = document.createElement("div");
    row.className = "line";
    ln.bars.forEach((b, bi) => row.appendChild(barEl(b, i, bi)));
    if (reps > 1) {
      const x = document.createElement("div");
      x.className = "reps"; x.textContent = `x${reps}`;
      row.appendChild(x);
    }
    area.appendChild(row);
    prev = ln.label; i += reps;
  }
  const f = document.createElement("div");
  f.className = "form";
  f.textContent = "Form: " + form.join(" – ");
  area.appendChild(f);
}

function renderEdit(area) {
  let prev = null;
  chart.lines.forEach((ln, li) => {
    if (ln.label !== prev) {
      const h = document.createElement("div");
      h.className = "sec";
      const inp = document.createElement("input");
      inp.className = "sec-name";
      inp.value = sectionName(ln.label);
      inp.title = `Rename every "${ln.label}" section (e.g. Verse, Chorus)`;
      inp.onchange = () => { chart.sections[ln.label] = inp.value.trim() || ln.label; render(); save(); };
      h.appendChild(inp);
      area.appendChild(h);
    }
    prev = ln.label;

    const row = document.createElement("div");
    row.className = "line";

    const lab = document.createElement("input");
    lab.className = "lab";
    lab.value = ln.label;
    lab.title = "Phrase letter — lines with the same letter are the same section";
    lab.onchange = () => {
      const v = lab.value.trim().toUpperCase() || ln.label;
      ln.label = v;
      if (!(v in chart.sections)) chart.sections[v] = v;
      render(); save();
    };
    row.appendChild(lab);

    ln.bars.forEach((b, bi) => {
      const el = barEl(b, li, bi);
      el.onclick = () => editBar(el, li, bi);
      row.appendChild(el);
    });

    const add = document.createElement("button");
    add.className = "addbar"; add.textContent = "+"; add.title = "Add a bar";
    add.onclick = () => {
      ln.bars.push({t: null, chords: [{root: null, quality: "maj", bass: null, beats: chart.beats_per_bar}]});
      render(); save();
      editBar(document.querySelector(`.bar[data-li="${li}"][data-bi="${ln.bars.length - 1}"]`), li, ln.bars.length - 1);
    };
    row.appendChild(add);

    const acts = document.createElement("div");
    acts.className = "acts";
    const t0 = ln.bars.find(b => b.t !== null && b.t !== undefined)?.t;
    acts.append(
      btn("▶", "Play from this line", () => { if (t0 !== undefined) { player.currentTime = Math.max(0, t0 - 0.1); player.play(); } }, t0 === undefined),
      btn("⧉", "Duplicate line", () => { chart.lines.splice(li + 1, 0, structuredClone(ln)); render(); save(); }),
      btn("↵", "Insert empty line below", () => {
        chart.lines.splice(li + 1, 0, {label: ln.label, bars: Array.from({length: 4}, () =>
          ({t: null, chords: [{root: null, quality: "maj", bass: null, beats: chart.beats_per_bar}]}))});
        render(); save();
      }),
      btn("✕", "Delete line", () => { chart.lines.splice(li, 1); render(); save(); }),
    );
    row.appendChild(acts);
    area.appendChild(row);
  });

  const help = document.createElement("p");
  help.className = "help no-print";
  help.innerHTML = `Click a bar to change it. Type numbers (<code>4</code> <code>5/7</code> <code>2-</code> <code>b7</code> <code>1maj7</code>)
    or letters (<code>C</code> <code>G/B</code> <code>Em7</code>). Two chords in a bar: <code>2- 5</code>. <code>N</code> = no chord.
    Clear a bar and press Enter to delete it. Tab moves to the next bar.`;
  area.appendChild(help);
}

function btn(txt, title, fn, disabled = false) {
  const b = document.createElement("button");
  b.textContent = txt; b.title = title; b.onclick = fn; b.disabled = disabled;
  return b;
}

function editBar(el, li, bi) {
  if (!el) return;
  const bar = chart.lines[li].bars[bi];
  const inp = document.createElement("input");
  inp.className = "bar-input";
  inp.value = barText(bar);
  el.replaceWith(inp);
  inp.focus(); inp.select();
  let done = false;
  const commit = (next) => {
    if (done) return;
    const parsed = parseBar(inp.value, chart.key, chart.beats_per_bar);
    if (parsed === null) { inp.classList.add("bad"); inp.title = "Didn't understand that chord"; return; }
    done = true;
    if (parsed.length === 0) chart.lines[li].bars.splice(bi, 1);
    else bar.chords = parsed;
    if (chart.lines[li].bars.length === 0) chart.lines.splice(li, 1);
    render(); save();
    if (next) {
      const nb = document.querySelector(`.bar[data-li="${li}"][data-bi="${bi + 1}"]`) ||
                 document.querySelector(`.bar[data-li="${li + 1}"][data-bi="0"]`);
      if (nb) editBar(nb, +nb.dataset.li, +nb.dataset.bi);
    }
  };
  inp.onkeydown = e => {
    if (e.key === "Enter") { e.preventDefault(); commit(false); }
    else if (e.key === "Tab") { e.preventDefault(); commit(true); }
    else if (e.key === "Escape") { done = true; render(); }
    else inp.classList.remove("bad");
  };
  inp.onblur = () => { if (!done) { const p = parseBar(inp.value, chart.key, chart.beats_per_bar); p === null ? (done = true, render()) : commit(false); } };
}

// ---------- Playback highlight ----------
player.ontimeupdate = () => {
  if (!chart) return;
  const now = player.currentTime;
  let best = null;
  chart.lines.forEach((ln, li) => ln.bars.forEach((b, bi) => {
    if (b.t !== null && b.t !== undefined && b.t <= now + 0.05 && (!best || b.t >= best.t)) best = {t: b.t, li, bi};
  }));
  document.querySelectorAll(".bar.playing").forEach(e => e.classList.remove("playing"));
  if (best && !player.paused) {
    const el = document.querySelector(`.bar[data-li="${best.li}"][data-bi="${best.bi}"]`);
    if (el) { el.classList.add("playing"); }
  }
};

// ---------- Upload / re-analyze ----------
function openUpload() {
  $("#uploadForm").reset();
  $("#fileLabel").textContent = "Choose or drop an audio file";
  $("#upStatus").textContent = "";
  $("#upGo").disabled = false;
  uploadDlg.showModal();
}
$("#newBtn").onclick = openUpload;
$("#file").onchange = e => { const f = e.target.files[0]; if (f) $("#fileLabel").textContent = f.name; };
const drop = $("#drop");
drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = e => {
  e.preventDefault(); drop.classList.remove("over");
  $("#file").files = e.dataTransfer.files;
  $("#file").onchange({target: $("#file")});
};

async function withTimer(statusEl, label, fn) {
  const start = Date.now();
  const tick = setInterval(() => statusEl.textContent = `${label}… ${Math.round((Date.now() - start) / 1000)}s`, 500);
  try { return await fn(); } finally { clearInterval(tick); }
}

$("#uploadForm").onsubmit = async e => {
  e.preventDefault();
  const f = $("#file").files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append("file", f);
  fd.append("title", $("#upTitle").value);
  fd.append("beats", $("#upBeats").value);
  if ($("#upBpm").value) fd.append("bpm", $("#upBpm").value);
  $("#upGo").disabled = true;
  try {
    const res = await withTimer($("#upStatus"), "Listening", () => api("/api/charts", {method: "POST", body: fd}));
    uploadDlg.close();
    await openChart(res.id);
  } catch (err) {
    $("#upStatus").textContent = "Error: " + err.message;
    $("#upGo").disabled = false;
  }
};

$("#reBtn").onclick = () => {
  $("#reBeats").value = String(chart.beats_per_bar);
  $("#reBpm").value = "";
  $("#reStatus").textContent = "";
  reDlg.showModal();
};
$("#reForm").onsubmit = async e => {
  e.preventDefault();
  const fd = new FormData();
  fd.append("beats", $("#reBeats").value);
  if ($("#reBpm").value) fd.append("bpm", $("#reBpm").value);
  try {
    await withTimer($("#reStatus"), "Listening", () => api(`/api/charts/${chartId}/reanalyze`, {method: "POST", body: fd}));
    reDlg.close();
    openChart(chartId);
  } catch (err) { $("#reStatus").textContent = "Error: " + err.message; }
};

// ---------- Start ----------
loadLibrary().then(() => { if (location.hash.length > 1) openChart(location.hash.slice(1)).catch(() => {}); });
