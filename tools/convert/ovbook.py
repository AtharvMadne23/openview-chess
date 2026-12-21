"""The one OpenView course format (.ovbook, version 2), shared by every converter.

Converters build a book in any shape they like, then hand it to `finalize()`, which puts it
into the standard form below, works out where each section opens, and checks every move.
`write()` saves it. The format is described in docs/ovbook-format.md.

    book     format, version, id, title, author, year, source, page_offset, chapters
    chapter  id, title, subtitle, sections
    section  id, title, heading, side, pages, start, intro, outro, moves
    node     uci, san, [nag, before, text, page, diagram, desc], [children]
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import chess

FORMAT = "openview-book"
VERSION = 2

BOOK_KEYS = ("format", "version", "id", "title", "author", "year", "source", "page_offset",
             "chapters")
CHAPTER_KEYS = ("id", "title", "subtitle", "sections")
SECTION_KEYS = ("id", "title", "heading", "side", "pages", "start", "intro", "outro", "moves")
NODE_KEYS = ("uci", "san", "nag", "before", "text", "page", "diagram", "desc", "children")


class FormatError(ValueError):
    pass


def _node(n: dict, board: chess.Board, where: str) -> dict:
    try:
        move = chess.Move.from_uci(n["uci"])
    except (KeyError, ValueError):
        raise FormatError(f"{where}: bad move {n.get('uci')!r}")
    if not board.is_legal(move):
        raise FormatError(f"{where}: {n['uci']} is illegal in {board.fen()}")
    san = board.san(move)
    out = {"uci": n["uci"], "san": san}
    for key in NODE_KEYS[2:-1]:                 # optional fields, only when they say something
        if n.get(key) not in (None, "", [], {}):
            out[key] = n[key]
    board.push(move)
    kids = n.get("children") or []
    if kids:
        out["children"] = [_node(c, board, f"{where} {san}") for c in kids]
        if len({c["uci"] for c in kids}) != len(kids):
            raise FormatError(f"{where} {san}: the same move is listed twice")
    board.pop()
    return out


def _main_line(section: dict) -> list[str]:
    line, nodes = [], section["moves"]
    while nodes:
        line.append(nodes[0]["uci"])
        nodes = nodes[0].get("children") or []
    return line


def _heading_moves(heading: str) -> list[str]:
    """The moves a heading like "Evans Gambit: 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.b4" names."""
    board, out = chess.Board(), []
    for tok in re.findall(r"(?:\d+\.(?:\.\.)?\s*)?([NBRQK]?[a-h]?[1-8]?x?[a-h][1-8](?:=[NBRQ])?[+#]?|O-O(?:-O)?)",
                          heading):
        try:
            move = board.parse_san(tok)
        except ValueError:
            break
        out.append(move.uci())
        board.push(move)
    return out


def _starts(sections: list[dict]) -> None:
    """Where each section opens: the position its heading names, or, when it goes further,
    where its main line leaves the main line of an earlier section. Both are on its main
    line. A given "start" is kept."""
    seen: list[list[str]] = []
    for s in sections:
        line = _main_line(s)
        named = _heading_moves(s["heading"])
        by_heading = len(named) if line[:len(named)] == named else 0
        branch = 0
        for other in seen:
            n = 0
            while n < min(len(line), len(other)) and line[n] == other[n]:
                n += 1
            branch = max(branch, n)
        if branch >= len(line):
            branch = 0                           # repeats an earlier line entirely
        if s.get("start") is None:
            s["start"] = max(by_heading, branch)
        if not 0 <= s["start"] <= len(line):
            raise FormatError(f"section {s['id']}: start {s['start']} is past its main line")
        seen.append(line)


def finalize(book: dict) -> dict:
    """Put `book` into the standard form, compute section starts and check everything."""
    for key in ("id", "title", "chapters"):
        if not book.get(key):
            raise FormatError(f"book has no {key}")
    chapters, ids, all_sections = [], set(), []
    for ci, ch in enumerate(book["chapters"]):
        sections = []
        for s in ch["sections"]:
            sid = s.get("id") or ""
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", sid):
                raise FormatError(f"section id {sid!r}: use lowercase letters, digits and -")
            if sid in ids:
                raise FormatError(f"section id {sid!r} is used twice")
            ids.add(sid)
            side = s.get("side") or "white"
            if side not in ("white", "black"):
                raise FormatError(f"section {sid}: side must be white or black")
            board = chess.Board()
            sec = {"id": sid, "title": s.get("title") or sid, "heading": s.get("heading") or "",
                   "side": side, "pages": [int(p) for p in s.get("pages") or []],
                   "start": s.get("start"), "intro": s.get("intro") or "",
                   "outro": s.get("outro") or "",
                   "moves": [_node(n, board, sid) for n in s.get("moves") or []]}
            if not sec["moves"] and not sec["intro"]:
                raise FormatError(f"section {sid} has neither moves nor text")
            sections.append(sec)
            all_sections.append(sec)
        if sections:
            chapters.append({"id": ch.get("id") or f"ch{ci + 1}", "title": ch.get("title") or "",
                             "subtitle": ch.get("subtitle") or "", "sections": sections})
    _starts(all_sections)
    out = {"format": FORMAT, "version": VERSION, "id": book["id"], "title": book["title"],
           "author": book.get("author") or "", "year": book.get("year"),
           "source": book.get("source") or "", "page_offset": int(book.get("page_offset") or 0),
           "chapters": chapters}
    for sec in all_sections:                     # fixed key order, so files diff cleanly
        sec_ordered = {k: sec[k] for k in SECTION_KEYS}
        sec.clear(); sec.update(sec_ordered)
    return out


def write(book: dict, file: Path) -> None:
    file = Path(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
