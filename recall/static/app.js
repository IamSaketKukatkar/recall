/* Recall single-page UI. Plain JavaScript, no build step. */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const view = $("#view");
const BLANK = "_____";
const TYPE_LABELS = { mcq: "Multiple choice", cloze: "Fill in the blank", short: "Short answer", tf: "True or false" };
const GRADE_ORDER = ["again", "hard", "good", "easy"];
const GRADE_LABELS = { again: "Again", hard: "Hard", good: "Good", easy: "Easy" };

const state = {
  config: null,
  progress: null,
  decks: [],
  deckFilter: null,
  queue: [],
  index: 0,
  answered: null, // { correct, choice } once the current card is answered
  flipped: false,
  sessionDone: 0,
  sources: new Map(),
  drawerReturn: null,
  createTab: "paste",
  createFile: null,
  createSample: null,
};

/* ------------------------------------------------------------------ helpers */

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const body = await res.json(); if (body.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail); } catch (e) { /* not JSON */ }
    throw new Error(msg);
  }
  return res.json();
}

function icon(name) {
  const paths = {
    check: '<path d="M4.5 10.5l3.5 3.5 7.5-8"/>',
    x: '<path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/>',
    source: '<path d="M4 4.5h12M4 8.5h12M4 12.5h7"/><path d="M13 13.5l2 2 3-3.5"/>',
    arrow: '<path d="M4 10h11M11 5.5 15.5 10 11 14.5"/>',
    upload: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M4.5 15v3.5a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5V15"/>',
    book: '<path d="M5 4.5h9.5a2 2 0 0 1 2 2V20H7a2 2 0 0 1-2-2z"/><path d="M5 18a2 2 0 0 1 2-2h9.5"/>',
    spark: '<path d="M12 3.5v4M12 16.5v4M3.5 12h4M16.5 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    alert: '<path d="M12 4 21 19.5H3z"/><path d="M12 10v4M12 16.8v.2"/>',
    trophy: '<path d="M8 4.5h8v5a4 4 0 0 1-8 0z"/><path d="M8 6.5H5a3 3 0 0 0 3 3.5M16 6.5h3a3 3 0 0 1-3 3.5M12 13.5V17M8.5 20h7M10 17h4"/>',
    download: '<path d="M10 3.5v9M6 9l4 4 4-4M4 16.5h12"/>',
    trash: '<path d="M4.5 6h11M8 6V4.5h4V6M6 6l.8 10h6.4L14 6"/>',
    play: '<path d="M7 5l8 5-8 5z"/>',
    list: '<path d="M7.5 6h8M7.5 10h8M7.5 14h8M4.5 6h.1M4.5 10h.1M4.5 14h.1"/>',
  };
  const vb = ["upload", "book", "spark", "alert", "trophy"].includes(name) ? "0 0 24 24" : "0 0 20 20";
  return `<svg viewBox="${vb}" aria-hidden="true">${paths[name] || ""}</svg>`;
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { t.hidden = true; }, 2600);
}

function plural(n, word) { return `${n} ${word}${n === 1 ? "" : "s"}`; }
function pct(x) { return x == null ? "–" : `${Math.round(x * 100)}%`; }

function ring(value, total, big, small, id, size = 132) {
  const r = 52, c = 2 * Math.PI * r;
  const frac = total > 0 ? Math.min(1, value / total) : 0;
  return `<div class="ring" style="width:${size}px;height:${size}px" role="img" aria-label="${esc(big)} ${esc(small)}">
    <svg viewBox="0 0 120 120"><defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4f46e5"/><stop offset="1" stop-color="#2563eb"/></linearGradient></defs>
      <circle class="track" cx="60" cy="60" r="${r}"/>
      <circle class="meter" cx="60" cy="60" r="${r}" stroke="url(#${id})" style="stroke:url(#${id})" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${(c * (1 - frac)).toFixed(1)}"/>
    </svg>
    <div class="ring-label"><strong>${esc(big)}</strong><span>${esc(small)}</span></div>
  </div>`;
}

function promptHTML(card, revealed) {
  const parts = esc(card.prompt).split(BLANK);
  if (parts.length === 1) return parts[0];
  const fill = revealed ? `<span class="blank filled">${esc(card.answer)}</span>` : '<span class="blank" aria-label="blank"></span>';
  return parts.join(fill);
}

/* ------------------------------------------------------------------ theme */

function applyTheme(pref) {
  const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const root = document.documentElement;
  root.dataset.themePref = pref;
  root.dataset.theme = pref === "system" ? (dark ? "dark" : "light") : pref;
  document.querySelectorAll("[data-theme-choice]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.themeChoice === pref)));
}

function initTheme() {
  let pref = "system";
  try { pref = localStorage.getItem("recall-theme") || "system"; } catch (e) { /* storage blocked */ }
  applyTheme(pref);
  document.querySelectorAll("[data-theme-choice]").forEach((b) => b.addEventListener("click", () => {
    const p = b.dataset.themeChoice;
    try { localStorage.setItem("recall-theme", p); } catch (e) { /* ignore */ }
    applyTheme(p);
  }));
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if ((document.documentElement.dataset.themePref || "system") === "system") applyTheme("system");
  });
}

