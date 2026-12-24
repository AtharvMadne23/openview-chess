// OpenView Chess UI. Python (pywebview.api) owns books, position, engine and the user's
// analysis; this file only draws state and sends clicks back.
"use strict";

const $ = (id) => document.getElementById(id);
let api = null;
let cg = null;
let state = null;
let library = [];
let orientation = "white";
let engineReady = false;
let activeSideTab = "main";
let lastLineKey = null;      // the line shown in the Main line tab, to notice when it changes

// Called from Python.
window.ov = { onEngine, onEngineStatus, onEval };

window.addEventListener("pywebviewready", init);

async function init() {
  api = window.pywebview.api;
  cg = Chessground($("board"), {
    orientation,
    movable: { free: false, showDests: true, events: { after: onUserMove } },
    premovable: { enabled: true, showDests: true },   // only reachable in a drill, while the book replies
    highlight: { lastMove: true, check: true },
    animation: { enabled: true, duration: 180 },
    drawable: {
      enabled: true,               // right-click drag draws your own arrows
      // Every arrow the same width (chessground's pale ones are thicker), so the book's green
      // arrow and Stockfish's pale ones differ only in colour.
      brushes: {
        green: { key: "g", color: "#15781B", opacity: 1, lineWidth: 10 },
        blue: { key: "b", color: "#003088", opacity: 1, lineWidth: 10 },
        yellow: { key: "y", color: "#e68f00", opacity: 1, lineWidth: 10 },
        red: { key: "r", color: "#882020", opacity: 1, lineWidth: 10 },
        purple: { key: "purple", color: "#68217a", opacity: 0.65, lineWidth: 10 },
        paleBlue: { key: "pb", color: "#003088", opacity: 0.4, lineWidth: 10 },
        paleGreen: { key: "pg", color: "#15781B", opacity: 0.4, lineWidth: 10 },
        paleRed: { key: "pr", color: "#882020", opacity: 0.4, lineWidth: 10 },
        paleGrey: { key: "pgr", color: "#4a4a4a", opacity: 0.35, lineWidth: 10 },
      },
    },
  });
  bindControls();
  new ResizeObserver(() => requestAnimationFrame(fitBoard)).observe($("center"));
  fitBoard();
  library = await api.get_library();
  if (!library.length) {
    $("heading").textContent = "No books yet";
    $("explain-body").replaceChildren(el("p", "empty",
      "Copy .ovbook files into the books folder next to OpenView.py, then restart the app."));
  }
  const first = await api.get_state();
  faceSide(first);
  render(first);
  onEngineStatus(await api.engine_status());
}

// ================= tabs =================

function renderTabs() {
  const bookTabs = $("book-tabs");
  bookTabs.replaceChildren();
  for (const book of library) {
    const t = el("button", "tab" + (book.id === state.book ? " active" : ""), book.title);
    t.title = `${book.title}, ${book.author}${book.year ? " (" + book.year + ")" : ""}`;
    t.onclick = () => openSection(book.id, book.chapters[0].sections[0].id);
    bookTabs.append(t);
  }
  // Chapters, each with its section count; only the chapter you're in opens up to show
  // its sections.
  const book = library.find((b) => b.id === state.book);
  const bar = $("section-tabs");
  bar.replaceChildren();
  if (!book) return;
  for (const ch of book.chapters) {
    const inside = ch.sections.some((s) => s.id === state.section);
    const many = ch.sections.length > 1;
    const name = [ch.title, ch.subtitle].filter(Boolean).join(": ");
    const chip = el("button", "tab chap" + (inside ? " active" : "") + (many ? "" : " single"));
    chip.append(document.createTextNode(name));
    if (many) chip.append(el("span", "count", `(${ch.sections.length})`));
    chip.title = many ? `${name}: ${ch.sections.length} sections` : name;
    chip.onclick = () => { if (!inside) openSection(book.id, ch.sections[0].id); };
    if (!(inside && many)) { bar.append(chip); continue; }
    const group = el("div", "chap-open");
    group.append(chip);
    appendBranch(group, book, ch, null);
    bar.append(group);
  }
  requestAnimationFrame(() => {
    // Bring the open section into view (centred) without animating.
    updateTabScroll();                // arrows first: they change the bar's width
    const cur = bar.querySelector(".sub.active") || bar.querySelector(".chap.active");
    if (cur) {
      const a = cur.getBoundingClientRect(), b = bar.getBoundingClientRect();
      if (a.left < b.left || a.right > b.right) {
        const left = bar.scrollLeft + (a.left - b.left) - (b.width - a.width) / 2;
        bar.scrollTo({ left: Math.max(0, left), behavior: "instant" });
      }
    }
    updateTabScroll();
  });
}

