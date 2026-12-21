"""Draft .ovsrc sections straight from OCR text, so a scanned book needs review, not typing.

    python tools/convert/draft_from_ocr.py books_src/<book> [section-id ...]

Reads books_src/<book>/ocr_sections.json (which pages each section covers, its title, heading
and side) and the OCR pages it names (from ocr_pdf.py), and for each section writes:

  <file>.ovsrc         the section: the book's text with every move sequence that resolves
                       on a board turned into a link, and a move tree made of those lines
                       (the first line that continues the heading's moves is the main line);
                       each paragraph is attached to the position its first link reaches
  <file>.review.txt    everything the checker flagged (tools/convert/check_moves.py), with
                       page and text, to compare with the scan

Unresolved sequences stay in the text as the book printed them (cleaned of OCR noise), so
nothing is lost; the review list says where they are. Positions of the book's already
compiled sections (books/<book>.ovbook) and of earlier drafted sections are used as starting
points, so a sequence that continues another opening still resolves.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_moves as cm  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# ------------------------------------------------------------------ page text

HEAD = re.compile(r"(IDEAS BEHIND|OPENINGS|DEFENSE|GAMBIT|GAME|^\W*\d{1,3}\W*$|^Chapter\b)", re.I)
WORDISH = re.compile(r"^(?:[A-Za-z][a-z'’]+[.,;:!?)]*|[A-Z][A-Z'’-]+[.,;:]?|[A-Z][a-z]*\.?|\d{1,3}[.,;:)]*|[(\"“”'’—-]+.*|"
                     r"(?:Kt|[KQRBNP])\S*|[.]{2,}|[a-z]{1,2}[.,;]?)$")


def is_junk(line: str) -> bool:
    """Diagram debris and captions: lines that are mostly not words or moves."""
    s = line.strip()
    if not s:
        return False
    if re.fullmatch(r"\W*\d{1,3}\W*", s):
        return True                                   # a page number on its own
    if re.match(r"^(?:Diagram\s+)?No[.,]\s*\w+(?:\s+No[.,]\s*\w+)*\s*$", s):
        return True                                   # "No. 21A  No. 21B" over diagrams
    toks = s.split()
    good = sum(1 for t in toks if WORDISH.match(t))
    letters = re.sub(r"[^A-Za-z]", "", s)
    caps = letters and sum(c.isupper() for c in letters) / len(letters) > 0.85 and len(letters) >= 6
    if caps and not re.search(r"\d|P-|P—|Kt", s):
        return True                                   # headings and diagram titles in capitals
    return good / len(toks) < 0.55


FIXES: dict[str, list] = {}      # page -> [[wrong, right], ...] from ocr_sections.json


def page_lines(ocr: Path, n: int) -> list[str]:
    text = (ocr / f"p{n:03d}.txt").read_text(encoding="utf-8")
    for wrong, right in FIXES.get(str(n), []):
        if wrong not in text:
            raise SystemExit(f"fix for page {n}: {wrong!r} is not in the OCR text")
        text = text.replace(wrong, right)
    lines = text.splitlines()
    # the running head: page number and book or chapter title on the first line
    while lines and (not lines[0].strip() or (len(lines[0]) < 50 and HEAD.search(lines[0])
                                              and not re.search(r"[a-z]{4}.*[a-z]{4}", lines[0]))):
        lines = lines[1:]
        break
    return lines


def locate(lines: list[str], at: str) -> int:
    for i, l in enumerate(lines):
        if at and at.lower() in l.lower().replace("’", "'"):
            return i
    raise SystemExit(f"can't find {at!r}")


def section_text(ocr: Path, start: tuple[int, str], end: tuple[int, str]) -> str:
    """The text from a section's heading to the next one, with page-break markers."""
    out = []
    for n in range(start[0], end[0] + 1):
        lines = page_lines(ocr, n)
        lo, hi = 0, len(lines)
        if n == start[0]:
            lo = locate(lines, start[1]) + 1
            while lo < len(lines) and (is_junk(lines[lo]) or re.match(r"^[A-Z\s.,:;'’()\-—\d]+$", lines[lo].strip() or "x")
                                       and not re.search(r"[a-z]", lines[lo])):
                lo += 1                               # rest of a heading that runs on
        if n == end[0]:
            if not end[1]:
                break
            hi = locate(lines, end[1])
        body, caption = [], 0
        for l in lines[lo:hi]:
            if re.match(r"^\s*(?:Diagram\s+)?No[.,]\s*\w+(?:\s+No[.,]\s*\w+)*\s*$", l):
                caption = 7           # a diagram: its debris and caption (short, centred lines)
                continue
            if caption:
                caption -= 1
                if is_junk(l) or len(l.strip()) < 48:
                    continue
                caption = 0
            if not is_junk(l):
                body.append(l)
        if body:
            out.append(cm.PAGE.format(n) + "\n".join(body))
    text = "\n".join(out)
    # words hyphenated over a line end ("ex-\nchange"); moves are joined by cm.clean
    text = re.sub(r"([a-z])[-—]\s*\n\s*((?:\d+)?)([a-z])", r"\1\2\3", text)
    return cm.clean(text)