/* ------------------------------------------------------------------ routing */

function route() {
  const hash = location.hash || "#/study";
  const [path, query] = hash.slice(1).split("?");
  const params = new URLSearchParams(query || "");
  const name = path.replace(/^\//, "") || "study";
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (a.dataset.nav === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  closeDrawer(false);
  const views = { study: renderStudy, create: renderCreate, library: renderLibrary, progress: renderProgress };
  (views[name] || renderStudy)(params);
}

async function refreshProgress() {
  try {
    state.progress = await api("/api/progress");
    const chip = $("#streak-chip");
    chip.hidden = false;
    $("#streak-text").textContent = `${state.progress.streak}-day streak`;
  } catch (e) { /* the header chip is optional */ }
}

/* ------------------------------------------------------------------ study */

function skeletonCard() {
  return `<div class="qcard sk-card" aria-busy="true" aria-label="Loading questions">
    <div class="skeleton sk-line" style="width:30%"></div>
    <div class="skeleton sk-line" style="width:92%;height:24px"></div>
    <div class="skeleton sk-line" style="width:70%;height:24px"></div>
    <div class="skeleton sk-opt"></div><div class="skeleton sk-opt"></div><div class="skeleton sk-opt"></div>
  </div>`;
}

function errorState(msg, retry) {
  view.innerHTML = `<div class="state error" role="alert">
    <div class="art">${icon("alert")}</div>
    <h2>Something went wrong</h2><p>${esc(msg)}</p>
    <div class="state-actions"><button class="btn btn-primary" id="retry">Try again</button></div></div>`;
  $("#retry").addEventListener("click", retry);
}

async function renderStudy(params) {
  if (params.get("deck")) state.deckFilter = Number(params.get("deck"));
  view.innerHTML = `<div class="study-hero"><div class="ring skeleton" style="border-radius:50%"></div><div class="hero-text"><div class="skeleton sk-line" style="width:50%;height:28px"></div><div class="skeleton sk-line" style="width:70%;margin-top:12px"></div></div></div>${skeletonCard()}`;
  try {
    const q = state.deckFilter ? `?deck=${state.deckFilter}&limit=30` : "?limit=30";
    const [decks, study] = await Promise.all([api("/api/decks"), api(`/api/study${q}`), refreshProgress()]);
    state.decks = decks;
    state.queue = study.cards;
    state.index = 0;
    state.answered = null;
    state.flipped = false;
    state.sessionDone = 0;
  } catch (e) {
    return errorState(e.message, () => renderStudy(params));
  }
  drawStudy();
  const shot = params.get("shot");
  if (shot && state.queue.length) previewAnswer(shot === "source");
}

function heroHTML() {
  const p = state.progress || {};
  const done = p.reviewed_today || 0;
  const goal = done + (p.due_today || 0) + Math.min(p.new || 0, 10);
  const remaining = Math.max(0, state.queue.length - state.index);
  const opts = [`<option value="">All decks</option>`].concat(state.decks.map((d) =>
    `<option value="${d.id}" ${state.deckFilter === d.id ? "selected" : ""}>${esc(d.name)}</option>`)).join("");
  return `<section class="study-hero">
    ${ring(done, goal, `${done}/${goal}`, "today", "rg-study")}
    <div class="hero-text">
      <h1>${remaining ? "Ready when you are" : "You're all caught up"}</h1>
      <p>${remaining ? `${plural(remaining, "card")} in this session, scheduled with SM-2.` : "Nothing is due right now. New cards and reviews will appear here."}</p>
      <div class="stat-row">
        <span class="stat-pill"><b>${p.streak ?? 0}</b> day streak</span>
        <span class="stat-pill"><b>${p.due_today ?? 0}</b> due</span>
        <span class="stat-pill"><b>${pct(p.accuracy)}</b> accuracy</span>
      </div>
    </div>
  </section>
  ${state.decks.length > 1 ? `<div class="deck-picker"><label for="deck-select">Studying</label><select class="select" id="deck-select">${opts}</select></div>` : ""}`;
}

function drawStudy() {
  if (!state.decks.length) {
    view.innerHTML = `<div class="state">
      <div class="art">${icon("book")}</div>
      <h2>Make your first deck</h2>
      <p>Paste your notes or upload a chapter. Recall writes practice questions and checks every one against the sentence it came from.</p>
      <div class="state-actions"><a class="btn btn-primary" href="#/create">${icon("arrow")} Create a deck</a></div></div>`;
    return;
  }
  const card = state.queue[state.index];
  let body;
  if (!card) {
    body = `<div class="state done">
      <div class="art">${icon("trophy")}</div>
      <h2>${state.sessionDone ? "Session complete" : "All caught up"}</h2>
      <p>${state.sessionDone ? `You reviewed ${plural(state.sessionDone, "card")}. SM-2 has scheduled each one for when you are about to forget it.` : "No cards are due. Come back tomorrow, or add another chapter."}</p>
      <div class="state-actions"><a class="btn" href="#/progress">See progress</a><a class="btn btn-primary" href="#/create">Add a chapter</a></div></div>`;
  } else {
    body = cardHTML(card);
  }
  view.innerHTML = heroHTML() + body;
  const sel = $("#deck-select");
  if (sel) sel.addEventListener("change", () => { state.deckFilter = sel.value ? Number(sel.value) : null; location.hash = state.deckFilter ? `#/study?deck=${state.deckFilter}` : "#/study"; });
  if (card) bindCard(card);
}

function cardHTML(card) {
  const total = state.queue.length;
  const a = state.answered;
  const isChoice = card.type === "mcq" || card.type === "tf";
  const status = card.reps === 0 && !card.due ? "New" : `Review · every ${plural(card.interval, "day")}`;
  let interaction = "";
  if (isChoice) {
    const opts = card.type === "tf" ? ["True", "False"] : card.options;
    interaction = `<div class="options ${card.type === "tf" ? "tf" : ""}" role="group" aria-label="Answer options">` + opts.map((o, i) => {
      let cls = "";
      if (a) {
        if (o === card.answer) cls = "is-correct";
        else if (o === a.choice) cls = "is-wrong";
        else cls = "is-dim";
      }
      const mark = a ? (o === card.answer ? icon("check") : o === a.choice ? icon("x") : "") : "";
      return `<button class="option ${cls}" data-choice="${esc(o)}" ${a ? "disabled" : ""}><span class="key">${i + 1}</span><span>${esc(o)}</span><span class="mark">${mark}</span></button>`;
    }).join("") + "</div>";
    if (a) {
      interaction += `<div class="feedback ${a.correct ? "good" : "bad"}" role="status">
        <div><strong>${a.correct ? "Correct" : "Not quite"}</strong><div>${a.correct ? "Nicely recalled." : `The answer is <b>${esc(card.answer)}</b>.`}</div></div>
        <div class="feedback-actions"><button class="btn btn-sm" id="show-source">${icon("source")} Source</button><button class="btn btn-sm btn-primary" id="next">Next ${icon("arrow")}</button></div></div>`;
    }
  } else if (!state.flipped) {
    interaction = `<button class="btn btn-primary" id="flip">Show answer <kbd>Space</kbd></button>`;
  } else {
    interaction = `<div class="flash-answer flip-in" role="status"><p class="eyebrow">Answer</p><p>${esc(card.answer)}</p></div>
      <div><p class="eyebrow" style="margin-bottom:8px">How well did you remember it?</p>
      <div class="grades" role="group" aria-label="Grade your recall">${GRADE_ORDER.map((g, i) => `<button class="grade" data-grade="${g}"><span class="key">${i + 1}</span>${GRADE_LABELS[g]}<small>${card.intervals ? plural(card.intervals[g], "day") : ""}</small></button>`).join("")}</div></div>`;
  }
  const hints = isChoice
    ? (a ? `<span><kbd>Space</kbd> next</span><span><kbd>S</kbd> source</span>` : `<span><kbd>1</kbd>–<kbd>${card.type === "tf" ? 2 : 4}</kbd> answer</span>`)
    : (state.flipped ? `<span><kbd>1</kbd>–<kbd>4</kbd> grade</span><span><kbd>S</kbd> source</span>` : `<span><kbd>Space</kbd> flip</span>`);
  return `<div class="session-meta"><span>Card ${state.index + 1} of ${total}</span><div class="bar session-bar" aria-hidden="true"><i style="width:${(100 * state.index / total).toFixed(1)}%"></i></div></div>
  <div class="card-stage"><article class="qcard" aria-labelledby="qprompt">
    <div class="qcard-top"><div class="chips"><span class="chip chip-accent">${TYPE_LABELS[card.type]}</span><span class="chip">${esc(card.topic)}</span></div><span class="chip" title="Spaced repetition status">${esc(status)}</span></div>
    ${card.type === "tf" ? '<p class="tf-label">True or false?</p>' : ""}
    <h2 class="prompt" id="qprompt">${promptHTML(card, (a && card.type === "mcq") || (state.flipped && card.type === "cloze"))}</h2>
    ${interaction}
    <div class="card-foot"><div class="hints" aria-hidden="true">${hints}</div>
      <button class="link-btn" id="peek-source" type="button">${icon("source")} ${a || state.flipped ? "View cited sentence" : "Peek at source"}</button></div>
  </article></div>`;
}

function bindCard(card) {
  view.querySelectorAll(".option[data-choice]").forEach((b) => b.addEventListener("click", () => answerChoice(b.dataset.choice)));
  view.querySelectorAll(".grade").forEach((b) => b.addEventListener("click", () => gradeCard(b.dataset.grade)));
  const flip = $("#flip"); if (flip) flip.addEventListener("click", flipCard);
  const next = $("#next"); if (next) { next.addEventListener("click", nextCard); next.focus({ preventScroll: true }); }
  const ss = $("#show-source"); if (ss) ss.addEventListener("click", () => openSource(card));
  $("#peek-source").addEventListener("click", () => openSource(card));
}

async function answerChoice(choice, record = true) {
  const card = state.queue[state.index];
  if (!card || state.answered) return;
  const correct = choice === card.answer;
  state.answered = { choice, correct };
  drawStudy();
  if (!record) return;
  try {
    const res = await api("/api/review", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question_id: card.id, correct }) });
    state.progress = res.progress;
    state.sessionDone += 1;
  } catch (e) { toast(`Could not save the review: ${e.message}`); }
}