// A chapter's sections as a tree: an opening, then its variations (which can have their
// own). Only the branch you're in opens up, the way the open chapter does.
function appendBranch(into, book, ch, parentId) {
  const kids = (id) => ch.sections.filter((s) => (s.parent || null) === id);
  const below = (id) => kids(id).reduce((n, s) => n + 1 + below(s.id), 0);
  const ancestors = new Set();
  for (let id = state.section; id; ) {
    ancestors.add(id);
    id = (ch.sections.find((s) => s.id === id) || {}).parent;
  }
  for (const s of kids(parentId)) {
    const n = below(s.id);
    const t = el("button", "tab sub" + (s.id === state.section ? " active" : "") + (n ? " has-vars" : ""));
    t.append(document.createTextNode(s.title));
    if (n) {
      t.append(el("span", "count", `(${n})`));
      t.title = `${s.title}: ${n} variation${n > 1 ? "s" : ""}`;
    }
    t.onclick = () => openSection(book.id, s.id);
    if (n && ancestors.has(s.id)) {
      const open = el("div", "var-open");
      open.append(t);
      appendBranch(open, book, ch, s.id);
      into.append(open);
    } else {
      into.append(t);
    }
  }
}

// Arrow buttons either side of the section bar, shown only when it overflows.
function updateTabScroll() {
  const bar = $("section-tabs");
  const over = bar.scrollWidth > bar.clientWidth + 1;
  $("tabs-left").hidden = $("tabs-right").hidden = !over;
  $("tabs-left").disabled = bar.scrollLeft <= 0;
  $("tabs-right").disabled = bar.scrollLeft + bar.clientWidth >= bar.scrollWidth - 1;
}

function scrollTabs(dir) {
  const bar = $("section-tabs");
  bar.scrollBy({ left: dir * bar.clientWidth * 0.7, behavior: "smooth" });
}

// Opening a section yourself (the top bar, or the app starting in one) turns the board to the
// side it's played from. Arriving in one from a move or a variation keeps the board as it is.
async function openSection(bookId, sectionId) {
  const s = await api.open_section(bookId, sectionId);
  faceSide(s);
  render(s);
}

function faceSide(s) {
  if (!drill && s && !s.empty && s.side && orientation !== s.side) flip();
}

// ================= main render =================

function render(s) {
  if (s.empty) return;
  if (drill) return;   // the drill owns the board until you exit
  stopActing();
  const sectionChanged = !state || state.section !== s.section || state.book !== s.book;
  state = s;
  cg.set({
    fen: s.fen,
    turnColor: s.turn,
    lastMove: s.lastMove || undefined,
    check: s.check,
    movable: { color: s.gameOver ? undefined : s.turn, dests: new Map(Object.entries(s.dests)) },
  });
  setShapes(mainArrow());
  $("status").textContent = s.status;
  if (sectionChanged) renderTabs();
  if (lastSectionKey !== null && s.book + "/" + s.section !== lastSectionKey) pulseHeading();
  lastSectionKey = s.book + "/" + s.section;
  renderExplanation();
  renderMoves();
  renderVariations();
  // Switching to another line (a section in the top bar, a variation in the side panel, or
  // a move on the board that goes into one) brings the Main line tab back to show it.
  const lineKey = s.section + "|" + s.mainLine.map((m) => m.path.at(-1)).join(" ");
  if (lastLineKey !== null && lineKey !== lastLineKey) showSideTab("main");
  lastLineKey = lineKey;
  renderSelfButton();
  renderNotes();
  $("drill-btn").disabled = !s.mainLine.length;
  if ($("engine-on").checked && engineReady) {
    if (s.engineLines) onEngine(s.engineLines);   // analysed before: show it straight away
    else setLinesNote(s.gameOver ? "Game over" : "Thinking…");
  }
}

// Entering another opening lights the heading up yellow for a moment.
let lastSectionKey = null;
function pulseHeading() {
  const h = document.querySelector("#explain > header");
  h.classList.remove("entered");
  void h.offsetWidth;            // restart the animation if it's still running
  h.classList.add("entered");
}