def safe(prose: str) -> str:
    """OCR text made harmless for .ovsrc: braces, brackets and markup characters it
    misread would otherwise end a comment or start a link."""
    prose = prose.replace("{", "(").replace("}", ")").replace("[", "(").replace("]", ")")
    prose = prose.replace("<<", "«").replace(">>", "»").replace("*", "").replace("@", "")
    return prose


# ------------------------------------------------------------------ links and tree

def label(entry: dict, k: int) -> str:
    """'9.Re1 Nd8 10.d4' for the first k moves of a resolved sequence."""
    out, n, white = [], entry["number"], not entry["black"]
    for i, m in enumerate(entry["moves"][:k]):
        if white:
            out.append(f"{n}.{m['san']}")
        else:
            out.append(f"{n}...{m['san']}" if i == 0 else m["san"])
            n += 1
        white = not white
    return " ".join(out)


class Tree:
    def __init__(self):
        self.root = {"uci": None, "kids": [], "nag": "", "text": [], "page": None}
        self.index = {(): self.root}

    def add(self, path: list[str], nags: dict[int, str]) -> None:
        node, key = self.root, ()
        for i, u in enumerate(path):
            key = key + (u,)
            nxt = self.index.get(key)
            if nxt is None:
                nxt = {"uci": u, "kids": [], "nag": nags.get(i, ""), "text": [], "page": None}
                node["kids"].append(nxt)
                self.index[key] = nxt
            elif nags.get(i) and not nxt["nag"]:
                nxt["nag"] = nags[i]
            node = nxt

    def mainline_by_weight(self, head: list[str]) -> None:
        """At each position the main move is the one the book says most about (the
        biggest subtree); the heading's own moves always stay main."""
        def weight(n) -> int:
            n["w"] = 1 + len(n["text"]) + sum(weight(k) for k in n["kids"])
            return n["w"]
        weight(self.root)
        for n in self.index.values():
            n["kids"].sort(key=lambda k: -k["w"])
        self.promote(head)

    def promote(self, path: list[str]) -> None:
        """Make `path` the main line wherever it branches."""
        node, key = self.root, ()
        for u in path:
            key = key + (u,)
            nxt = self.index.get(key)
            if nxt is None:
                return
            node["kids"].remove(nxt)
            node["kids"].insert(0, nxt)
            node = nxt


def ovsrc_moves(tree: Tree) -> str:
    """The tree in .ovsrc move syntax, PGN style: at each position the main move, then its
    alternatives in brackets, then the main line goes on. '@' marks the moves as modern."""
    out: list[str] = []

    def move(node, board: chess.Board, numbered: bool) -> None:
        mv = chess.Move.from_uci(node["uci"])
        if board.turn == chess.WHITE:
            prefix = f"{board.fullmove_number} "
        else:
            prefix = f"{board.fullmove_number} ... " if numbered else ""
        text = " {" + "\n\n".join(node["text"]) + "}" if node["text"] else ""
        out.append(f"{prefix}@{board.san(mv)}{node['nag']}{text}")

    def write(children: list, board: chess.Board, numbered: bool) -> None:
        while children:
            main, alts = children[0], children[1:]
            move(main, board, numbered)
            for alt in alts:
                out.append("(")
                move(alt, board, True)
                b2 = board.copy()
                b2.push(chess.Move.from_uci(alt["uci"]))
                write(alt["kids"], b2, bool(alt["text"]))
                out.append(")")
            board.push(chess.Move.from_uci(main["uci"]))
            numbered = bool(main["text"]) or bool(alts)
            children = main["kids"]

    write(tree.root["kids"], chess.Board(), True)
    return " ".join(out)


# ------------------------------------------------------------------ one section

