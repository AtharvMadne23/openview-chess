"""The OpenView Chess window. Python owns the books, the position, the engine and the
user's analysis; the web UI in ui/ only draws them. Public methods of `Api` are called
from JavaScript as `pywebview.api.<name>(...)`; Python pushes engine updates to
`window.ov.*`.

Position model, per section:
  pos       the position on the board (moves from the start)
  line      the book line shown in the Main line tab. It stays inside the book; picking a
            book variation makes it "the moves so far + the book's main line from there".
            The forward key always follows this line.
  analysis  your latest line beyond the book (saved or not), shown under the main line
            and entered only by clicking it.
"""
from __future__ import annotations

import json
import re
import sys
import threading

import chess
import webview

from .annotations import board_after, find_position, node_texts, weave
from .engine import BackgroundEvaluator, Engine, Line, LiveAnalysis
from .library import Book, Section, load_library
from .paths import app_dir, user_data_dir
from .study import Study, write_json

LOSING_CP = 150   # a saved line is "losing" when the side that left the book is this far behind
EVAL_DEPTH = 20   # your analysis positions are evaluated in the background to this depth


def _is_losing(branch: int, cp: int | None, mate: int | None) -> bool:
    """Is the side that left the book (White if `branch` is even) clearly worse?"""
    sign = 1 if branch % 2 == 0 else -1
    return (mate is not None and mate * sign < 0) or (cp is not None and cp * sign <= -LOSING_CP)


def _line_payload(line: Line) -> dict:
    first = line.best_move
    return {
        "rank": line.rank, "depth": line.depth, "score": line.score_text(),
        "cp": line.score_cp, "mate": line.mate, "pv": line.pv_san,
        "move": [chess.square_name(first.from_square), chess.square_name(first.to_square)]
        if first else None,
    }


def _line_name(group: list) -> str:
    """What the Variations tab calls the sections whose main lines start with one move:
    the opening's name, or a short list ("Giuoco Piano, Evans Gambit and 3 more")."""
    def named(chapter: str) -> bool:      # a study's chapter names a line; "Chapter II" doesn't
        return not re.match(r"chapter\b", chapter, re.I)

    def label(s, collapse: bool) -> str:
        title = re.sub(r",?\s*\bpart \d+$", "", s.title, flags=re.I).strip(" ,")
        chapter = s.chapter["title"]
        if collapse and named(chapter):
            return chapter
        head = title.split(":")[0].strip() if collapse else title
        if not head:
            return chapter
        return f"{chapter}: {head}" if named(chapter) and chapter not in head else head

    labels = list(dict.fromkeys(label(s, False) for s in group))
    if len(labels) > 1:
        heads = list(dict.fromkeys(label(s, True) for s in group))
        if len(heads) < len(labels):
            labels = heads
    if len(labels) <= 3:
        return " / ".join(labels)
    return f"{labels[0]}, {labels[1]} and {len(labels) - 2} more"