function renderExplanation() {
  const ex = state.explanation;
  // "Sicilian Defense: 1.e4 c5" -> the name large, its moves on a line below
  const head = $("heading"), cut = state.heading.lastIndexOf(": ");
  const named = cut > 0 && /\d\./.test(state.heading.slice(cut));
  head.replaceChildren(el("span", "name", named ? state.heading.slice(0, cut) : state.heading));
  if (named) head.append(el("span", "moves", state.heading.slice(cut + 2)));
  const ref = $("page-ref");
  ref.hidden = !ex.bookPage;
  ref.textContent = ex.bookPage ? `Book p. ${ex.bookPage}` : "";
  const body = $("explain-body");
  body.replaceChildren();
  if (ex.offBook) body.append(el("div", "offbook", "Your own analysis: beyond the book"));
  if (ex.intro) body.append(...richText(ex.intro));
  if (ex.before) body.append(...richText(ex.before, "before"));
  if (ex.text) body.append(...richText(ex.text));
  if (ex.diagram) body.append(el("div", "diagram-tag", `Diagram No. ${ex.diagram} in the book`));
  if (!ex.intro && !ex.before && !ex.text) {
    if (ex.inherited) {
      body.append(el("div", "from", `Last comment, after ${ex.fromMove}:`));
      const wrap = el("div", "inherited");
      wrap.append(...richText(ex.inherited));
      body.append(wrap);
    } else {
      body.append(el("p", "empty", "No commentary for this position."));
    }
  }
  if (ex.outro) {
    const box = el("div", "outro");
    box.append(el("div", "outro-head", "Summing up"), ...richText(ex.outro));
    body.append(box);
  }
  body.scrollTop = 0;
}

// Book text markup: paragraphs split by blank lines, *emphasis*,
// [[label|uci path]] = jump to that position, [[phrase|@n]] = the board can act it out (see
// openview/annotations.py), [[fig|FEN|caption]] = a small static board.
function richText(text, cls, plain) {
  return text.split(/\n\n+/).map((para) => {
    const figure = para.match(/^\[\[fig\|([^|\]]+)\|([^\]]*)\]\]$/);
    if (figure) return figureBox(figure[1], figure[2]);
    const p = el("p", cls || "");
    const parts = para.split(/(\[\[[^\]]+\]\]|\*[^*]+\*)/);
    for (const part of parts) {
      if (!part) continue;
      const link = part.match(/^\[\[([^|\]]+)\|([^\]]*)\]\]$/);
      if (link && plain) {
        p.append(el("b", "", link[1]));
      } else if (link && link[2][0] === "@") {
        p.append(actedPhrase(link[1], state.explanation.annotations[Number(link[2].slice(1))]));
      } else if (link) {
        const a = el("span", "mref", link[1]);
        a.title = "Show this position";
        a.onclick = () => gotoPath(link[2].split(" ").filter(Boolean));
        p.append(a);
      } else if (/^\*[^*]+\*$/.test(part)) {
        p.append(el("em", "", part.slice(1, -1)));
      } else {
        p.append(document.createTextNode(part));
      }
    }
    return p;
  });
}

// A phrase the board can act out, on a second board laid over the main one (explain-board.js).
// Nothing plays until you click it. A phrase with several ideas has a dot for each, and every
// click shows the next one. After the last, a click closes it, as do Esc, clicking the board
// and moving on.
let acting = null;       // the phrase on the board now
function actedPhrase(text, annotation) {
  const a = el("span", "act", text);
  a.tabIndex = 0;
  a.setAttribute("role", "button");
  if (annotation.ideas > 1) {
    const dots = el("span", "ideas");
    for (let i = 0; i < annotation.ideas; i++) dots.append(el("i"));
    a.append(dots);
  }
  a.onclick = (e) => {
    if (acting !== a) {
      stopActing();
      acting = a;
      a.classList.add("showing");
      ExplainBoard.play(annotation, orientation);
    } else if (!ExplainBoard.advance()) {
      if (e.detail !== 2) stopActing();      // a double click shouldn't open and close it
      return;
    }
    a.querySelector("i:not(.seen)")?.classList.add("seen");
  };
  a.onkeydown = (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); if (!e.repeat) a.onclick(e); }
  };
  return a;
}

function stopActing() {
  if (!acting) return;
  acting.classList.remove("showing");
  acting.querySelectorAll(".seen").forEach((dot) => dot.classList.remove("seen"));
  acting = null;
  ExplainBoard.stop();
}

function figureBox(fen, caption) {
  const box = el("div", "fig");
  const mini = el("div", "mini");
  box.append(mini, el("div", "cap", caption));
  requestAnimationFrame(() =>
    Chessground(mini, { fen: fen.split(" ")[0], viewOnly: true, coordinates: false,
                        orientation: "white" }));
  return box;
}