function flipCard() {
  if (state.flipped) return;
  state.flipped = true;
  drawStudy();
  const article = view.querySelector(".qcard");
  if (article) { article.tabIndex = -1; article.focus({ preventScroll: true }); }
}

async function gradeCard(grade) {
  const card = state.queue[state.index];
  if (!card || !state.flipped) return;
  try {
    const res = await api("/api/review", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question_id: card.id, grade }) });
    state.progress = res.progress;
    state.sessionDone += 1;
  } catch (e) { toast(`Could not save the review: ${e.message}`); return; }
  nextCard();
}

function nextCard() {
  state.index += 1;
  state.answered = null;
  state.flipped = false;
  if (state.progress) $("#streak-text").textContent = `${state.progress.streak}-day streak`;
  drawStudy();
}

/* Deep link used for screenshots: show the first card answered without saving a review. */
function previewAnswer(withSource) {
  const card = state.queue[state.index];
  if (card.type === "mcq" || card.type === "tf") answerChoice(card.answer, false);
  else { state.flipped = true; drawStudy(); }
  if (withSource) openSource(card);
}

/* ------------------------------------------------------------------ source drawer */

async function openSource(card) {
  state.drawerReturn = document.activeElement;
  const drawer = $("#drawer"), scrim = $("#scrim");
  $("#drawer-title").textContent = card.deck || "Source";
  $("#drawer-body").innerHTML = '<div class="skeleton sk-line" style="width:80%"></div>';
  const checks = (card.checks || []).filter((c) => c.passed);
  const labels = (state.config && state.config.checks) || {};
  $("#drawer-checks").innerHTML = checks.length
    ? checks.map((c) => `<span class="check-chip">${icon("check")} ${esc(labels[c.name] || c.name)}</span>`).join("")
    : "";
  drawer.hidden = false; scrim.hidden = false;
  document.body.style.overflow = "hidden";
  $("#drawer-close").focus({ preventScroll: true });
  try {
    let src = state.sources.get(card.deck_id);
    if (!src) { src = await api(`/api/decks/${card.deck_id}/source`); state.sources.set(card.deck_id, src); }
    $("#drawer-body").innerHTML = renderSourceText(src.text, card.source_start, card.source_end);
    const mark = $("#drawer-body mark.cite");
    if (mark) mark.scrollIntoView({ block: "center" });
  } catch (e) {
    $("#drawer-body").innerHTML = `<p role="alert">Could not load the source: ${esc(e.message)}</p>`;
  }
}

