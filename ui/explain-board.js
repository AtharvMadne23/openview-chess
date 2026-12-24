// The board that acts out explanations. It is laid over the main board while a phrase of the
// book's text is shown, and lifts off afterwards, so the main board never changes.
//
// It looks like chessground (same stylesheets) but every piece and mark can be animated on
// its own. It knows no chess: openview/annotations.py reads the notation, checks it, and
// sends steps such as {do: "ray", from: "b2", beams: [...]}. Each `do` is one animation, a
// function in DO below; ideas are made by playing several in a row.
"use strict";

const ExplainBoard = (() => {
  // Drawing units: a square is 50 wide, the board 400 x 400, whatever its size on screen.
  const RED = "#D92B2B", YELLOW = "#FFC220", GREEN = "#0F7A55", ICE = "#378ADD",
        PURPLE = "#7F77DD", GREY = "#4A4A4A", INK = "#1E1E1E", WHITE = "#FFFFFF",
        DEMO = "#4F8FC4";                    // the moves it plays, unlike the main board's green
  const ROLE = { k: "king", q: "queen", r: "rook", b: "bishop", n: "knight", p: "pawn" };
  const STOPPED = Symbol("stopped");
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  let wrap = null;             // #explain-board
  let board, under, over;      // the scene on show: its squares, marks below and above the pieces
  let flipped = false;
  let pieces = new Map();      // square -> { code: "N", el }
  let marks = [];              // what has been drawn and stays: see mark()
  let run = 0;                 // goes up whenever the picture is replaced: older animations stop
  let ideas = 1, wanted = 1;   // how many ideas the annotation has, and how many were clicked for
  let rush = false;            // clicked for the next one early: finish the current one at once
  let wake = null;             // continues a run that is waiting for a click

  // ================= geometry =================

  const file = (q) => q.charCodeAt(0) - 97;
  const rank = (q) => q.charCodeAt(1) - 49;
  const X = (q) => (flipped ? 7 - file(q) : file(q)) * 50 + 25;
  const Y = (q) => (flipped ? rank(q) : 7 - rank(q)) * 50 + 25;
  const square = (f, r) => String.fromCharCode(97 + f) + (r + 1);
  const isWhite = (code) => code === code.toUpperCase();
  const colorOn = (q) => (pieces.has(q) ? (isWhite(pieces.get(q).code) ? "w" : "b") : null);

  // The line from a to b: its length, direction, angle, and the point `d` along it.
  function between(a, b) {
    const dx = X(b) - X(a), dy = Y(b) - Y(a), length = Math.hypot(dx, dy);
    const ux = dx / length, uy = dy / length;
    return { dx, dy, length, angle: Math.atan2(dy, dx) * 180 / Math.PI,
             at: (d) => [X(a) + ux * d, Y(a) + uy * d] };
  }

  // ================= time =================

  // Calls draw(eased, linear) with both going 0 to 1 over `ms`. Rejects if the run is over.
  function frames(ms, draw) {
    const mine = run, t0 = performance.now();
    return new Promise((done, stop) => {
      (function next(now) {
        if (mine !== run) return stop(STOPPED);
        const t = rush ? 1 : Math.min(1, Math.max(0, (now - t0) / ms));
        draw(t < .5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t), t);
        if (t < 1) requestAnimationFrame(next); else done();
      })(t0);
    });
  }
  const wait = (ms) => frames(ms, () => {});
  // With "reduce motion" on, everything goes straight to how it ends up.
  function tween(ms, draw) {
    if (!still.matches) return frames(ms, draw);
    draw(1, 1);
    return Promise.resolve();
  }

  // ================= drawing =================

  function svg(tag, attrs, into) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const name in attrs) node.setAttribute(name, attrs[name]);
    if (into) into.append(node);
    return node;
  }
  function set(node, attrs) { for (const name in attrs) node.setAttribute(name, attrs[name]); }
  const place = (node, x, y, extra = "") => node.setAttribute("transform", `translate(${x} ${y}) ${extra}`);
  const tile = (q, fill, into) =>
    svg("rect", { x: X(q) - 25, y: Y(q) - 25, width: 50, height: 50, fill, opacity: 0 }, into);

  // A piece is chessground's own <piece> element; it is one square big, so moving it by
  // percentages keeps it in place at any board size.
  function pieceElement(code, q) {
    const el = document.createElement("piece");
    el.className = `${isWhite(code) ? "white" : "black"} ${ROLE[code.toLowerCase()]}`;
    put(el, X(q), Y(q));
    board.append(el);
    return el;
  }
  function put(el, x, y, scale = 1) {
    el.style.transform = `translate(${(x - 25) * 2}%, ${(y - 25) * 2}%) scale(${scale})`;
  }
  const raise = (el) => board.append(el);    // on top of the other pieces

  // Something drawn that stays. `from` holds the pieces it depends on: when one of them moves
  // or fades away, the mark goes too. `stays`: it belongs to the square, not to the piece on it.
  function mark(kind, at, from = [], { stays = false, below = false } = {}) {
    const m = { kind, at, from: new Set(from), stays, g: svg("g", {}, below ? under : over) };
    marks.push(m);
    return m;
  }
  function forget(gone) { marks = marks.filter((m) => !gone.includes(m)); }
  const erase = (gone) => gone.forEach((m) => m.g.remove());
  const dim = (list, opacity) => list.forEach((m) => m.g.setAttribute("opacity", opacity));

  // The piece on `q` is leaving: takes the marks that go with it off the list and returns them.
  function leaving(q) {
    const gone = marks.filter((m) => {
      if (m.from.delete(q)) {
        if (m.kind !== "shield" || !m.from.size) return true;
        m.body.setAttribute("stroke-width", 2.5 * m.from.size);     // one guard fewer
      }
      return m.at === q && !m.stays;
    });
    forget(gone);
    return gone;
  }

  async function ring(m, q, color) {
    const attrs = { cx: X(q), cy: Y(q), r: 34, fill: "none" };
    const lines = [svg("circle", { ...attrs, stroke: INK, "stroke-width": 6, opacity: .45 }, m.g),
                   svg("circle", { ...attrs, stroke: color, "stroke-width": 4 }, m.g)];
    await tween(220, (k) => lines.forEach((c) => c.setAttribute("r", 34 - 12 * k)));
  }

  // A beam from one point to another. Dashed once it has gone through something.
  async function beam(m, [x1, y1], [x2, y2], color, dashed) {
    const line = { x1, y1, x2: x1, y2: y1, "stroke-linecap": "round" };
    if (dashed) line["stroke-dasharray"] = "1 13";
    const lines = [svg("line", { ...line, stroke: INK, "stroke-width": 9, opacity: .35 }, m.g),
                   svg("line", { ...line, stroke: color, "stroke-width": 6, opacity: .95 }, m.g)];
    await tween(130 + 1.1 * Math.hypot(x2 - x1, y2 - y1), (k) => lines.forEach((l) =>
      set(l, { x2: x1 + (x2 - x1) * k, y2: y1 + (y2 - y1) * k })));
  }

  async function arrow(g, a, b, color) {
    const line = between(a, b), [x1, y1] = line.at(15);
    const base = { x1, y1, x2: x1, y2: y1 };
    const lines = [svg("line", { ...base, stroke: color === INK ? WHITE : INK, "stroke-width": 7.5,
                                 opacity: .55 }, g),
                   svg("line", { ...base, stroke: color, "stroke-width": 5 }, g)];
    const head = svg("path", { d: "M0 0L-14-9V9Z", fill: color, stroke: color === INK ? WHITE : INK,
                               "stroke-width": 1, "stroke-opacity": .55 }, g);
    await tween(330, (k) => {
      const end = 28 + (line.length - 46) * k, [x, y] = line.at(end - 12);
      lines.forEach((l) => set(l, { x2: x, y2: y }));
      place(head, ...line.at(end), `rotate(${line.angle})`);
    });
  }

  function cross(g, q) {                     // the red X where a threat lands
    const strokes = [["M-13-13L13 13", 0], ["M13-13L-13 13", .5]].map(([d, from]) => {
      const both = [[WHITE, 9.5], [RED, 6]].map(([stroke, width]) =>
        svg("path", { d, stroke, "stroke-width": width, "stroke-linecap": "round",
                      "stroke-dasharray": 37, "stroke-dashoffset": 37, opacity: 0,
                      transform: `translate(${X(q)} ${Y(q)})` }, g));
      return [both, from];
    });
    return tween(260, (e, t) => {
      for (const [both, from] of strokes) {
        const k = Math.min(1, Math.max(0, (t - from) / .5));
        both.forEach((p) => set(p, { "stroke-dashoffset": 37 - 37 * k, opacity: k ? 1 : 0 }));
      }
    });
  }

  function shards(q, color) {                // bits flying off something that breaks
    const g = svg("g", {}, over), bits = [];
    for (let i = 0; i < 8; i++) {
      bits.push([svg("path", { d: "M-6-5L6-3L1 7Z", fill: color, stroke: WHITE, "stroke-width": .8 }, g),
                 Math.cos(i * .785) * (18 + (i % 3) * 7), Math.sin(i * .785) * 14 - 14, i * 50]);
    }
    return tween(620, (e, t) => {
      for (const [bit, x, y, turn] of bits) {
        place(bit, X(q) + x * t * 1.5, Y(q) + y * t * 1.4 + 70 * t * t, `rotate(${turn * t * 4})`);
      }
      g.setAttribute("opacity", 1 - t * t);
    }).then(() => g.remove());
  }

  // ================= scenes =================

  function scene(fen) {
    const el = document.createElement("cg-container");
    board = document.createElement("cg-board");
    under = svg("svg", { viewBox: "0 0 400 400", class: "under" }, board);
    over = svg("svg", { viewBox: "0 0 400 400", class: "over" }, board);
    el.append(board);
    // the file and rank letters, as the main board shows them
    document.querySelectorAll("#board coords").forEach((c) => el.append(c.cloneNode(true)));
    pieces = new Map();
    marks = [];
    fen.split(" ")[0].split("/").forEach((row, i) => {
      let f = 0;
      for (const c of row) {
        if (c >= "1" && c <= "8") { f += Number(c); continue; }
        const q = square(f++, 7 - i);
        pieces.set(q, { code: c, el: pieceElement(c, q) });
      }
    });
    wrap.append(el);
    return el;
  }

  // Exactly over the main board's squares.
  function fit() {
    const main = document.querySelector("#board cg-container");
    if (!wrap || !main) return;
    const a = main.getBoundingClientRect(), b = wrap.offsetParent.getBoundingClientRect();
    Object.assign(wrap.style, { left: a.left - b.left + "px", top: a.top - b.top + "px",
                                width: a.width + "px", height: a.height + "px" });
  }

  // ================= the animations =================

  async function slide(from, to) {
    const p = pieces.get(from);
    erase(leaving(from));
    raise(p.el);
    await tween(420, (k) => put(p.el, X(from) + (X(to) - X(from)) * k, Y(from) + (Y(to) - Y(from)) * k));
    pieces.delete(from);
    pieces.set(to, p);
  }

  const DO = {
    // An ordinary move, played for show.
    async move({ from, to, take, rook, promote, mistake }) {
      const taken = take && pieces.get(take);
      if (taken) pieces.delete(take);
      const old = marks.filter((m) => m.kind === "trail");
      forget(old);
      erase(old);
      const trail = mark("trail", to, [], { stays: true, below: true });
      [from, to].forEach((q) => tile(q, DEMO, trail.g).setAttribute("opacity", .55));
      const moves = [slide(from, to)];
      if (rook) moves.push(slide(...rook));
      if (taken) moves.push(tween(420, (e, t) => { taken.el.style.opacity = Math.min(1, 2.4 - 2.4 * t); }));
      await Promise.all(moves);
      if (taken) {
        taken.el.remove();
        // What the captured piece was doing ends; the piece now on its square is unmarked too.
        erase(leaving(take));
      }
      if (promote) {
        pieces.get(to).el.remove();
        pieces.set(to, { code: promote, el: pieceElement(promote, to) });
      }
      if (mistake) {                         // a "?" on the corner of the piece
        const g = svg("g", {}, mark("mistake", to, [to]).g);
        svg("circle", { r: 11, fill: RED, stroke: WHITE, "stroke-width": 2 }, g);
        svg("text", { y: 6, "text-anchor": "middle", "font-size": 17, "font-weight": 700, fill: WHITE }, g)
          .textContent = "?";
        const x = Math.min(388, X(to) + 18), y = Math.max(12, Y(to) - 18);
        await tween(200, (k) => place(g, x, y, `scale(${k})`));
      }
    },

    // Beams from a piece to what it sees, with a circle on whatever it hits.
    async ray({ from, beams }) {
      await Promise.all(beams.map(async ({ to, hit, through }) => {
        const m = mark("ray", to, [from]), line = between(from, to);
        const color = hit === "foe" ? RED : YELLOW;
        await beam(m, line.at(20), line.at(line.length - (hit ? 24 : 0)), color);
        if (hit) await ring(m, to, color);
        if (through) {
          const on = between(from, through.to), next = through.hit === "foe" ? RED : YELLOW;
          await beam(m, on.at(line.length + 26), on.at(on.length - (through.hit ? 24 : 0)), next, true);
          if (through.hit) await ring(m, through.to, next);
        }
      }));
    },

    // A shield settles over the square; a second guard makes it thicker.
    async control({ from, to }) {
      const mine = pieces.has(to), size = mine ? 1.25 : 1;
      const link = mark("link", to, [from], { stays: !mine });
      const a = between(from, to), [x1, y1] = a.at(16), [x2, y2] = a.at(a.length - 14);
      const line = svg("line", { x1, y1, x2, y2, stroke: GREEN, "stroke-width": 4,
                                 "stroke-dasharray": "5 6", opacity: 0 }, link.g);
      await tween(200, (k) => line.setAttribute("opacity", .9 * k));
      let m = marks.find((x) => x.kind === "shield" && x.at === to);
      const more = Boolean(m);
      if (!more) {
        m = mark("shield", to, [from], { stays: !mine });
        m.body = svg("path", { d: "M0-18L16-12V3Q14 14 0 20Q-14 14-16 3V-12Z", fill: GREEN,
                               "fill-opacity": mine ? .2 : .5, stroke: GREEN, "stroke-width": 3,
                               "stroke-linejoin": "round" }, m.g);
      }
      m.from.add(from);
      m.g.setAttribute("opacity", more ? 1 : 0);
      await tween(380, (k) => {
        place(m.body, X(to), Y(to),
              `scale(${size * (more ? 1 + .35 * Math.sin(k * Math.PI) : 2.2 - 1.2 * k)})`);
        if (more) m.body.setAttribute("stroke-width", 2.5 * (m.from.size - 1 + k));
        else m.g.setAttribute("opacity", k);
      });
      await tween(200, (k) => line.setAttribute("opacity", .9 - .4 * k));
    },

    // Ice climbs over the piece; it strains and can't move.
    async freeze({ at }) {
      const m = mark("ice", at, [at]), x = X(at) - 23, y = Y(at) - 23, el = pieces.get(at).el;
      const ice = svg("rect", { x, y: y + 46, width: 46, height: 0, rx: 5, fill: "#B5D4F4",
                                "fill-opacity": .66, stroke: ICE, "stroke-width": 3 }, m.g);
      await tween(560, (k) => set(ice, { y: y + 46 - 46 * k, height: 46 * k }));
      const flake = svg("path", { d: "M0-9V9M-8-4.5L8 4.5M-8 4.5L8-4.5", stroke: "#185FA5",
                                  "stroke-width": 2.4, "stroke-linecap": "round" }, m.g);
      await tween(240, (k) => place(flake, x + 37, y + 10, `scale(${k})`));
      await tween(420, (e, t) => put(el, X(at) + 2.5 * Math.sin(t * 25) * (1 - t), Y(at)));
      put(el, X(at), Y(at));
    },

    // The piece sets off, hits a wall and springs back; then tries once more.
    async bounce({ from, to }) {
      const m = mark("wall", to, [from]), line = between(from, to), el = pieces.get(from).el;
      const [wx, wy] = line.at(line.length - 20);
      const wall = svg("rect", { x: -4, y: -22, width: 8, height: 44, rx: 3, fill: RED, stroke: WHITE,
                                 "stroke-width": 1.2, opacity: 0,
                                 transform: `translate(${wx} ${wy}) rotate(${line.angle})` }, m.g);
      const reach = Math.max(.2, (line.length - 38) / line.length);
      const go = (d) => put(el, X(from) + line.dx * d, Y(from) + line.dy * d);
      raise(el);
      for (const push of [1, .75]) {
        await tween(200, (e, t) => go(reach * push * t * t));
        wall.setAttribute("opacity", 1);
        await tween(420, (e, t) => go(reach * push * (1 - t) * Math.cos(t * 5)));
        go(0);
      }
    },

    // A crack; whatever protected or held the square falls to pieces.
    async break({ at }) {
      const g = svg("g", { transform: `translate(${X(at)} ${Y(at)})` }, over);
      const lines = [[INK, 8], [WHITE, 4]].map(([stroke, width]) =>
        svg("path", { d: "M-20-22L-6-9L-12 1L5 6L-1 15L16 23", fill: "none", stroke,
                      "stroke-width": width, "stroke-linejoin": "round", "stroke-dasharray": 80,
                      "stroke-dashoffset": 80 }, g));
      await tween(260, (k) => lines.forEach((l) => l.setAttribute("stroke-dashoffset", 80 - 80 * k)));
      await wait(140);
      const gone = marks.filter((m) => m.at === at && ["shield", "link", "ice", "ray", "wall"].includes(m.kind));
      const had = (kind) => gone.some((m) => m.kind === kind);
      forget(gone);
      await Promise.all([
        shards(at, had("shield") ? GREEN : had("ice") ? ICE : gone.length ? RED : GREY),
        tween(260, (k) => dim(gone, 1 - k)),
      ]);
      erase(gone);
      mark("crack", at, [], { stays: true }).g.append(g);
    },

    // The piece trembles on a red square.
    async weak({ at }) {
      const m = mark("weak", at, [at], { below: true }), red = tile(at, RED, m.g), el = pieces.get(at).el;
      await tween(1000, (e, t) => {
        put(el, X(at) + 3 * Math.sin(t * 55) * (1 - t * .6), Y(at));
        red.setAttribute("opacity", .7 * Math.min(1, t * 3) * (.75 + .25 * Math.cos(t * 18.85)));
      });
      put(el, X(at), Y(at));
    },

    // The pieces that could guard the square fade away, and a dotted red circle is left on it.
    // Missing ones appear first as faint ghosts; real ones take what they guarded with them.
    async unguarded({ at, pieces: guards }) {
      const lost = [], links = svg("g", {}, over);
      const fading = guards.map(([code, q, real]) => {
        const el = real ? pieces.get(q).el : pieceElement(code, q);
        if (real) { pieces.delete(q); lost.push(...leaving(q)); }
        else el.style.opacity = 0;
        raise(el);
        const a = between(q, at), [x1, y1] = a.at(16), [x2, y2] = a.at(a.length - 12);
        svg("line", { x1, y1, x2, y2, stroke: GREEN, "stroke-width": 4, "stroke-dasharray": "5 6" }, links);
        return { el, q, real, full: real ? 1 : .6 };
      });
      if (fading.length) {
        await tween(320, (k) => {
          fading.forEach((f) => { if (!f.real) f.el.style.opacity = f.full * k; });
          links.setAttribute("opacity", .9 * k);
        });
        await wait(420);
        await tween(700, (k) => {
          for (const f of fading) {
            put(f.el, X(f.q), Y(f.q) - 18 * k, 1 + .2 * k);
            f.el.style.opacity = f.full * (1 - k);
          }
          links.setAttribute("opacity", .9 * (1 - k));
          dim(lost, 1 - k);
        });
        fading.forEach((f) => f.el.remove());
        erase(lost);
      }
      links.remove();
      const m = mark("spot", at, [], { stays: true });
      const tint = svg("circle", { cx: X(at), cy: Y(at), r: 20, fill: RED, "fill-opacity": 0 }, m.g);
      const dots = [];
      for (let i = 0; i < 14; i++) {
        const a = i / 14 * 2 * Math.PI - Math.PI / 2;
        dots.push(svg("circle", { cx: X(at) + 20.5 * Math.cos(a), cy: Y(at) + 20.5 * Math.sin(a), r: 0,
                                  fill: RED, stroke: WHITE, "stroke-width": .9 }, m.g));
      }
      await tween(480, (e, t) => {
        dots.forEach((d, i) => d.setAttribute("r", 3.1 * Math.min(1, Math.max(0, t * 15 - i))));
        tint.setAttribute("fill-opacity", .2 * t);
      });
    },

    // The piece settles in and a flag goes up beside it.
    async outpost({ at }) {
      const x = X(at), y = Y(at), el = pieces.get(at).el;
      const old = marks.filter((m) => m.at === at && ["spot", "trail"].includes(m.kind));
      forget(old);
      const base = tile(at, GREEN, mark("base", at, [at], { below: true }).g);
      await tween(420, (e, t) => {
        put(el, x, y - 16 * Math.sin(t * Math.PI));
        base.setAttribute("opacity", .7 * e);
        dim(old, 1 - e);
      });
      erase(old);
      const side = x > 370 ? -1 : 1, top = Math.max(2, y - 34);     // stay on the board
      const flag = mark("flag", at, [at]).g;
      const pole = svg("line", { x1: x + 19 * side, y1: y + 22, x2: x + 19 * side, y2: y + 22,
                                 stroke: INK, "stroke-width": 3.5, "stroke-linecap": "round" }, flag);
      const cloth = svg("path", { d: "M0 0L20 7L0 14Z", fill: GREEN, stroke: WHITE, "stroke-width": 1.4,
                                  transform: "scale(0)" }, flag);
      await tween(300, (k) => pole.setAttribute("y2", y + 22 + (top - y - 22) * k));
      await tween(260, (k) => place(cloth, x + 20 * side, top + 1, `scale(${k * side} 1)`));
    },

    // Color floods over an area.
    async fill({ squares }) {
      const m = mark("fill", null, [], { stays: true, below: true });
      const left = Math.min(...squares.map(X)), bottom = Math.max(...squares.map(Y));
      const tiles = squares.map((q) =>
        [tile(q, PURPLE, m.g), ((bottom - Y(q)) + (X(q) - left) * .6) / 560]);
      await tween(1000, (e, t) => tiles.forEach(([rect, delay]) =>
        rect.setAttribute("opacity", .62 * Math.min(1, Math.max(0, (t * 1.35 - delay) / .35)))));
    },

    // A line lights up square by square; or a gate drops and the rest of it goes dark.
    async lane({ squares, gate }) {
      const m = mark("lane", null, [], { stays: true, below: true });
      const { angle } = between(squares[0], squares.at(-1));
      let shut = false;
      for (const q of squares) {
        if (q === gate) {
          const bar = svg("rect", { x: -5, y: -29, width: 10, height: 58, rx: 3, fill: INK, stroke: WHITE,
                                    "stroke-width": 1.2 }, mark("gate", q, [q]).g);
          await tween(260, (k) => place(bar, X(q), Y(q) - 60 * (1 - k), `rotate(${angle})`));
          shut = true;
        }
        const rect = tile(q, shut ? GREY : YELLOW, m.g);
        await tween(75, (k) => rect.setAttribute("opacity", (shut ? .5 : .75) * k));
      }
    },

    // The piece lunges at its target and pulls back; a red X marks where it would land.
    async threat({ from, to }) {
      const m = mark("threat", to, [from]), line = between(from, to), el = pieces.get(from).el;
      const [x1, y1] = line.at(20), [x2, y2] = line.at(Math.max(20, line.length - 20));
      svg("line", { x1, y1, x2, y2, stroke: RED, "stroke-width": 5, "stroke-dasharray": "3 9",
                    "stroke-linecap": "round" }, m.g);
      const go = (d) => put(el, X(from) + line.dx * d, Y(from) + line.dy * d);
      raise(el);
      await tween(260, (k) => go(-.08 * k));
      await tween(190, (e, t) => go(-.08 + .83 * t * t));
      await Promise.all([cross(m.g, to), tween(600, (k) => go(.75 * (1 - k)))]);
    },

    // Arrows run in from every piece bearing on the square while the score ticks up: guards
    // green, attackers red (white and black if the square is empty). For a group of pieces,
    // each is ringed instead.
    async count({ at, group, who }) {
      const m = mark("count", at, who, { stays: group }), own = group ? null : colorOn(at);
      const color = (side) => (own ? (side === own ? GREEN : RED) : side === "w" ? WHITE : INK);
      const first = own || "w", sides = [first, first === "w" ? "b" : "w"];
      const [bx, by] = group ? [0, 0] : quietCorner(at, who);
      const box = svg("g", {}, m.g), total = {}, label = {};
      sides.forEach((side, i) => {
        const x = X(at) + bx - 22 + i * 22, y = Y(at) + by - 11;
        svg("rect", { x, y, width: 22, height: 22, rx: 4, fill: color(side), stroke: own ? WHITE : GREY,
                      "stroke-width": 1.5 }, box);
        label[side] = svg("text", { x: x + 11, y: y + 16.5, "font-size": 16, "font-weight": 700,
                                    "text-anchor": "middle", fill: color(side) === WHITE ? INK : WHITE }, box);
        label[side].textContent = total[side] = 0;
      });
      for (const q of who) {
        const side = colorOn(q), g = svg("g", {});
        box.before(g);                       // the score stays on top
        if (group) {
          const rings = [[side === "w" ? INK : WHITE, 6.5], [color(side), 4]].map(([stroke, width]) =>
            svg("circle", { cx: X(q), cy: Y(q), r: 28, fill: "none", stroke, "stroke-width": width }, g));
          await tween(330, (k) => rings.forEach((c) => c.setAttribute("r", 28 - 6 * k)));
        } else {
          await arrow(g, q, at, color(side));
        }
        label[side].textContent = ++total[side];
      }
    },

    // The board slides over to another position.
    async jump({ fen }) {
      const old = board.parentNode, next = scene(fen);
      await tween(700, (k) => {
        old.style.transform = `translateX(${-100 * k}%)`;
        next.style.transform = `translateX(${100 - 100 * k}%)`;
      });
      old.remove();
    },

    // What was shown so far fades back to make room for what comes next.
    async then() {
      await wait(450);
      await fadeBack();
    },
  };

  function fadeBack() {
    const now = marks.map((m) => [m, Number(m.g.getAttribute("opacity") ?? 1)]);
    return tween(300, (k) => now.forEach(([m, o]) =>
      m.g.setAttribute("opacity", o + (Math.min(o, .25) - o) * k)));
  }

  // Where the score goes: beside the square, on the side the fewest arrows come from.
  function quietCorner(at, who) {
    const angles = who.map((q) => Math.atan2(Y(q) - Y(at), X(q) - X(at)));
    const room = ([x, y]) => Math.min(9, ...angles.map((a) => {
      const d = Math.atan2(y, x) - a;
      return Math.abs(Math.atan2(Math.sin(d), Math.cos(d)));
    }));
    return [[45, 0], [-45, 0], [0, 40], [0, -40], [42, -26], [-42, -26], [42, 26], [-42, 26]]
      .filter(([x, y]) => X(at) + x >= 24 && X(at) + x <= 376 && Y(at) + y >= 13 && Y(at) + y <= 387)
      .sort((a, b) => room(b) - room(a))[0];
  }

  // ================= playing =================

  // Acts out the first idea of an annotation ({fen, ideas, steps}) and leaves the picture on the
  // board. advance() goes on to the next idea.
  async function play({ fen, ideas: count, steps }, orientation) {
    wrap ||= document.getElementById("explain-board");
    const mine = ++run;
    [ideas, wanted, rush, wake] = [count, 1, false, null];
    let idea = 1;
    flipped = orientation === "black";
    wrap.replaceChildren();
    wrap.classList.remove("orientation-white", "orientation-black");
    wrap.classList.add("on", "orientation-" + orientation);
    fit();
    scene(fen);
    try {
      await wait(300);
      for (let i = 0; i < steps.length; i++) {
        const step = steps[i];
        if (step.do === "next" || step.do === "or") {      // the reader clicks for the next idea
          await clickedFor(++idea);
          if (step.do === "next") {
            await fadeBack();
          } else {                           // a second version, from the start again
            wrap.replaceChildren();
            scene(fen);
          }
        } else if (step.do === "ray") {      // rays in a row leave almost together
          const rays = [step];
          while (steps[i + 1]?.do === "ray") rays.push(steps[++i]);
          await Promise.all(rays.map(async (ray, n) => { await wait(1 + n * 160); await DO.ray(ray); }));
        } else {
          await DO[step.do](step);
        }
        await wait(still.matches ? 700 : 220);
      }
    } catch (reason) {
      if (reason === STOPPED) return;
      console.error("explanation board:", reason);
      if (mine === run) stop();
    }
  }

  async function clickedFor(idea) {
    const mine = run;
    if (wanted < idea) {
      rush = false;
      await new Promise((go) => { wake = go; });
      if (mine !== run) throw STOPPED;
    }
    rush = wanted > idea;
  }

  // On to the next idea. If the current one is still moving, it jumps to its end first. False
  // when there are no more.
  function advance() {
    if (wanted >= ideas) return false;
    wanted++;
    rush = true;
    wake?.();
    wake = null;
    return true;
  }

  function stop() {
    if (!wrap?.classList.contains("on")) return;
    const mine = ++run;
    wrap.classList.remove("on");             // fades out, see style.css
    setTimeout(() => { if (mine === run) wrap.replaceChildren(); }, 250);
  }

  return { play, advance, stop, fit };
})();