function renderMoves() {
  // The book's main line is never replaced; your own moves get their own block below it.
  const box = $("moves");
  box.replaceChildren();
  if (state.forkAtStart) {
    const start = el("div", "start-fork", "Start");
    start.append(forkIcon());
    start.onclick = home;
    box.append(start);
  }
  box.append(moveGrid(state.mainLine, 0));
  if (state.analysis.length) {
    const saved = state.analysis.every((m) => m.kind === "self");
    const at = moveLabel(state.branch, state.analysis[0].san);
    const head = el("div", "analysis-head",
      (saved ? "Your analysis" : "Your analysis (unsaved)") + `, leaving the book at ${at}`);
    box.append(head, moveGrid(state.analysis, state.branch));
  }
  if (state.selfLinesHere) box.append(deleteHereButton());
  box.querySelector(".current")?.scrollIntoView({ block: "nearest" });
}

// Moves laid out two per row. `start` is the index of the first move in its line.
function moveGrid(moves, start) {
  const grid = el("div", "grid");
  moves.forEach((m, k) => {
    const i = start + k;
    if (i % 2 === 0) grid.append(el("div", "num", `${i / 2 + 1}.`));
    else if (k === 0) grid.append(el("div", "num", `${(i + 1) / 2}...`), el("div", "gap"));
    const mv = el("div", "mv " + m.kind + (m.current ? " current" : ""), m.san + (m.nag || ""));
    // Your analysis: Stockfish's eval, worked out in the background to depth 20.
    if (m.kind !== "book") {
      if (m.eval) {
        const white = !m.eval.startsWith("-") && !m.eval.startsWith("#-");
        const ev = el("span", "ev" + (white ? "" : " black"), m.eval);
        ev.title = "Stockfish, depth 20, evaluated in the background (from White's side)";
        mv.append(ev);
      } else if (m.current && state.evalPending) {
        const ev = el("span", "ev pending", "…");
        ev.title = "Stockfish is evaluating this position in the background";
        mv.append(ev);
      }
    }
    if (m.fork) {
      const icon = forkIcon();
      icon.title = "You've explored from this position";
      mv.append(icon);
    }
    if (m.kind === "self") mv.title = "Your saved analysis";
    if (m.kind === "explore") mv.title = "Exploring: not saved";
    mv.onclick = () => gotoPath(m.path);
    grid.append(mv);
  });
  return grid;
}

// Marks a position you've explored from: an outlined three-way fork, turned to point
// right, inside a circle. Paths are drawn twice (wide purple, then thin panel colour)
// so the arrows come out hollow.
// Drawn pointing up, then turned right: the branch that ends up on top leaves the line
// further ahead, the lower one further back, so it reads as deviation, not symmetry.
const FORK_PATHS = "M12 20.5V14M12 14V4.6M10 6.6L12 4.6L14 6.6" +
  "M12 13.4C12 10.6 8.8 9.4 4.6 9.4M6.6 7.4L4.6 9.4L6.6 11.4" +
  "M12 18.4C12 15 15.2 13.8 19.6 13.8M17.6 11.8L19.6 13.8L17.6 15.8";
function forkIcon() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "fork");
  svg.innerHTML =
    `<circle cx="12" cy="12" r="11.2" fill="none" stroke="currentColor" stroke-width="1.3"/>` +
    `<g transform="rotate(90 12 12)" fill="none" stroke-linecap="round" stroke-linejoin="round">` +
    `<path d="${FORK_PATHS}" stroke="currentColor" stroke-width="2.4"/>` +
    `<path d="${FORK_PATHS}" stroke="var(--fork-hole)" stroke-width="0.8"/></g>`;
  return svg;
}

function moveLabel(index, san) {
  const n = Math.floor(index / 2) + 1;
  return index % 2 === 0 ? `${n}.${san}` : `${n}...${san}`;
}

// Deletes every saved line of yours that continues from the position on the board (never
// the book's moves). Shown under the move list and the variations when there are any.
function deleteHereButton() {
  const n = state.selfLinesHere;
  const what = n > 1 ? `your ${n} saved lines` : "your saved line";
  const b = el("button", "del-here", `Delete ${what} from here`);
  b.title = "Removes the moves you saved after this position; book moves stay";
  b.onclick = async () => {
    if (confirm(`Delete ${what} that continue from this position? ` +
                "The moves you saved after it, and their notes and evals, are removed. " +
                "This can't be undone.")) {
      render(await api.delete_lines_from(null));
    }
  };
  return b;
}