function renderSourceText(text, start, end) {
  const before = text.slice(0, start), cite = text.slice(start, end), after = text.slice(end);
  const html = esc(before) + "\u0000" + esc(cite) + "\u0001" + esc(after);
  return html.split(/\n\s*\n/).map((block) => {
    const b = block.trim();
    if (!b) return "";
    const m = b.match(/^(#{1,6})\s+(.*)$/s);
    const inner = (m ? m[2] : b).replace("\u0000", '<mark class="cite" id="cite">').replace("\u0001", "</mark>");
    if (m && m[1].length === 1) return "";  // document title is already in the header
    return m ? `<h3>${inner}</h3>` : `<p>${inner.replace(/\n/g, " ")}</p>`;
  }).join("");
}

function closeDrawer(restoreFocus = true) {
  const drawer = $("#drawer");
  if (drawer.hidden) return;
  drawer.hidden = true; $("#scrim").hidden = true;
  document.body.style.overflow = "";
  if (restoreFocus && state.drawerReturn && document.contains(state.drawerReturn)) state.drawerReturn.focus({ preventScroll: true });
}

/* ------------------------------------------------------------------ create */

async function renderCreate() {
  let samples = [];
  try { samples = await api("/api/samples"); } catch (e) { /* samples are optional */ }
  const llm = state.config && state.config.llm_available;
  const tab = state.createTab;
  view.innerHTML = `<header class="page-head"><div><h1>Create a deck</h1><p>Every question is checked against the sentence it cites. Anything the source cannot prove is dropped, with the reason.</p></div></header>
  <form class="panel" id="create-form" novalidate style="display:flex;flex-direction:column;gap:20px">
    <div class="segmented" role="tablist" aria-label="Source">
      ${[["paste", "Paste notes"], ["upload", "Upload file"], ["sample", "Sample chapter"]].map(([id, label]) => `<button type="button" role="tab" data-tab="${id}" aria-selected="${tab === id}">${label}</button>`).join("")}
    </div>
    <div id="tab-panel">${createTabHTML(tab, samples)}</div>
    <div class="form-grid">
      <div class="field"><span class="label" id="types-label">Question types</span>
        <div class="toggle-chips" role="group" aria-labelledby="types-label">
          ${Object.entries(TYPE_LABELS).map(([id, label]) => `<button type="button" class="toggle-chip" data-type="${id}" aria-pressed="true"><span class="tick"></span>${label}</button>`).join("")}
        </div></div>
      <div class="field"><label for="count">Questions: <b id="count-out">12</b></label><input type="range" id="count" min="4" max="40" step="1" value="12">
        <span class="hint">Recall stops early if the notes cannot support more.</span></div>
    </div>
    <div class="field"><label for="deck-name">Deck name <span class="hint">(optional)</span></label><input class="input" id="deck-name" maxlength="80" placeholder="Taken from the first heading if empty"></div>
    <div class="switch-row"><input type="checkbox" id="use-llm" ${llm ? "" : "disabled"}><label for="use-llm">Also ask the optional LLM for more natural questions <span class="hint">${llm ? "(they pass the same verifier)" : "(not configured: set RECALL_LLM_BASE_URL and RECALL_LLM_MODEL)"}</span></label></div>
    <div class="form-actions"><span class="hint" id="form-error" role="alert"></span><button class="btn btn-primary" type="submit" id="generate">${icon("spark")} Generate questions</button></div>
  </form>
  <div id="create-result"></div>`;
  bindCreate(samples);
}

function createTabHTML(tab, samples) {
  if (tab === "upload") {
    const f = state.createFile;
    return `<label class="dropzone" id="dropzone" for="file-input">${icon("upload")}
      <strong>${f ? esc(f.name) : "Drop a chapter here, or choose a file"}</strong>
      <span>${f ? `${(f.size / 1024).toFixed(0)} KB` : "PDF, DOCX, Markdown or text, up to 20 MB"}</span></label>
      <input type="file" id="file-input" accept=".pdf,.docx,.md,.markdown,.txt" class="sr-only">`;
  }
  if (tab === "sample") {
    if (!samples.length) return `<p class="hint">No bundled samples found.</p>`;
    return `<div class="sample-grid" role="group" aria-label="Sample chapters">${samples.map((s) => `<button type="button" class="sample" data-sample="${esc(s.slug)}" aria-pressed="${state.createSample === s.slug}"><strong>${esc(s.title)}</strong><small>${s.words} words · written for Recall</small></button>`).join("")}</div>`;
  }
  return `<div class="field"><label for="notes">Your notes</label><textarea id="notes" placeholder="Paste a chapter, lecture notes or a summary. Markdown headings (## Topic) become topics for tracking weak areas."></textarea></div>`;
}

function bindCreate(samples) {
  const form = $("#create-form");
  form.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => {
    state.createTab = b.dataset.tab;
    form.querySelectorAll("[data-tab]").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
    $("#tab-panel").innerHTML = createTabHTML(state.createTab, samples);
    bindTabPanel(samples);
  }));
  bindTabPanel(samples);
  form.querySelectorAll(".toggle-chip").forEach((b) => b.addEventListener("click", () => b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"))));
  const count = $("#count");
  count.addEventListener("input", () => { $("#count-out").textContent = count.value; });
  form.addEventListener("submit", (e) => { e.preventDefault(); submitCreate(); });
}

function bindTabPanel(samples) {
  const input = $("#file-input");
  if (input) {
    input.addEventListener("change", () => { state.createFile = input.files[0] || null; $("#tab-panel").innerHTML = createTabHTML("upload", samples); bindTabPanel(samples); });
    const dz = $("#dropzone");
    ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
    dz.addEventListener("drop", (e) => {
      const f = e.dataTransfer.files[0];
      if (f) { state.createFile = f; $("#tab-panel").innerHTML = createTabHTML("upload", samples); bindTabPanel(samples); }
    });
  }
  document.querySelectorAll(".sample[data-sample]").forEach((b) => b.addEventListener("click", () => {
    state.createSample = b.dataset.sample;
    document.querySelectorAll(".sample[data-sample]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  }));
}

async function submitCreate() {
  const err = $("#form-error");
  err.textContent = "";
  const fd = new FormData();
  if (state.createTab === "paste") {
    const text = $("#notes").value.trim();
    if (text.length < 80) { err.textContent = "Paste at least a paragraph of notes."; $("#notes").focus(); return; }
    fd.append("text", text);
  } else if (state.createTab === "upload") {
    if (!state.createFile) { err.textContent = "Choose a file first."; return; }
    fd.append("file", state.createFile);
  } else {
    if (!state.createSample) { err.textContent = "Pick a sample chapter."; return; }
    fd.append("sample", state.createSample);
  }
  const types = [...document.querySelectorAll(".toggle-chip[aria-pressed='true']")].map((b) => b.dataset.type);
  if (!types.length) { err.textContent = "Pick at least one question type."; return; }
  fd.append("types", types.join(","));
  fd.append("count", $("#count").value);
  fd.append("name", $("#deck-name").value);
  fd.append("use_llm", $("#use-llm").checked ? "true" : "false");
  const btn = $("#generate");
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner" aria-hidden="true"></span> Generating and verifying…';
  const out = $("#create-result");
  out.innerHTML = `<div class="panel" aria-busy="true"><div class="skeleton sk-line" style="width:40%;height:28px"></div><div class="skeleton sk-opt" style="margin-top:14px"></div><div class="skeleton sk-opt" style="margin-top:10px"></div></div>`;
  try {
    const res = await api("/api/generate", { method: "POST", body: fd });
    state.sources.clear();
    out.innerHTML = resultHTML(res);
    out.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  } catch (e) {
    out.innerHTML = `<div class="state error" role="alert"><div class="art">${icon("alert")}</div><h2>Could not generate questions</h2><p>${esc(e.message)}</p></div>`;
  } finally {
    btn.disabled = false;
    btn.innerHTML = `${icon("spark")} Generate questions`;
  }
}

function questionItem(q, rejected) {
  const opts = q.type === "mcq" && q.options.length ? `<div class="a">Options: ${q.options.map(esc).join(" · ")}</div>` : "";
  const reasons = rejected ? `<ul class="reasons">${q.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : "";
  return `<li class="qitem ${rejected ? "rejected" : ""}">
    <div class="chips"><span class="chip ${rejected ? "" : "chip-accent"}">${TYPE_LABELS[q.type] || esc(q.type)}</span>${q.origin === "llm" ? '<span class="chip">LLM</span>' : ""}${q.topic ? `<span class="chip">${esc(q.topic)}</span>` : ""}</div>
    <div class="q">${esc(q.prompt).replace(BLANK, "<u>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</u>")}</div>${opts}
    <div class="a">Answer: <b>${esc(q.answer)}</b></div>
    <div class="src">${esc(q.source_text)}</div>${reasons}</li>`;
}

function resultHTML(res) {
  const s = res.stats;
  const warn = res.llm_error ? `<p class="hint" role="alert">The optional LLM failed, so only rule-based questions were used (${esc(res.llm_error)}).</p>` : "";
  if (!res.accepted.length) {
    return `<div class="state"><div class="art">${icon("alert")}</div><h2>No question passed the verifier</h2>
      <p>The notes may be too short, or written in a way the offline generator cannot use. Try longer notes with full sentences.</p></div>
      ${res.rejected.length ? `<details class="panel rej"><summary>Rejected candidates (${res.rejected.length})</summary><ul class="qlist" style="margin-top:12px">${res.rejected.map((q) => questionItem(q, true)).join("")}</ul></details>` : ""}`;
  }
  return `<section class="panel" style="display:flex;flex-direction:column;gap:16px">
    <div class="result-summary">
      <div class="big-count"><strong>${s.accepted}</strong><span>verified questions</span></div>
      <span class="chip">${s.rejected} rejected by the verifier</span>
      <div style="margin-left:auto" class="deck-actions">${res.deck_id ? `<a class="btn btn-primary" href="#/study?deck=${res.deck_id}">${icon("play")} Study “${esc(res.name)}”</a>` : ""}</div>
    </div>${warn}
    <ul class="qlist">${res.accepted.map((q) => questionItem(q, false)).join("")}</ul>
    ${res.rejected.length ? `<details class="rej"><summary>Why ${plural(res.rejected.length, "candidate")} ${res.rejected.length === 1 ? "was" : "were"} dropped</summary><ul class="qlist" style="margin-top:12px">${res.rejected.map((q) => questionItem(q, true)).join("")}</ul></details>` : ""}
  </section>`;
}

/* ------------------------------------------------------------------ library */

async function renderLibrary(params = new URLSearchParams()) {
  view.innerHTML = `<header class="page-head"><div><h1>Library</h1><p>Your decks, their verified questions and what the verifier rejected.</p></div></header>${skeletonCard()}`;
  let decks;
  try { decks = await api("/api/decks"); } catch (e) { return errorState(e.message, () => renderLibrary(params)); }
  state.decks = decks;
  if (!decks.length) {
    view.innerHTML = `<header class="page-head"><div><h1>Library</h1></div></header><div class="state"><div class="art">${icon("book")}</div><h2>No decks yet</h2><p>Create a deck from your notes, a PDF or DOCX chapter, or one of the bundled samples.</p><div class="state-actions"><a class="btn btn-primary" href="#/create">Create a deck</a></div></div>`;
    return;
  }
  const legend = Object.entries(TYPE_LABELS).map(([id, l]) => `<span><i class="t-${id}"></i>${l}</span>`).join("");
  view.innerHTML = `<header class="page-head"><div><h1>Library</h1><p>${plural(decks.length, "deck")} · ${plural(decks.reduce((a, d) => a + d.questions, 0), "verified question")}</p></div>
    <a class="btn" href="/api/export.csv" download>${icon("download")} Export all to Anki</a></header>
    <div class="legend" aria-hidden="true">${legend}</div>
    <div class="deck-list">${decks.map(deckHTML).join("")}</div>`;
  view.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async () => {
    const d = decks.find((x) => x.id === Number(b.dataset.delete));
    if (!confirm(`Delete “${d.name}” and its study history? This cannot be undone.`)) return;
    try { await api(`/api/decks/${d.id}`, { method: "DELETE" }); toast("Deck deleted"); renderLibrary(); } catch (e) { toast(e.message); }
  }));
  view.querySelectorAll("[data-questions]").forEach((b) => b.addEventListener("click", () => toggleQuestions(b)));
  // Deep link (#/library?open=ID) expands one deck with its rejected candidates visible.
  const open = view.querySelector(`[data-questions="${Number(params.get("open"))}"]`);
  if (open) {
    await toggleQuestions(open);
    const rej = $(`#qs-${open.dataset.questions} details.rej`);
    if (rej) {
      rej.open = true;
      // "&only=rejected" shows just the verifier's rejections (used for the README screenshot).
      if (params.get("only") === "rejected") rej.previousElementSibling.hidden = true;
    }
  }
}

function deckHTML(d) {
  const by = d.stats.by_type || {};
  const total = Object.values(by).reduce((a, b) => a + b, 0) || 1;
  const bar = Object.keys(TYPE_LABELS).map((t) => by[t] ? `<i class="t-${t}" style="width:${(100 * by[t] / total).toFixed(1)}%" title="${TYPE_LABELS[t]}: ${by[t]}"></i>` : "").join("");
  const date = new Date(d.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  return `<article class="panel deck">
    <div class="deck-head"><div><h2>${esc(d.name)}</h2><p>${esc(d.source_name)} · ${date} · ${plural(d.questions, "question")} · ${d.rejected} rejected</p></div>
      <div class="deck-actions">
        <a class="btn btn-sm btn-primary" href="#/study?deck=${d.id}">${icon("play")} Study</a>
        <button class="btn btn-sm" data-questions="${d.id}" aria-expanded="false" aria-controls="qs-${d.id}">${icon("list")} Questions</button>
        <a class="btn btn-sm" href="/api/decks/${d.id}/export.csv" download>${icon("download")} Anki CSV</a>
        <button class="btn btn-sm btn-ghost btn-danger" data-delete="${d.id}" aria-label="Delete ${esc(d.name)}">${icon("trash")}</button>
      </div></div>
    <div class="typebar" role="img" aria-label="Question types">${bar}</div>
    <div id="qs-${d.id}" hidden></div>
  </article>`;
}

async function toggleQuestions(btn) {
  const box = $(`#qs-${btn.dataset.questions}`);
  const open = btn.getAttribute("aria-expanded") === "true";
  btn.setAttribute("aria-expanded", String(!open));
  if (open) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = '<div class="skeleton sk-opt"></div>';
  try {
    const d = await api(`/api/decks/${btn.dataset.questions}`);
    box.innerHTML = `<ul class="qlist">${d.questions.map((q) => questionItem(q, false)).join("")}</ul>
      ${d.rejected.length ? `<details class="rej" style="margin-top:12px"><summary>Rejected by the verifier (${d.rejected.length})</summary><ul class="qlist" style="margin-top:12px">${d.rejected.map((q) => questionItem(q, true)).join("")}</ul></details>` : ""}`;
  } catch (e) { box.innerHTML = `<p role="alert">${esc(e.message)}</p>`; }
}

/* ------------------------------------------------------------------ progress */

async function renderProgress() {
  view.innerHTML = `<header class="page-head"><div><h1>Progress</h1></div></header>${skeletonCard()}`;
  let p;
  try { await refreshProgress(); p = state.progress; if (!p) throw new Error("No progress data"); } catch (e) { return errorState(e.message, renderProgress); }
  if (!p.cards) {
    view.innerHTML = `<header class="page-head"><div><h1>Progress</h1></div></header><div class="state"><div class="art">${icon("trophy")}</div><h2>Nothing to track yet</h2><p>Create a deck and answer a few cards. Your streak, retention and weak topics will show up here.</p><div class="state-actions"><a class="btn btn-primary" href="#/create">Create a deck</a></div></div>`;
    return;
  }
  const maxDay = Math.max(1, ...p.activity.map((a) => a.reviews));
  const days = p.activity.map((a) => {
    const d = new Date(a.day + "T00:00:00");
    const h = (100 * a.reviews / maxDay).toFixed(1), ok = a.reviews ? (100 * a.correct / a.reviews).toFixed(1) : 0;
    return `<div class="col" title="${a.day}: ${a.reviews} reviews, ${a.correct} correct"><div class="b" style="height:${a.reviews ? h : 3}%"><div class="ok" style="height:${ok}%"></div></div><span class="d">${d.toLocaleDateString(undefined, { weekday: "narrow" })}</span></div>`;
  }).join("");
  const topicRow = (t, weak) => `<div class="topic-row"><div class="t"><b>${esc(t.topic)}</b><small>${esc(t.deck)} · ${plural(t.reviews, "review")} · ${plural(t.lapses, "lapse")}</small></div>
    <div class="bar ${weak ? "weak" : ""}" role="img" aria-label="${pct(t.accuracy)} correct"><i style="width:${t.accuracy == null ? 0 : (100 * t.accuracy).toFixed(0)}%"></i></div><span class="pct">${pct(t.accuracy)}</span></div>`;
  view.innerHTML = `<header class="page-head"><div><h1>Progress</h1><p>${state.config && state.config.demo ? "Demo data: the history below comes from a simulated learner." : "Everything here is computed from your own reviews."}</p></div>
    <a class="btn" href="/api/export.csv" download>${icon("download")} Export to Anki</a></header>
  <section class="progress-hero">
    ${ring(p.cards - p.new, p.cards, pct(p.cards ? (p.cards - p.new) / p.cards : 0), "of cards studied", "rg-prog", 150)}
    <div class="stat-grid">
      <div class="stat"><b>${p.streak}</b><span>day streak</span></div>
      <div class="stat"><b>${p.reviewed_today}</b><span>reviewed today</span></div>
      <div class="stat"><b>${p.due_today}</b><span>due now</span></div>
      <div class="stat"><b>${pct(p.accuracy)}</b><span>correct overall</span></div>
      <div class="stat"><b>${p.new}</b><span>new</span></div>
      <div class="stat"><b>${p.learning}</b><span>learning</span></div>
      <div class="stat"><b>${p.mastered}</b><span>mastered (21+ days)</span></div>
      <div class="stat"><b>${p.reviews}</b><span>total reviews</span></div>
    </div>
  </section>
  <section class="panel"><div class="section-title"><h2>Last 14 days</h2><p>Bar height is reviews; the filled part is correct answers.</p></div><div class="activity">${days}</div></section>
  <section class="panel"><div class="section-title"><h2>Weak topics</h2><p>Topics under 80% correct with at least two reviews.</p></div>
    ${p.weak_topics.length ? p.weak_topics.map((t) => topicRow(t, true)).join("") : '<p class="hint">No weak topics yet. Keep reviewing and they will show up here.</p>'}
    ${p.weak_topics.length ? `<div style="margin-top:14px"><a class="btn btn-sm" href="#/study">${icon("play")} Review due cards</a></div>` : ""}</section>
  <section class="panel"><div class="section-title"><h2>All topics</h2><p>${plural(p.topics.length, "topic")} across your decks.</p></div>
    ${p.topics.map((t) => topicRow(t, false)).join("")}</section>`;
}

/* ------------------------------------------------------------------ keyboard */

function onKey(e) {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const tag = (e.target.tagName || "").toLowerCase();
  if (["input", "textarea", "select"].includes(tag)) return;
  const drawerOpen = !$("#drawer").hidden;
  if (e.key === "Escape" && drawerOpen) { e.preventDefault(); closeDrawer(); return; }
  if (!(location.hash || "#/study").startsWith("#/study")) return;
  const card = state.queue[state.index];
  if (!card) return;
  const isChoice = card.type === "mcq" || card.type === "tf";
  if (e.key >= "1" && e.key <= "4") {
    const n = Number(e.key) - 1;
    if (isChoice && !state.answered) {
      const opts = card.type === "tf" ? ["True", "False"] : card.options;
      if (opts[n] !== undefined) { e.preventDefault(); answerChoice(opts[n]); }
    } else if (!isChoice && state.flipped) {
      e.preventDefault(); gradeCard(GRADE_ORDER[n]);
    }
    return;
  }
  if (e.key === " " || e.key === "Enter") {
    if (tag === "button" || tag === "a") return;  // let the focused control act natively
    if (drawerOpen) return;
    if (!isChoice && !state.flipped) { e.preventDefault(); flipCard(); }
    else if (isChoice && state.answered) { e.preventDefault(); nextCard(); }
    return;
  }
  if ((e.key === "s" || e.key === "S") && !drawerOpen) { e.preventDefault(); openSource(card); }
}

/* ------------------------------------------------------------------ boot */

async function boot() {
  initTheme();
  $("#drawer-close").addEventListener("click", () => closeDrawer());
  $("#scrim").addEventListener("click", () => closeDrawer());
  document.addEventListener("keydown", onKey);
  window.addEventListener("hashchange", route);
  try {
    state.config = await api("/api/config");
    $("#demo-banner").hidden = !state.config.demo;
  } catch (e) { /* the views report their own errors */ }
  route();
  refreshProgress();
}

boot();