def draft(sec: dict, text: str, anchors: list, book_dir: Path) -> tuple[str, list[str], list]:
    moves = sec["heading"].rsplit(":", 1)[-1]          # "French Defense: 1.e4 e6" -> the moves
    heading_line = cm.play_line(moves) if re.search(r"\d\.", moves) else \
        [cm.Pos(chess.Board(), cm.Origins(chess.Board()), [])]
    pages = tuple(range(sec["page"], sec["end_page"] + 1))
    for p in heading_line:
        p.pages = pages
    head = heading_line[-1].path
    # starting points: this opening's own positions (those that continue the heading's
    # moves); other openings' positions would let a sequence settle in the wrong one
    own = [p for p in anchors if p.path[:len(head)] == head]
    # positions the book shows only in a diagram or tells in words ("lines" in the spec)
    extra = []
    for ln in sec.get("lines", []):
        for p in cm.play_line(ln):
            p.pages = pages
            extra.append(p)
    cm.MASTER_ROOTS = [heading_line[-1]] + [cm.play_line(ln)[-1] for ln in sec.get("lines", [])]
    report = cm.check([(f"p{sec['page']:03d}", text)], heading_line + extra + own, cleaned=True)

    tree = Tree()
    head_path = heading_line[-1].path
    tree.add(head_path, {})
    replacements = []        # (start, end, link text)
    review = []
    for e in report:
        flags = [f"{m['token']}: {n}" for m in e["moves"] for n in m["notes"]]
        k = sum(1 for m in e["moves"] if m["uci"])
        if e["status"] != "OK" or flags:
            review.append(f"{e['page']} {e['status']:<10} {e['text'][:90]}"
                          + "".join(f"\n      - {f}" for f in flags))
        if not k or "path" not in e:
            continue
        path = e["path"]
        nags = {}
        start = len(path) - k
        for i, m in enumerate(e["moves"][:k]):
            nag = re.search(r"[!?]+$", m["san"])
            if nag:
                nags[start + i] = nag.group()
        tree.add(path, nags)
        lab = label(e, k)
        s0, s1 = e["spans"][0][0], e["spans"][k - 1][1]
        s0 = min(s0, e["start"]) if e["start"] >= 0 else s0
        replacements.append((s0, s1, f"[[{lab}|{' '.join(path)}]]", path))

    tree.mainline_by_weight(head_path)
    if sec.get("main"):
        tree.promote(cm.play_line(sec["main"])[-1].path)

    # build the prose: links in place of sequences, page markers, paragraphs
    out, pos = [], 0
    for s0, s1, link, _ in sorted(replacements):
        if s0 < pos:
            continue
        out.append(safe(text[pos:s0]))
        inner_pages = re.findall(r"(\d+)", text[s0:s1])
        out.append(link + "".join(f"{p}" for p in inner_pages))
        pos = s1
    out.append(safe(text[pos:]))
    prose = "".join(out)
    prose = re.sub(r"(\d+)", lambda m: f"[p{int(m[1])}]", prose)
    paras = [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n\s*\n", prose)]
    paras = [p for p in paras if p]

    intro, current = [], None
    first_page = f"[p{sec['page']}]"
    for p in paras:
        m = re.search(r"\[\[[^|\]]*\|([^\]]*)\]\]", p)
        if m:
            node = tree.index.get(tuple(m[1].split()))
            if node is not None and node is not tree.root:
                current = node
        if current is None:
            intro.append(p)
        else:
            current["text"].append(p)
    intro_text = "\n\n".join(intro)
    if not intro_text.startswith("[p"):
        intro_text = first_page + intro_text

    head = [f"@id: {sec['id']}", f"@title: {sec['title']}", f"@heading: {sec['heading']}",
            f"@pages: {sec['page']}-{sec['end_page']}", f"@side: {sec['side']}", ""]
    body = "{" + intro_text + "}\n" + ovsrc_moves(tree) + "\n"
    new_positions = [cm.Pos(*_board_for(path), path, ()) for *_, path in replacements]
    return "\n".join(head) + "\n" + body, review, new_positions


def _board_for(path: list[str]):
    b = chess.Board()
    o = cm.Origins(b)
    for u in path:
        mv = chess.Move.from_uci(u)
        o.push(b, mv)
        b.push(mv)
    return b, o


def main() -> None:
    book_dir = Path(sys.argv[1])
    only = set(sys.argv[2:])
    spec = json.loads((book_dir / "ocr_sections.json").read_text(encoding="utf-8"))
    FIXES.update(spec.get("fixes", {}))
    ocr = ROOT / spec["ocr"]
    flat = [s for ch in spec["chapters"] for s in ch["sections"]]
    ends = [(s["page"], s["at"]) for s in flat[1:]] + [(spec["end"]["page"], spec["end"]["at"])]
    compiled = ROOT / "books" / f"{json.loads((book_dir / 'book.json').read_text(encoding='utf-8'))['id']}.ovbook"
    anchors = cm.book_positions(compiled) if compiled.exists() else []
    index = ROOT / "work" / "games" / "positions.npz"     # game_index.py build: optional
    if index.exists():
        import game_index
        cm.GAMES = game_index.GameIndex(index)
        print(f"master games: {len(cm.GAMES.keys):,} positions")
    for p in anchors:
        p.pages = ()          # other sections: lower rank than the one being drafted
    for sec, end in zip(flat, ends):
        sec["end_page"] = end[0] if end[1] else end[0] - 1
        text = section_text(ocr, (sec["page"], sec["at"]), end)
        src, review, positions = draft(sec, text, anchors, book_dir)
        anchors += positions
        if only and sec["id"] not in only:
            continue
        (book_dir / sec["file"]).write_text(src, encoding="utf-8")
        (book_dir / sec["file"].replace(".ovsrc", ".review.txt")).write_text(
            f"{sec['title']}: {len(review)} items to check against the scan\n\n" + "\n".join(review),
            encoding="utf-8")
        print(f"{sec['file']:34} {len(review):4} to review")


if __name__ == "__main__":
    main()