function renderVariations() {
  const box = $("vars");
  box.replaceChildren();
  const vars = state.variations;
  const others = vars.filter((v) => !v.main).length;
  $("var-count").textContent = others ? String(others) : "";
  if (!vars.length) {
    box.append(el("div", "vars-empty",
      state.explanation.offBook ? "You're past the book here." : "End of the line."));
    return;
  }
  const moveNo = Math.floor(state.ply / 2) + 1;
  const prefix = state.ply % 2 === 0 ? `${moveNo}.` : `${moveNo}...`;
  for (const v of vars) {
    const row = el("div", "var" + (v.kind === "self" ? " self" : "") + (v.losing ? " losing" : ""));
    row.append(el("span", "san", prefix + v.san + (v.nag || "")));
    if (v.main) row.append(el("span", "tag main", "main line"));
    else if (v.kind === "book" && !v.enters) row.append(el("span", "tag", "book"));
    if (v.enters) {
      const tag = el("span", "tag variation", "V " + v.enters.name);
      tag.title = `${prefix}${v.san} begins "${v.enters.name}"`;
      row.append(tag);
    }
    else if (v.kind === "line" && !v.enters) {
      const tag = el("span", "tag line", v.name + (v.count > 1 ? ` (${v.count})` : ""));
      tag.title = `Continue in "${v.name}"`;
      row.append(tag);
    }
    if (v.kind === "self") {
      const mark = el("span", "mark", "✎");
      mark.title = v.losing ? "Your analysis: losing for the side that left the book" : "Your analysis";
      row.append(mark);
      if (v.eval) row.append(el("span", "eval", v.eval));
      const del = el("button", "del", "✕");
      const many = v.count > 1 ? `your ${v.count} saved lines` : "your saved line";
      del.title = `Delete ${many} starting with ${prefix}${v.san}`;
      del.onclick = async (e) => {
        e.stopPropagation();
        if (confirm(`Delete ${many} starting with ${prefix}${v.san}? This can't be undone.`)) {
          render(await api.delete_lines_from(v.uci));
        }
      };
      row.append(del);
    }
    const [from, to] = [v.uci.slice(0, 2), v.uci.slice(2, 4)];
    const brush = v.kind === "self" ? "purple" : v.main ? "green" : "yellow";
    row.onmouseenter = () => cg.setAutoShapes([...boardShapes.filter((x) => x.brush !== "green"),
                                               { orig: from, dest: to, brush }]);
    row.onmouseleave = () => cg.setAutoShapes(boardShapes);
    row.onclick = async () => render(v.kind === "line" ? await api.play_line(v.section, v.uci)
                                                       : await api.play_variation(v.uci));
    box.append(row);
  }
  if (state.selfLinesHere) box.append(deleteHereButton());
}

function renderSelfButton() {
  const btn = $("self-btn");
  btn.className = "self " + state.self;
  btn.disabled = state.self === "idle";
  btn.textContent = state.self === "save" ? "Save this position" : "Self-analysis";
  btn.title = {
    idle: "Play a move that isn't in the book to start your own analysis",
    pulse: "You've left the book: start self-analysis",
    save: "Save the line leading to this position (not other sidelines you tried)",
  }[state.self];
}

let noteTimer = null;
function renderNotes() {
  const note = $("note");
  if (document.activeElement !== note) note.value = state.note || "";
  note.disabled = !state.noteEnabled;
  note.placeholder = state.noteEnabled ? "Write your notes for this position…"
                                       : "Save this position to add notes to your own analysis.";
  $("notes-hint").textContent = state.noteEnabled
    ? "kept separate from the book, saved automatically" : "";
}

function showSideTab(which) {
  activeSideTab = which;
  $("tab-main").classList.toggle("active", which === "main");
  $("tab-vars").classList.toggle("active", which === "vars");
  $("moves").hidden = which !== "main";
  $("vars").hidden = which !== "vars";
}

// ================= navigation =================

async function onUserMove(orig, dest) {
  if (drill) return drillMove(orig, dest);
  render(await api.move(orig, dest));
}
async function goto(ply) { render(await api.goto(ply)); }
async function step(delta) { render(await api.step(delta)); }
async function home() { render(await api.home()); }
async function end() { render(await api.end()); }
async function gotoPath(path) { render(await api.goto_path(path)); }

function fitBoard() {
  // Height left in the center column once the controls and status line are placed.
  const center = $("center");
  const spare = center.clientHeight - $("controls").offsetHeight - $("status").offsetHeight - 8;
  const avail = Math.min(spare, window.innerWidth - 800);
  const size = Math.max(320, Math.floor(avail / 8) * 8);
  $("board").style.width = $("board").style.height = size + "px";
  document.documentElement.style.setProperty("--board-size", size + "px");
  cg?.redrawAll();
  ExplainBoard.fit();
}