class Api:
    def __init__(self) -> None:
        data = user_data_dir()
        self._books: dict[str, Book] = load_library([app_dir() / "books", data / "books"])
        self._studies: dict[str, Study] = {}
        self._session_file = data / "session.json"
        self._session = self._load_session()
        self._lock = threading.RLock()
        self._section: Section | None = None
        self._pos: list[str] = []
        self._line: list[str] = []
        self._analysis: list[str] = []
        self._activated = False          # self-analysis switched on in this section
        self._window: webview.Window | None = None
        self._engine: Engine | None = None
        self._live: LiveAnalysis | None = None
        self._engine_on = True
        self._engine_status = {"state": "starting", "name": "", "message": ""}
        self._latest: tuple[str, list[Line]] = ("", [])
        # Evals of your analysis positions, (section id, path) -> {"text", "depth", "cp",
        # "mate"}. Saved positions also go to the study file; the rest are dropped with the
        # exploration on close.
        self._evals: dict[tuple[str, tuple[str, ...]], dict] = {}
        self._bg: BackgroundEvaluator | None = None
        self._forget_unsaved()
        self._open_initial_section()

    # ================= library & sections =================

    def get_library(self) -> list[dict]:
        return [b.summary() for b in self._books.values()]

    def open_section(self, book_id: str, section_id: str) -> dict:
        with self._lock:
            self._remember()
            book = self._books[book_id]
            self._section = book.sections[section_id]
            saved = self._session["sections"].get(self._section.key)
            self._line, self._analysis, self._activated = self._section.main_line(), [], False
            self._pos = []
            # Coming back to a section always starts at its base position: the position the
            # section is about (its `start`, see docs/ovbook-format.md). Your
            # exploration stays in memory (the analysis block and fork marks), it just
            # isn't where the board lands.
            if saved and "pos" in saved:
                self._analysis = saved.get("analysis", [])
                self._activated = saved.get("activated", False)
            main = self._section.main_line()
            self._line = main
            self._set_path(main[:self._section.start])
            self._session["current"] = [book_id, section_id]
            self._position_changed()
            return self._state()

    def _open_initial_section(self) -> None:
        cur = self._session.get("current")
        if cur and cur[0] in self._books and cur[1] in self._books[cur[0]].sections:
            self.open_section(*cur)
        elif self._books:
            book = next(iter(self._books.values()))
            self.open_section(book.id, book.chapters[0]["sections"][0].id)

    def _study(self) -> Study:
        return self._study_for(self._section.book)

    def _study_for(self, book: Book) -> Study:
        if book.id not in self._studies:
            self._studies[book.id] = Study(user_data_dir() / "analysis" / f"{book.id}.json")
        return self._studies[book.id]

    # ---- soft save: where you are in each section, including unsaved exploration ----

    def _load_session(self) -> dict:
        try:
            return json.loads(self._session_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"current": None, "sections": {}}

    def _forget_unsaved(self) -> None:
        """Drop exploration you didn't save: each section's position and analysis are cut
        back to the longest part that is in the book or in one of your saved lines.
        Runs when the app closes, and again at start in case it didn't close cleanly."""
        for key, entry in list(self._session["sections"].items()):
            book_id, _, section_id = key.partition("/")
            book = self._books.get(book_id)
            section = book.sections.get(section_id) if book else None
            if section is None or "pos" not in entry:
                continue
            study = self._study_for(book)

            def known(path: list[str]) -> list[str]:
                while path and section.node(path) is None and not study.is_saved(section.id, path):
                    path = path[:-1]
                return path

            entry["pos"] = known(list(entry["pos"]))
            analysis = known(list(entry.get("analysis", [])))
            entry["analysis"] = analysis if len(section.nodes_along(analysis)) < len(analysis) else []
            entry["activated"] = False
        write_json(self._session_file, self._session)

    def _remember(self) -> None:
        if self._section is None:
            return
        self._session["sections"][self._section.key] = {
            "pos": self._pos, "line": self._line, "analysis": self._analysis,
            "activated": self._activated}
        write_json(self._session_file, self._session)

    # ================= position =================

    def _path(self) -> list[str]:
        return self._pos

    def _board(self, path: list[str] | None = None) -> chess.Board:
        board = chess.Board()
        for uci in self._pos if path is None else path:
            board.push_uci(uci)
        return board

    def _in_book(self, path: list[str]) -> bool:
        return self._section.node(path) is not None

    def _book_depth(self, path: list[str]) -> int:
        """How many moves of `path` are in the book."""
        return len(self._section.nodes_along(path))

    def _known(self, path: list[str]) -> bool:
        return self._in_book(path) or self._study().is_saved(self._section.id, path)

    def _saved_continuation(self, path: list[str]) -> list[str]:
        for line in self._study().lines_through(self._section.id, path):
            return line["path"][len(path):]
        return []

    def _set_path(self, path: list[str]) -> None:
        try:
            self._board(path)              # ignore anything that isn't a legal line
        except ValueError:
            return
        path = list(path)
        k = self._book_depth(path)
        book_part = path[:k]
        if self._line[:k] != book_part:    # left the shown line inside the book
            self._line = book_part + self._section.main_continuation(book_part)
        if k < len(path) and self._analysis[:len(path)] != path:
            self._analysis = path + self._saved_continuation(path)
        self._pos = path
        self._position_changed()

    def move(self, orig: str, dest: str) -> dict:
        with self._lock:
            board = self._board()
            frm, to = chess.parse_square(orig), chess.parse_square(dest)
            legal = [m for m in board.legal_moves if m.from_square == frm and m.to_square == to]
            if legal:
                move = next((m for m in legal if m.promotion in (None, chess.QUEEN)), legal[0])
                path = self._pos + [move.uci()]
                if not self._enter_line(path):
                    self._set_path(path)
            return self._state()

    def _enter_line(self, path: list[str]) -> bool:
        """In a book of named lines, a move that leaves this section's tree but follows
        another section moves you into that section, at the same position."""
        book = self._section.book
        if self._in_book(path) \
                or self._study().is_saved(self._section.id, path):
            return False
        other = book.section_with(path, self._section)
        if other is None:
            return False
        self._switch_section(other, path)
        return True

    def _switch_section(self, section, path: list[str]) -> None:
        self._remember()
        self._section = section
        self._line, self._analysis, self._activated = section.main_line(), [], False
        self._pos = []
        self._session["current"] = [section.book.id, section.id]
        self._set_path(path)
        self._entered_line = True

    def play_line(self, section_id: str, uci: str) -> dict:
        """Take another named line's move from here (a row of the Variations tab)."""
        with self._lock:
            path = self._pos + [uci]
            self._switch_section(self._section.book.sections[section_id], path)
            return self._state()

    def _active_line(self) -> list[str]:
        """The line the arrow keys walk: the book line, or your analysis once you're in it."""
        return self._line if self._in_book(self._pos) else self._analysis

    def step(self, delta: int) -> dict:
        with self._lock:
            if delta < 0 and self._pos:
                self._set_path(self._pos[:-1])
            elif delta > 0:
                line = self._active_line()
                n = len(self._pos)
                if line[:n] == self._pos and len(line) > n:
                    self._set_path(line[: n + 1])
            return self._state()

    def home(self) -> dict:
        with self._lock:
            self._set_path([])
            return self._state()

    def end(self) -> dict:
        with self._lock:
            self._set_path(self._active_line())
            return self._state()

    def goto(self, ply: int) -> dict:
        with self._lock:
            line = self._active_line()
            self._set_path(line[: max(0, min(int(ply), len(line)))])
            return self._state()

    def goto_path(self, path: list[str]) -> dict:
        """Jump to a position: a move in the lists, a link in the book text."""
        with self._lock:
            self._set_path(path)
            return self._state()

    def play_variation(self, uci: str) -> dict:
        with self._lock:
            self._set_path(self._pos + [uci])
            return self._state()

    # ================= self-analysis =================

    def _self_state(self, path: list[str]) -> str:
        if self._known(path):
            return "idle"
        return "save" if self._activated else "pulse"

    def self_analysis(self) -> dict:
        """The pulsing button: the first click turns self-analysis on, then it saves."""
        with self._lock:
            path = self._path()
            state = self._self_state(path)
            if state == "pulse":
                self._activated = True
            elif state == "save":
                self._save_line(path)
            self._remember()
            return self._state()

    def _save_line(self, path: list[str]) -> None:
        # Only the line leading to this position is saved, never other sidelines tried.
        section, study = self._section, self._study()
        branch = next(i for i in range(len(path)) if not self._known(path[: i + 1]))
        cp, mate, text = self._evaluate(path)
        # The line joins the Variations list; the book's main line stays as it is.
        study.save_line(section.id, path, branch, _is_losing(branch, cp, mate), text)
        for i in range(branch + 1, len(path) + 1):
            found = self._evals.get((section.id, tuple(path[:i])))
            if found:
                study.set_eval(section.id, path[:i], found)
            self._request_eval(section, path[:i], urgent=i == len(path))

    def _evaluate(self, path: list[str]) -> tuple[int | None, int | None, str]:
        """The best eval to hand for the position, from White's side: (cp, mate, text).
        A shallow one is replaced once the background evaluation reaches EVAL_DEPTH."""
        board = self._board(path)
        if board.is_checkmate():
            return None, (-1 if board.turn == chess.WHITE else 1), "#"
        if board.is_game_over():
            return 0, None, "0.00"
        entry = self._eval_entry(self._section, path)
        fen, lines = self._latest
        live = lines[0] if fen == board.fen() and lines else None
        if live and (not entry or live.depth > entry["depth"]):
            return live.score_cp, live.mate, live.score_text()
        if entry:
            return entry["cp"], entry["mate"], entry["text"]
        return None, None, ""

    # ---- background evals of analysis positions ----

    def _eval_entry(self, section: Section, path: list[str]) -> dict | None:
        return self._evals.get((section.id, tuple(path))) or \
            self._study_for(section.book).eval_entry(section.id, path)

    def _request_eval(self, section: Section, path: list[str], urgent: bool) -> None:
        if self._bg is None or not self._engine_on or not path or section.node(path) is not None:
            return
        found = self._eval_entry(section, path)
        if found and found["depth"] >= EVAL_DEPTH:
            return
        board = self._board(path)
        if board.is_game_over():
            return
        self._bg.request((section, tuple(path)), board, self._on_bg_eval, urgent)

    def _on_bg_eval(self, key, line: Line) -> None:
        section, path = key
        entry = {"text": line.score_text(), "depth": line.depth,
                 "cp": line.score_cp, "mate": line.mate}
        with self._lock:
            old = self._eval_entry(section, list(path))
            if old and old["depth"] >= entry["depth"]:
                return
            self._evals[(section.id, path)] = entry
            study = self._study_for(section.book)
            if study.is_saved(section.id, list(path)):
                study.set_eval(section.id, list(path), entry)
                study.update_line_eval(section.id, list(path), entry["text"],
                                       lambda branch: _is_losing(branch, line.score_cp, line.mate))
            current = section is self._section
        if current:
            self._push("onEval", {"path": list(path), "eval": entry["text"]})

    def delete_line(self, line_id: str) -> dict:
        with self._lock:
            self._study().delete_line(line_id)
            self._remember()
            return self._state()

    def delete_lines_from(self, move: str | None = None) -> dict:
        """Delete your saved lines that continue from the current position (only those going
        on with `move`, if given), and the notes and evals on the positions that go with them.
        Book moves are never touched."""
        with self._lock:
            path = self._path()
            study, sid = self._study(), self._section.id
            study.delete_from(sid, path, move)
            study.forget_positions(sid, lambda p: self._known(p) or not p)
            self._evals = {k: v for k, v in self._evals.items()
                           if k[0] != sid or self._known(list(k[1]))
                           or self._analysis[:len(k[1])] == list(k[1])}
            self._remember()
            return self._state()

    def _noteable(self, path: list[str]) -> bool:
        """Your notes go on book positions and on saved lines, never on unsaved exploration.
        They're stored apart from the book: the book's own text can't be changed."""
        return self._known(path)

    def set_note(self, text: str) -> dict:
        with self._lock:
            path = self._path()
            if self._noteable(path):
                self._study().set_note(self._section.id, path, text)
                return {"ok": True}
            return {"ok": False}

    # ================= state for the UI =================

    def get_state(self) -> dict:
        with self._lock:
            return self._state()

    def _state(self) -> dict:
        if self._section is None:
            return {"empty": True}
        section, study = self._section, self._study()
        path = self._path()
        board = self._board()
        def entries(moves: list[str], start: int) -> list[dict]:
            out, replay = [], self._board(moves[:start])
            for i in range(start, len(moves)):
                sub = moves[: i + 1]
                node = section.node(sub)
                kind = "book" if node else (
                    "self" if study.is_saved(section.id, sub) else "explore")
                move = chess.Move.from_uci(moves[i])
                out.append({"san": replay.san(move), "nag": node.get("nag", "") if node else "",
                            "kind": kind, "path": sub, "index": i, "current": sub == path,
                            "eval": "" if node else self._eval_for(sub)})
                replay.push(move)
            return out

        main = entries(self._line, 0)
        branch = self._book_depth(self._analysis)
        attached = bool(self._analysis) and self._analysis[:branch] == self._line[:branch]
        # Your analysis block shows only at the position it leaves the book from, or while
        # you're inside it. Elsewhere the main line just marks where exploration happened.
        inside = not self._in_book(path) and self._analysis[:len(path)] == path
        analysis = entries(self._analysis, branch)             if attached and (len(path) == branch or inside) else []
        forks = {l["branch"] for l in study.lines
                 if l["section"] == section.id and l["path"][:l["branch"]] == self._line[:l["branch"]]}
        if attached:
            forks.add(branch)
        for e in main:
            e["fork"] = len(e["path"]) in forks

        dests: dict[str, list[str]] = {}
        for m in board.legal_moves:
            targets = dests.setdefault(chess.square_name(m.from_square), [])
            if chess.square_name(m.to_square) not in targets:
                targets.append(chess.square_name(m.to_square))
        last = board.move_stack[-1] if board.move_stack else None
        outcome = board.outcome()
        noted = self._noteable(path)
        return {
            "book": section.book.id, "section": section.id, "side": section.side,
            "engineLines": self._cached_lines(board),
            "heading": section.heading or section.title,
            "fen": board.fen(), "turn": "white" if board.turn else "black",
            "dests": dests, "check": board.is_check(), "gameOver": outcome is not None,
            "lastMove": [chess.square_name(last.from_square), chess.square_name(last.to_square)]
            if last else None,
            "status": self._status_text(board, outcome),
            "ply": len(path), "mainLine": main, "analysis": analysis, "branch": branch,
            "forkAtStart": 0 in forks,
            "variations": self._variations(path, board),
            "explanation": self._explanation(path),
            "self": self._self_state(path),
            "selfLinesHere": sum(1 for l in self._study().lines_through(section.id, path)
                                 if len(l["path"]) > len(path)),
            "evalPending": bool(self._bg) and self._engine_on and
                           self._bg.pending((section, tuple(path))),
            "enteredLine": self.__dict__.pop("_entered_line", False),
            "noteEnabled": noted,
            "note": study.note(section.id, path) if noted else "",
        }

    # ================= memorization mode =================

    def drill(self) -> dict:
        """The section's book main line, position by position, for memorization mode.
        positions[i] is the position after i moves; moves[i] is the book move from it."""
        with self._lock:
            section = self._section
            moves = section.main_line()
            board, positions, label = chess.Board(), [], ""
            for i in range(len(moves) + 1):
                node = section.node(moves[:i]) if i else None
                dests: dict[str, list[str]] = {}
                for m in board.legal_moves:
                    dests.setdefault(chess.square_name(m.from_square), []).append(
                        chess.square_name(m.to_square))
                last = board.move_stack[-1] if board.move_stack else None
                text = ("\n\n".join(t for t in (node.get("before", ""), node.get("text", ""))
                                     if t) if node else section.intro)
                positions.append({
                    "fen": board.fen(), "turn": "white" if board.turn else "black",
                    "dests": {k: sorted(set(v)) for k, v in dests.items()},
                    "check": board.is_check(),
                    "lastMove": [chess.square_name(last.from_square),
                                 chess.square_name(last.to_square)] if last else None,
                    "label": label, "text": text,
                    "outro": section.outro if i == len(moves) else "",
                })
                if i < len(moves):
                    move = chess.Move.from_uci(moves[i])
                    label = (f"{board.fullmove_number}." if board.turn else
                             f"{board.fullmove_number}...") + board.san(move)
                    board.push(move)
            return {"side": section.side, "heading": section.heading or section.title,
                    "moves": moves, "positions": positions}

    def _variations(self, path: list[str], board: chess.Board) -> list[dict]:
        section, study = self._section, self._study()
        out = []
        node = section.node(path)
        for i, child in enumerate(node.get("children", []) if node else []):
            out.append({"uci": child["uci"], "san": child["san"], "nag": child.get("nag", ""),
                        "kind": "book", "main": i == 0})
        listed = {v["uci"] for v in out}
        for uci, group in section.book.lines_from(path, section):   # other sections' lines
            if uci in listed:
                continue
            listed.add(uci)
            first = group[0]
            name = _line_name(group)
            out.append({"uci": uci, "san": board.san(chess.Move.from_uci(uci)),
                        "kind": "line", "main": False, "section": first.id, "name": name,
                        "count": len(group)})
        # moves that turn off into a named variation (another section): shown with a V
        # arrow. Never the main line, the moves that lead to this section's own position, or
        # moves into the openings it belongs to: those are the way here, not a turn off it.
        book, own = section.book, section.start_path()
        ancestors, up = set(), book.parent.get(section.id)
        while up:
            ancestors.add(up)
            up = book.parent.get(up)
        for v in out:
            nxt = path + [v["uci"]]
            if v.get("main") or own[:len(nxt)] == nxt:
                continue
            entered = book.entering(nxt, section)
            if entered and entered.id not in ancestors:
                v["enters"] = {"section": entered.id, "name": entered.title}
        through = [l for l in study.lines_through(section.id, path) if len(l["path"]) > len(path)]
        for l in through:
            uci = l["path"][len(path)]
            if uci in listed:
                continue
            listed.add(uci)
            group = [x for x in through if x["path"][len(path)] == uci]
            out.append({"uci": uci, "san": board.san(chess.Move.from_uci(uci)),
                        "kind": "self", "main": False,
                        "losing": any(x["losing"] for x in group),
                        "eval": group[0].get("eval", ""), "lineId": group[0]["id"],
                        "count": len(group)})
        return out

    def _explanation(self, path: list[str]) -> dict:
        section = self._section
        nodes = section.nodes_along(path)
        out = {"intro": "" if path else section.intro, "outro": "",
               "before": "", "text": "", "inherited": "", "fromMove": "",
               "page": None, "diagram": None, "offBook": len(nodes) < len(path),
               "annotations": []}      # what the annotated phrases show on the board

        def annotate(texts: dict, entries: list) -> None:
            """Link the phrases that have an annotation. `texts` gives the text for a key of
            `out` and the position it talks about."""
            if entries:
                out.update(weave(texts, entries, out["annotations"],
                                 lambda t: find_position(t, section.book, self._books))[0])

        if not path:
            annotate({"intro": (section.intro, chess.Board())}, section.annotations)
        if path and len(nodes) == len(path):
            node = nodes[-1]
            out.update(before=node.get("before", ""), text=node.get("text", ""),
                       page=node.get("page"), diagram=node.get("diagram"))
            annotate(node_texts(node, path[:-1]), node.get("annotations"))
            if path == section.main_line():
                out["outro"] = section.outro
                annotate({"outro": (section.outro, board_after(path))}, section.annotations)
        if not (out["intro"] or out["before"] or out["text"]):
            # Nothing said about this exact position: show the latest comment on the way here.
            board, said = chess.Board(), None
            for node in nodes:
                move = chess.Move.from_uci(node["uci"])
                label = (f"{board.fullmove_number}." if board.turn else
                         f"{board.fullmove_number}...") + board.san(move)
                board.push(move)
                if node.get("text"):
                    out["inherited"], out["fromMove"] = node["text"], label
                    out["page"] = node.get("page")
                    said = node, board.copy()
            if said:
                annotate({"inherited": (said[0]["text"], said[1])}, said[0].get("annotations"))
        if out["page"]:
            out["bookPage"] = out["page"] - section.book.page_offset
        return out

    @staticmethod
    def _status_text(board: chess.Board, outcome) -> str:
        if outcome is None:
            return ("White" if board.turn else "Black") + " to move"
        if outcome.termination == chess.Termination.CHECKMATE:
            return "Checkmate: " + ("White" if outcome.winner else "Black") + " wins"
        return "Draw: " + outcome.termination.name.replace("_", " ").lower()

    # ================= engine =================

    def engine_status(self) -> dict:
        return {**self._engine_status, "on": self._engine_on}

    def set_engine(self, on: bool) -> dict:
        self._engine_on = bool(on)
        if self._live:
            if self._engine_on:
                with self._lock:
                    self._position_changed()      # restarts the search and the eval timer
            else:
                self._live.stop()
        return self.engine_status()

    def _position_changed(self) -> None:
        self._remember()
        if self._live and self._engine_on:
            self._live.start(self._board())
            # saved lines' positions without a full-depth eval wait behind the current one
            section = self._section
            for line in self._study().lines:
                if line["section"] == section.id:
                    for i in range(line["branch"] + 1, len(line["path"]) + 1):
                        self._request_eval(section, line["path"][:i], urgent=False)
            if self._pos and not self._in_book(self._pos):
                self._request_eval(section, list(self._pos), urgent=True)

    def _eval_for(self, path: list[str]) -> str:
        section = self._section
        found = self._eval_entry(section, path)
        return found["text"] if found else ""

    def _cached_lines(self, board: chess.Board) -> dict | None:
        """Lines already found for this position, so the panel shows them at once."""
        lines = self._live.cached(board) if self._live and self._engine_on else None
        if not lines:
            return None
        return {"fen": board.fen(), "lines": [_line_payload(l) for l in lines]}

    def _on_lines(self, board: chess.Board, lines: list[Line]) -> None:
        self._latest = (board.fen(), lines)
        self._push("onEngine", {"fen": board.fen(), "lines": [_line_payload(l) for l in lines]})

    def _start_engine(self) -> None:
        try:
            self._engine = Engine()
        except Exception as exc:  # missing exe, blocked by antivirus, ...
            self._engine_status = {"state": "error", "name": "", "message": str(exc)}
        else:
            self._live = LiveAnalysis(self._engine, self._on_lines)
            self._bg = BackgroundEvaluator(depth=EVAL_DEPTH)
            self._engine_status = {"state": "ready", "name": self._engine.name, "message": ""}
        self._push("onEngineStatus", self.engine_status())
        with self._lock:
            self._position_changed()

    # ================= plumbing =================

    def _push(self, fn: str, payload: dict) -> None:
        if self._window is not None:
            try:
                self._window.evaluate_js(f"window.ov && window.ov.{fn}({json.dumps(payload)})")
            except Exception:
                pass  # window closing

    def _shutdown(self) -> None:
        if self._bg:
            self._bg.close()
        self._remember()
        self._forget_unsaved()
        if self._live:
            self._live.stop()
        if self._engine:
            self._engine.close()


def create_window(api: Api, title: str = "OpenView Chess") -> webview.Window:
    window = webview.create_window(
        title, url=(app_dir() / "ui" / "index.html").as_uri(), js_api=api,
        width=1500, height=900, min_size=(1100, 680), maximized=True,
        background_color="#1b1c1f")
    api._window = window
    window.events.closed += api._shutdown
    return window


def run() -> None:
    api = Api()
    create_window(api)
    webview.start(api._start_engine, debug="--debug" in sys.argv)