function flip() {
  stopActing();
  orientation = orientation === "white" ? "black" : "white";
  cg.set({ orientation });
  $("evalbar").classList.toggle("flipped", orientation === "black");
}

function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.hidden = true), 1800);
}

// ================= engine =================

function onEngineStatus(st) {
  engineReady = st.state === "ready";
  $("engine-name").textContent =
    st.state === "ready" ? st.name : st.state === "error" ? "not available" : "starting…";
  $("engine-on").checked = st.on;
  if (st.state === "error") setLinesNote("Engine failed to start: " + st.message);
  else if (!st.on) setLinesNote("Engine off");
}

// A background eval of an analysis position is ready: redraw the move list with it.
async function onEval() {
  if (drill) return;
  const s = await api.get_state();
  if (!state || s.fen !== state.fen || s.section !== state.section) return;   // moved on
  state = s;
  renderMoves();
}

// What the board shows when nothing is hovered; hovering a row adds to it and then restores it.
let boardShapes = [];
function setShapes(shapes) {
  boardShapes = shapes;
  cg.setAutoShapes(shapes);
}

// The book's next main-line move, as a solid green arrow, when the board is on the main line.
// (Stockfish's suggestions are pale: the line being studied isn't always the engine's best.)
// Moves that turn off into a named variation (another section of the book) get a yellow
// arrow with a V in its head, beside the main line's green arrow.
function mainArrow() {
  if (!state || drill) return [];
  const line = state.mainLine, ply = state.ply;
  const onLine = ply === 0 ? line.length > 0 : line[ply - 1] && line[ply - 1].current;
  const next = onLine && line[ply];
  const mainUci = next ? next.path.at(-1) : null;
  const shapes = [];
  for (const v of state.variations || []) {
    if (!v.enters || v.uci === mainUci) continue;
    shapes.push({ orig: v.uci.slice(0, 2), dest: v.uci.slice(2, 4), brush: "yellow",
                  label: { text: "V", fill: "#e68f00" } });
  }
  if (mainUci) shapes.push({ orig: mainUci.slice(0, 2), dest: mainUci.slice(2, 4), brush: "green" });
  return shapes;
}

function onEngine(p) {
  if (drill) return;
  if (!state || p.fen !== state.fen || !$("engine-on").checked) return;  // stale update
  const box = $("lines");
  box.replaceChildren();
  if (!p.lines.length) return setLinesNote(state.gameOver ? "Game over" : "No moves");
  const shapes = [];
  for (const line of p.lines) {
    const row = el("div", "pv");
    const whiteBetter = line.mate !== null ? line.mate > 0 : line.cp >= 0;
    row.append(el("span", "score" + (whiteBetter ? "" : " black"), line.score),
               el("span", "moves", line.pv),
               el("span", "depth", "d" + line.depth));
    if (line.move) {
      const [orig, dest] = line.move;
      row.onmouseenter = () => cg.setAutoShapes([...mainArrow(), { orig, dest, brush: "blue" }]);
      row.onmouseleave = () => cg.setAutoShapes(boardShapes);
      shapes.push({ orig, dest, brush: line.rank === 1 ? "paleBlue" : "paleGrey" });
    }
    box.append(row);
  }
  // The book's move, drawn last; an engine arrow on the same move is left out, so the green
  // never comes out tinted by the pale blue underneath.
  const main = mainArrow();
  const same = (a) => main.some((m) => m.orig === a.orig && m.dest === a.dest);
  setShapes([...shapes.filter((a) => !same(a)), ...main]);
  setEval(p.lines[0]);
}

function setEval(line) {
  let pct = 50, text = "";
  if (line.mate !== null) { pct = line.mate > 0 ? 100 : 0; text = "M" + Math.abs(line.mate); }
  else { pct = 50 + 50 * (2 / (1 + Math.exp(-0.004 * line.cp)) - 1); text = Math.abs(line.cp / 100).toFixed(1); }
  $("evalfill").style.height = pct + "%";
  const t = $("evaltext");
  t.textContent = text;
  t.classList.toggle("top", (pct >= 50) === (orientation === "black"));
}

function setLinesNote(text) {
  $("lines").replaceChildren(el("div", "note", text));
}

async function toggleEngine() {
  const on = $("engine-on").checked;
  onEngineStatus(await api.set_engine(on));
  if (!on) { setShapes(mainArrow()); setEval({ mate: null, cp: 0 }); $("evaltext").textContent = ""; }
  else setLinesNote("Thinking…");
}

// ================= controls =================

function bindControls() {
  $("tabs-left").onclick = () => scrollTabs(-1);
  $("tabs-right").onclick = () => scrollTabs(1);
  $("section-tabs").addEventListener("scroll", updateTabScroll);
  $("section-tabs").addEventListener("wheel", (e) => {
    if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { $("section-tabs").scrollLeft += e.deltaY; e.preventDefault(); }
  }, { passive: false });
  window.addEventListener("resize", updateTabScroll);
  $("explain-board").onclick = stopActing;
  $("first").onclick = home;
  $("prev").onclick = () => step(-1);
  $("next").onclick = () => step(1);
  $("last").onclick = end;
  $("flip").onclick = flip;
  $("engine-on").onchange = toggleEngine;
  $("tab-main").onclick = () => showSideTab("main");
  $("tab-vars").onclick = () => showSideTab("vars");
  $("self-btn").onclick = async () => {
    const before = state.self;
    render(await api.self_analysis());
    if (before === "pulse") toast("Self-analysis on: explore, then save the position you want to keep");
    if (before === "save" && state.self === "idle") toast("Line saved. You can add notes now");
  };
  $("note").oninput = () => {
    clearTimeout(noteTimer);
    const text = $("note").value;
    noteTimer = setTimeout(() => api.set_note(text), 500);
  };

  $("drill-btn").onclick = openPicker;
  $("pick-side").onclick = () => startDrill("side");
  $("pick-both").onclick = () => startDrill("both");
  $("pick-cancel").onclick = closePicker;
  $("drill-picker").onclick = (e) => { if (e.target.id === "drill-picker") closePicker(); };
  $("drill-restart").onclick = () => startDrill(drill.mode);
  $("drill-exit").onclick = exitDrill;

  document.addEventListener("keydown", (e) => {
    if (!$("drill-picker").hidden) { if (e.key === "Escape") closePicker(); return; }
    if (drill) { if (e.key === "Escape") exitDrill(); else if (e.key === "f") flip(); return; }
    if (e.key === "Escape" && acting) return stopActing();
    if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
    const keys = {
      ArrowLeft: () => step(-1),
      ArrowRight: () => step(1),
      Home: home,
      End: end,
      f: flip,
    };
    if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
  });
}

// ================= memorization mode =================
// Play the section's book main line from memory. "side": you play one colour and the
// book answers for the other; a wrong move flashes the board and sends you back 2 moves
// (plies). "both": you play every move; a mistake sends you back 4. Annotations of the
// moves you've played show on the left, but after a mistake they stay hidden until
// you're past the move you missed, so the answer can't simply be read off.

const DRILL_BACK = { side: 2, both: 4 };
let drill = null;
let drillTimer = null;

async function openPicker() {
  const data = await api.drill();
  if (!data.moves.length) return toast("This section has no moves to practise");
  const side = data.side;
  const name = side === "white" ? "White" : "Black";
  $("picker-sub").textContent = `${data.heading}: ${data.moves.length} moves in the main line`;
  $("pick-side-icon").className = "pick-icon " + side;
  $("pick-side-name").textContent = `${name} only`;
  $("pick-side-desc").textContent =
    `This opening is played from ${name}'s side. You make ${name}'s moves, the book replies. ` +
    "A mistake sends you back 2 moves.";
  $("drill-picker").hidden = false;
  $("drill-picker").dataset.ready = "1";
  openPicker.data = data;
}

function closePicker() { $("drill-picker").hidden = true; }

function startDrill(mode) {
  const data = openPicker.data;
  closePicker();
  stopActing();
  clearTimeout(drillTimer);
  drill = { mode, data, color: mode === "side" ? data.side : null, ply: 0,
            hideUntil: -1, mistakes: 0, streak: 0, best: 0, done: false };
  document.body.classList.add("drilling");
  $("drill-panel").hidden = false;
  $("drill-mode").textContent = mode === "side"
    ? (data.side === "white" ? "White only" : "Black only") : "Both colors";
  const want = data.side;               // either mode: from the side the opening is played by
  if (orientation !== want) flip();
  cg.setAutoShapes([]);
  drillMsg(mode === "side" && data.side === "black" ? "The book plays White. Your move as Black follows."
                                                    : "Your move.", "");
  drillShow();
}

function drillMine(ply) {
  const turn = drill.data.positions[ply].turn;
  return drill.mode === "both" || turn === drill.color;
}

// Draw the drill's current position and either wait for you or let the book reply.
function drillShow() {
  const { data, ply } = drill;
  const pos = data.positions[ply];
  const done = ply >= data.moves.length;
  const mine = !done && drillMine(ply);
  // While the book is about to reply you can premove; it plays as soon as the reply lands.
  const premove = !done && !mine && drill.mode !== "both";
  cg.set({
    fen: pos.fen, turnColor: pos.turn, lastMove: pos.lastMove || undefined, check: pos.check,
    movable: { color: mine ? pos.turn : premove ? drill.color : undefined,
               dests: new Map(Object.entries(pos.dests)) },
  });
  if (mine) cg.playPremove();
  else if (!premove) cg.cancelPremove();
  $("status").textContent = done ? "Line complete" : mine ? `Your move (${pos.turn})` : "Book to move";
  drillProgress();
  drillAnnotation();
  if (done) return drillFinished();
  if (!mine) drillTimer = setTimeout(() => { drill.ply++; drillShow(); }, 550);
}

function drillMove(orig, dest) {
  const { data, ply } = drill;
  const want = data.moves[ply];
  if (want.slice(0, 4) === orig + dest) {
    drill.ply++;
    drill.streak++;
    drill.best = Math.max(drill.best, drill.streak);
    drillMsg(`${data.positions[drill.ply].label}: correct`, "right");
    return drillShow();
  }
  // Wrong: leave the move on the board for a moment, flash, then rewind.
  drill.mistakes++;
  drill.streak = 0;
  drill.hideUntil = Math.max(drill.hideUntil, ply);
  cg.cancelPremove();
  cg.set({ movable: { color: undefined } });
  flashBoard();
  const back = Math.min(DRILL_BACK[drill.mode], ply);
  drillMsg(`Not the book move. Going back ${back} move${back === 1 ? "" : "s"}.`, "wrong");
  drillAnnotation();
  drillTimer = setTimeout(() => {
    drill.ply = ply - back;
    drillShow();
  }, 750);
}

function drillFinished() {
  drill.done = true;
  const n = drill.data.moves.length;
  drillMsg(drill.mistakes ? `Line complete, with ${drill.mistakes} mistake${drill.mistakes === 1 ? "" : "s"}.`
                          : "Line complete without a mistake!", "done");
  $("status").textContent = `Line complete: ${n} moves`;
}

function drillProgress() {
  const n = drill.data.moves.length;
  $("drill-bar").style.width = (100 * drill.ply / n) + "%";
  $("drill-count").textContent = `Move ${Math.min(drill.ply, n)} of ${n}`;
  $("drill-stats").textContent =
    `Mistakes: ${drill.mistakes}   ·   Current streak: ${drill.streak}   ·   Best streak: ${drill.best}`;
}

function drillMsg(text, cls) {
  const m = $("drill-msg");
  m.textContent = text;
  m.className = cls || "";
}

// Annotations for the moves you have played, never ahead of the board; hidden after a
// mistake until you're past the move you missed.
function drillAnnotation() {
  const { data, ply } = drill;
  const pos = data.positions[ply];
  $("heading").textContent = data.heading;
  $("page-ref").hidden = true;
  const body = $("explain-body");
  body.replaceChildren();
  if (ply <= drill.hideUntil) {
    body.append(el("p", "hidden-note",
      "Annotation hidden after a mistake. Play past the move you missed to see the book's comments again."));
    return;
  }
  if (pos.label) body.append(el("div", "from", `After ${pos.label}:`));
  if (pos.text) body.append(...richText(pos.text, "", true));
  else if (ply) body.append(el("p", "empty", "No comment on this move."));
  if (pos.outro) {
    const box = el("div", "outro");
    box.append(el("div", "outro-head", "Summing up"), ...richText(pos.outro, "", true));
    body.append(box);
  }
  body.scrollTop = 0;
}

function flashBoard() {
  const f = $("flash"), b = $("board");
  Object.assign(f.style, { left: b.offsetLeft + "px", top: b.offsetTop + "px",
                           width: b.offsetWidth + "px", height: b.offsetHeight + "px" });
  f.classList.remove("on");
  void f.offsetWidth;          // restart the animation
  f.classList.add("on");
}

async function exitDrill() {
  clearTimeout(drillTimer);
  cg.cancelPremove();
  drill = null;
  document.body.classList.remove("drilling");
  $("drill-panel").hidden = true;
  state = null;                // redraw everything from the study position
  render(await api.get_state());
  if ($("engine-on").checked && engineReady) api.set_engine(true);
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
