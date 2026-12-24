"""Annotations: short notes that tell the board how to act out a phrase of a book's text. The
reader never sees them.

    ["attacking the bishop", "ng4->Be3"]

This file reads the notation (docs/visual-concepts.md), checks every claim against the real
position, and turns it into plain drawing steps for ui/explain-board.js. The page knows no
chess: whatever reaches it has already been checked. An annotation that fails is left out.

They live in annotations/<book id>.json, apart from the book. That file quotes nothing: it
says where in a text a phrase is, and names the text by a hash, so without the book it does
nothing, and if the text ever changes its annotations are left out.

    python -m openview.annotations books/sicilian.ovbook      check a book's annotations

A piece is its FEN letter and square: Nc3 is White's knight, pd6 Black's pawn. Moves are
ordinary notation (Black's knight move is Nc6), and `--` skips a turn. A phrase can hold several
ideas, separated by `next` or `or`: the reader clicks once for each.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Callable, Iterator

import chess

_PIECE = re.compile(r"([KQRBNPkqrbnp])([a-h][1-8])\Z")
_SQUARE = re.compile(r"[KQRBNPkqrbnp]?([a-h][1-8])\Z")
_RAY = re.compile(r"([KQRBNPkqrbnp][a-h][1-8])->(?:([KQRBNPkqrbnp]?[a-h][1-8])(->)?)?\Z")
_MOVE = re.compile(r"((?:[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?|O-O(?:-O)?)[+#]?)([!?]{0,2})\Z")
_MARKUP = re.compile(r"(\[\[[^\]]+\]\]|\*[^*]+\*)")     # the same split as richText() in app.js

_AREAS: dict[str, Callable[[int, int], bool]] = {       # file and rank, 0 to 7
    "kingside": lambda f, r: f > 4,
    "queenside": lambda f, r: f < 3,
    "center": lambda f, r: 1 < f < 6 and 1 < r < 6,
    "dark": lambda f, r: (f + r) % 2 == 0,
    "light": lambda f, r: (f + r) % 2 == 1,
}
_LINKS = ("then", "next", "or")
_IDEAS = ("next", "or")                                 # these wait for the reader's next click
_HOME = {chess.KNIGHT: "bg", chess.BISHOP: "cf", chess.QUEEN: "d"}   # files they start on

FindPosition = Callable[[str], chess.Board]


class AnnotationError(ValueError):
    pass


def _name(square: int) -> str:
    return chess.square_name(square)


def _color(color: bool) -> str:
    return "White" if color else "Black"


def _direction(a: int, b: int) -> tuple[int, int] | None:
    """One step from `a` toward `b`, if they share a rank, file or diagonal."""
    df = chess.square_file(b) - chess.square_file(a)
    dr = chess.square_rank(b) - chess.square_rank(a)
    if a == b or (df and dr and abs(df) != abs(dr)):
        return None
    return (df > 0) - (df < 0), (dr > 0) - (dr < 0)


def _walk(square: int, step: tuple[int, int]):
    """The squares after `square` in one direction, to the edge of the board."""
    f, r = chess.square_file(square) + step[0], chess.square_rank(square) + step[1]
    while 0 <= f < 8 and 0 <= r < 8:
        yield chess.square(f, r)
        f, r = f + step[0], r + step[1]


class _Reader:
    """Reads one annotation, keeping the position up to date as its moves are played."""

    def __init__(self, note: str, board: chess.Board, find: FindPosition | None):
        self.words = note.split()
        self.at = 0
        self.start = board.copy(stack=False)
        self.board = board.copy(stack=False)
        self.find = find
        self.held: set[int] = set()    # pieces shown frozen or bounced: they can't advance
        self.steps: list[dict] = []

    def read(self) -> list[dict]:
        if not self.words:
            raise AnnotationError("the annotation is empty")
        while self.at < len(self.words):
            word = self.words[self.at]
            self.at += 1
            ray = _RAY.match(word)
            if ray:
                self._ray(ray)
            elif word in _LINKS:
                if not self.steps or self.steps[-1]["do"] in _LINKS:
                    raise AnnotationError(f"`{word}` needs something before it")
                if word == "or":
                    self.board, self.held = self.start.copy(stack=False), set()
                self._step(word)
            elif word == "--":
                self._skip(self.board)
            elif word in _TERMS:
                _TERMS[word](self)
            else:
                self._move(word)
        if not self.steps:
            raise AnnotationError("the annotation shows nothing")
        if self.steps[-1]["do"] in _LINKS:
            raise AnnotationError(f"`{self.steps[-1]['do']}` needs something after it")
        return self.steps

    # ---------- helpers ----------

    def _step(self, do: str, **data) -> None:
        self.steps.append({"do": do, **data})

    def _next(self, term: str) -> str:
        if self.at >= len(self.words):
            raise AnnotationError(f"`{term}` stops too early")
        self.at += 1
        return self.words[self.at - 1]

    def _man(self, word: str) -> int:
        """The square of a piece written like Nc3, which must really be there."""
        m = _PIECE.match(word)
        if not m:
            raise AnnotationError(f"{word!r} should be a piece and square, like Nc3 or pd6")
        square, piece = chess.parse_square(m[2]), chess.Piece.from_symbol(m[1])
        if self.board.piece_at(square) != piece:
            raise AnnotationError(f"there is no {_color(piece.color)} "
                                  f"{chess.piece_name(piece.piece_type)} on {m[2]}")
        return square

    def _spot(self, word: str) -> int:
        """A square, written bare (d5) or with the piece that stands on it (pd5)."""
        m = _SQUARE.match(word)
        if not m:
            raise AnnotationError(f"{word!r} should be a square, like d5")
        return self._man(word) if len(word) == 3 else chess.parse_square(m[1])

    @staticmethod
    def _skip(board: chess.Board) -> None:
        if board.is_check():
            raise AnnotationError(f"{_color(board.turn)} is in check and can't skip a turn")
        board.push(chess.Move.null())

    @staticmethod
    def _san(word: str, board: chess.Board) -> tuple[chess.Move, str]:
        """A legal move and the !/? mark after it."""
        m = _MOVE.match(word)
        if not m:
            raise AnnotationError(f"{word!r} isn't a move or a term")
        try:
            return board.parse_san(m[1]), m[2]
        except chess.AmbiguousMoveError:
            raise AnnotationError(f"more than one piece can play {word}") from None
        except ValueError:
            pass
        hint = ""
        if not board.is_check():
            other = board.copy(stack=False)
            other.push(chess.Move.null())
            try:
                other.parse_san(m[1])
                hint = f" (it's {_color(board.turn)}'s turn: put -- before it to skip that)"
            except ValueError:
                pass
        raise AnnotationError(f"{_color(board.turn)} can't play {word} here{hint}")

    def _guards_from(self, symbol: str, square: int, target: int) -> bool:
        """Would this piece guard `target` if it stood on `square`?"""
        board = self.board.copy(stack=False)
        board.set_piece_at(square, chess.Piece.from_symbol(symbol))
        return target in board.attacks(square)

    def _chasers(self, square: int, color: bool) -> list[int]:
        """`color`'s pawns that guard `square` or could still advance to guard it."""
        ahead = -1 if color else 1       # Black's pawns come down the board, White's up it
        return [p for p in self.board.pieces(chess.PAWN, color)
                if p not in self.held
                and abs(chess.square_file(p) - chess.square_file(square)) == 1
                and (chess.square_rank(p) - chess.square_rank(square)) * ahead > 0]

    # ---------- moves ----------

    def _move(self, word: str) -> None:
        board = self.board
        move, mark = self._san(word, board)
        step = {"from": _name(move.from_square), "to": _name(move.to_square)}
        if board.is_en_passant(move):
            step["take"] = _name(chess.square(chess.square_file(move.to_square),
                                              chess.square_rank(move.from_square)))
        elif board.is_capture(move):
            step["take"] = step["to"]
        if board.is_castling(move):
            rank, short = step["to"][1], board.is_kingside_castling(move)
            step["rook"] = [("h" if short else "a") + rank, ("f" if short else "d") + rank]
        if move.promotion:
            step["promote"] = chess.Piece(move.promotion, board.turn).symbol()
        if mark in ("?", "??"):
            step["mistake"] = True
        self._step("move", **step)
        self.held.discard(move.from_square)
        self.held.discard(move.to_square)
        board.push(move)

    # ---------- rays ----------

    def _ray(self, m: re.Match) -> None:
        board, a = self.board, self._man(m[1])
        piece = board.piece_at(a)
        slides = piece.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN)

        def hit(square: int) -> str | None:
            color = board.color_at(square)
            return None if color is None else "own" if color == piece.color else "foe"

        if not m[2]:                                     # everything it sees
            if slides:
                last = {}                                # the far end in each direction
                for q in sorted(board.attacks(a), key=lambda q: chess.square_distance(a, q)):
                    last[_direction(a, q)] = q
                ends = list(last.values())
            else:
                ends = list(board.attacks(a))
            if not ends:
                raise AnnotationError(f"{m[1]} sees nothing")
            beams = [{"to": _name(q), "hit": "foe" if hit(q) == "foe" else None} for q in ends]
            return self._step("ray", **{"from": _name(a), "beams": beams})

        b = self._spot(m[2])
        if b not in board.attacks(a):
            raise AnnotationError(f"{m[1]} doesn't reach {_name(b)}")
        beam = {"to": _name(b), "hit": hit(b)}
        if m[3]:                                         # ...and on through it
            if not slides:
                raise AnnotationError(f"{m[1]} can't see through {_name(b)}")
            end = None
            for end in _walk(b, _direction(a, b)):
                if board.piece_at(end):
                    break
            if end is None:
                raise AnnotationError(f"there is nothing behind {_name(b)}")
            beam["through"] = {"to": _name(end), "hit": hit(end)}
        self._step("ray", **{"from": _name(a), "beams": [beam]})

    # ---------- the other animations ----------

    def _control(self) -> None:
        word = self._next("control")
        a, q = self._man(word), self._spot(self._next("control"))
        if q not in self.board.attacks(a):
            raise AnnotationError(f"{word} doesn't guard {_name(q)}")
        if self.board.color_at(q) == (not self.board.color_at(a)):
            raise AnnotationError(f"{_name(q)} holds an enemy piece: that's a ray, not control")
        self._step("control", **{"from": _name(a), "to": _name(q)})

    def _freeze(self) -> None:
        q = self._man(self._next("freeze"))
        self.held.add(q)
        self._step("freeze", at=_name(q))

    def _weak(self) -> None:
        self._step("weak", at=_name(self._man(self._next("weak"))))

    def _break(self) -> None:
        self._step("break", at=_name(self._spot(self._next("break"))))

    def _bounce(self) -> None:
        word = self._next("bounce")
        piece, dash, target = word.partition("-")
        if not dash:
            raise AnnotationError(f"{word!r} should be a piece and where it wants to go, like pd6-d5")
        a, b = self._man(piece), self._spot(target)
        if not self._could_go(a, b):
            raise AnnotationError(f"{piece} doesn't move to {_name(b)} even on an empty board")
        # It runs into the first piece in the way, or into the square itself.
        way = [q for q in chess.SquareSet.between(a, b) if self.board.piece_at(q)]
        wall = min(way, key=lambda q: chess.square_distance(a, q)) if way else b
        self.held.add(a)
        self._step("bounce", **{"from": _name(a), "to": _name(wall)})

    def _could_go(self, a: int, b: int) -> bool:
        """Could the piece on `a` go to `b` if nothing stood in its way?"""
        piece = self.board.piece_at(a)
        df = abs(chess.square_file(a) - chess.square_file(b))
        dr = chess.square_rank(b) - chess.square_rank(a)
        if piece.piece_type == chess.PAWN:
            dr = dr if piece.color else -dr
            if df:
                return df == 1 and dr == 1 and self.board.color_at(b) == (not piece.color)
            return dr == 1 or (dr == 2 and chess.square_rank(a) == (1 if piece.color else 6))
        if piece.piece_type == chess.KING and _name(a) == ("e1" if piece.color else "e8"):
            if not dr and df == 2:
                return True                              # castling
        alone = chess.BaseBoard.empty()
        alone.set_piece_at(a, piece)
        return b in alone.attacks(a)

    def _unguarded(self) -> None:
        board = self.board
        word, _, guards = self._next("unguarded").partition(":")
        q = self._spot(word)
        fading: list[tuple[str, int, bool]] = []         # symbol, square, really there?
        for guard in guards.split(",") if guards else []:
            if guard in ("p", "P", "n", "N"):            # every place one could guard it from
                color = guard.isupper()
                real = (self._chasers(q, color) if guard in "pP" else
                        [s for s in board.pieces(chess.KNIGHT, color) if q in board.attacks(s)])
                if real:
                    raise AnnotationError(f"the {_color(color)} {'pawn' if guard in 'pP' else 'knight'} "
                                          f"on {_name(real[0])} can guard {_name(q)}")
                fading += [(guard, s, False) for s in chess.SQUARES
                           if s != q and not board.piece_at(s)
                           and not (guard in "pP" and chess.square_rank(s) in (0, 7))
                           and self._guards_from(guard, s, q)]
                continue
            m = _PIECE.match(guard)
            if not m or m[1] in "kK":
                raise AnnotationError(f"{guard!r} should be p, n, or a piece and square like nf6")
            s = chess.parse_square(m[2])
            real = board.piece_at(s) is not None
            if real:
                self._man(guard)                         # the same piece, not another one
            if s == q or not self._guards_from(m[1], s, q):
                raise AnnotationError(f"{guard} wouldn't guard {_name(q)}")
            fading.append((m[1], s, real))
        if not guards and board.piece_at(q):
            guard = next(iter(board.attackers(board.color_at(q), q)), None)
            if guard is not None:
                raise AnnotationError(f"{_name(q)} is guarded from {_name(guard)}")
        for _, s, real in fading:
            if real:
                board.remove_piece_at(s)
        self._step("unguarded", at=_name(q), pieces=[[p, _name(s), real] for p, s, real in fading])

    def _outpost(self) -> None:
        word = self._next("outpost")
        q = self._man(word)
        color = self.board.color_at(q)
        if not self.board.attackers(color, q) & self.board.pieces(chess.PAWN, color):
            raise AnnotationError(f"no pawn supports {word}, so it isn't an outpost")
        chasers = self._chasers(q, not color)
        if chasers:
            raise AnnotationError(f"the pawn on {_name(chasers[0])} could still chase {word} away")
        self._step("outpost", at=_name(q))

    def _fill(self) -> None:
        word = self._next("fill")
        if word in _AREAS:
            inside = _AREAS[word]
            squares = [q for q in chess.SQUARES
                       if inside(chess.square_file(q), chess.square_rank(q))]
        elif _PIECE.match(word):
            at = self._man(word)
            squares = [q for q in chess.SQUARES if chess.square_distance(at, q) < 2]
        else:
            raise AnnotationError(f"`fill` takes {', '.join(_AREAS)} or a piece, not {word!r}")
        self._step("fill", squares=[_name(q) for q in squares])

    def _lane(self) -> None:
        word = self._next("lane")
        ends = re.match(r"([a-h][1-8])-([a-h][1-8])\Z", word)
        if re.match(r"[a-h]\Z", word):
            a, b = chess.parse_square(word + "1"), chess.parse_square(word + "8")
        elif re.match(r"[1-8]\Z", word):
            a, b = chess.parse_square("a" + word), chess.parse_square("h" + word)
        elif ends:
            a, b = chess.parse_square(ends[1]), chess.parse_square(ends[2])
        else:
            raise AnnotationError(f"{word!r} should be a file (c), a rank (3) or two ends (a8-h1)")
        step = _direction(a, b)
        if step is None:
            raise AnnotationError(f"{word} isn't a straight line")
        squares = [a]
        for q in _walk(a, step):
            squares.append(q)
            if q == b:
                break
        state, gate = self._next("lane"), None
        if state == "shut":
            gate = self._spot(self._next("lane"))
            if gate not in squares or not self.board.piece_at(gate):
                raise AnnotationError(f"nothing on {_name(gate)} shuts {word}")
        elif state != "open":
            raise AnnotationError("`lane` should end in open, or in shut and a square")
        elif word in "abcdefgh":
            line = chess.SquareSet(squares)
            if all(self.board.pieces(chess.PAWN, c) & line for c in chess.COLORS):
                raise AnnotationError(f"both sides have a pawn on the {word}-file: it isn't open")
        self._step("lane", squares=[_name(q) for q in squares],
                   gate=_name(gate) if gate is not None else None)

    def _threat(self) -> None:
        word, board = self._next("threat"), self.board
        if word == "--":                                 # the side that isn't to move
            board = board.copy(stack=False)
            self._skip(board)
            word = self._next("threat")
        move, _ = self._san(word, board)
        self._step("threat", **{"from": _name(move.from_square), "to": _name(move.to_square)})

    def _count(self) -> None:
        word, board = self._next("count"), self.board
        if word in ("kingside", "queenside", "developed"):
            who = [q for q, p in board.piece_map().items()
                   if (self._developed(q, p) if word == "developed" else
                       p.piece_type == chess.PAWN
                       and _AREAS[word](chess.square_file(q), chess.square_rank(q)))]
            if not who:
                raise AnnotationError(f"there is nothing to count for {word}")
            who.sort(key=lambda q: (not board.color_at(q), chess.square_file(q)))
            at = {"kingside": "g5", "queenside": "b5", "developed": "d5"}[word]
            return self._step("count", at=at, group=True, who=[_name(q) for q in who])
        q = self._spot(word)
        first = board.color_at(q) if board.piece_at(q) else chess.WHITE
        who = self._bearing_on(q, first) + self._bearing_on(q, not first)
        if not who:
            raise AnnotationError(f"nothing attacks or guards {_name(q)}")
        self._step("count", at=_name(q), group=False, who=[_name(s) for s in who])

    def _bearing_on(self, q: int, color: bool) -> list[int]:
        """`color`'s pieces that attack `q`, nearest first, with those lined up behind them:
        a queen behind a pawn on the same diagonal counts too."""
        board, out = self.board.copy(stack=False), []
        while True:
            more = list(board.attackers(color, q))
            if not more:
                return out
            out += sorted(more, key=lambda s: (chess.square_distance(s, q), s))
            for s in more:
                board.remove_piece_at(s)

    @staticmethod
    def _developed(q: int, piece: chess.Piece) -> bool:
        """Off its starting square (rooks don't count; a king counts once it has castled)."""
        file, home = _name(q)[0], chess.square_rank(q) == (0 if piece.color else 7)
        if piece.piece_type == chess.KING:
            return home and file in "bcgh"
        return piece.piece_type in _HOME and not (home and file in _HOME[piece.piece_type])

    def _jump(self) -> None:
        target = self._next("jump")
        if self.find is None:
            raise AnnotationError("there are no other positions to jump to here")
        self.board, self.held = self.find(target).copy(stack=False), set()
        self._step("jump", fen=self.board.fen())


_TERMS = {
    "control": _Reader._control, "freeze": _Reader._freeze, "bounce": _Reader._bounce,
    "break": _Reader._break, "weak": _Reader._weak, "unguarded": _Reader._unguarded,
    "outpost": _Reader._outpost, "fill": _Reader._fill, "lane": _Reader._lane,
    "threat": _Reader._threat, "count": _Reader._count, "jump": _Reader._jump,
}


def compile_note(note: str, board: chess.Board, find: FindPosition | None = None) -> dict:
    """The drawing steps for one annotation played from `board`. Raises AnnotationError."""
    steps = _Reader(note, board, find).read()
    return {"fen": board.fen(), "ideas": 1 + sum(s["do"] in _IDEAS for s in steps), "steps": steps}


def find_position(target: str, book, books: dict) -> chess.Board:
    """What `jump` goes to: `start`, a section (its opening position), a section and a number
    of main-line moves (`alapin:12`), either in another book (`giri-italian/plans:8`), or a
    FEN with _ for its spaces."""
    if target == "start":
        return chess.Board()
    if target.count("/") == 7:
        try:
            return chess.Board(target.replace("_", " "))
        except ValueError as exc:
            raise AnnotationError(f"{target!r} isn't a position: {exc}") from None
    m = re.match(r"(?:([a-z0-9-]+)/)?([a-z0-9-]+)(?::(\d+))?\Z", target)
    home = books.get(m[1]) if m and m[1] else book
    section = home.sections.get(m[2]) if m and home else None
    if section is None:
        raise AnnotationError(f"there is no section {target!r} to jump to")
    path = section.start_path()
    if m[3]:
        path = section.main_line()[:int(m[3])]
        if len(path) < int(m[3]):
            raise AnnotationError(f"{m[2]}'s main line is only {len(path)} moves long")
    return board_after(path)


def board_after(path: list[str]) -> chess.Board:
    board = chess.Board()
    for uci in path:
        board.push_uci(uci)
    return board


def weave(texts: dict[str, tuple[str, chess.Board]], entries: list, ready: list[dict],
          find: FindPosition | None = None) -> tuple[dict[str, str], list[str]]:
    """Attach annotations to the texts they quote. `texts` gives each text and the position
    it talks about. Returns the texts, with each quoted phrase turned into the link
    `[[phrase|@n]]`, and what was wrong with the annotations that were left out. The drawing
    steps are added to `ready`; n is their place in it."""
    out = {key: text for key, (text, _) in texts.items()}
    problems: list[str] = []
    for entry in entries or []:
        if not (isinstance(entry, (list, tuple)) and len(entry) == 2
                and all(isinstance(part, str) and part.strip() for part in entry)):
            problems.append(f"{entry!r} should be [phrase, annotation]")
            continue
        phrase, note = entry
        for key in out:
            parts = _MARKUP.split(out[key])              # every other part is markup
            i = next((i for i in range(0, len(parts), 2) if phrase in parts[i]), None)
            if i is not None:
                break
        else:
            problems.append(f"{phrase!r} isn't in the text as plain words, or overlaps another phrase")
            continue
        if re.search(r"[\[\]|*]|\n\n", phrase):
            problems.append(f"{phrase!r} can't contain markup")
            continue
        try:
            ready.append(compile_note(note, texts[key][1], find))
        except AnnotationError as exc:
            problems.append(f"{phrase!r}: {note}: {exc}")
            continue
        parts[i] = parts[i].replace(phrase, f"[[{phrase}|@{len(ready) - 1}]]", 1)
        out[key] = "".join(parts)
    return out, problems


def text_key(path: list[str], text: str) -> str:
    """Names a text by the moves that lead to its position and its wording, so a text that
    several sections share needs its annotations only once."""
    return hashlib.sha1(f"{' '.join(path)}\n{text}".encode()).hexdigest()[:12]


def section_texts(section) -> Iterator[tuple[dict, list[str], str]]:
    """Every text in a section: the dict its `annotations` go in, the moves to the position
    it talks about, and the text."""
    def walk(nodes: list[dict], path: list[str]):
        for node in nodes:
            here = path + [node["uci"]]
            yield node, path, node.get("before", "")
            yield node, here, node.get("text", "")
            yield from walk(node.get("children", []), here)

    yield vars(section), [], section.intro
    yield vars(section), section.main_line(), section.outro
    yield from walk(section.root["children"], [])


def add_annotations(book, file: Path) -> int:
    """Put the annotations from annotations/<book id>.json on the book's texts. Returns how
    many texts it annotates that the book doesn't have (any more)."""
    data = json.loads(file.read_text(encoding="utf-8"))
    if data.get("format") != "openview-annotations" or data.get("version") != 1:
        raise ValueError("not an annotations file this app reads")
    texts, found = data["texts"], set()
    for holder, path, text in (t for s in book.sections.values() for t in section_texts(s)):
        key = text_key(path, text)
        if text and key in texts:
            found.add(key)
            holder["annotations"] = [*(holder.get("annotations") or []),
                                     *([text[at:at + size], note] for at, size, note in texts[key])]
    return len(texts) - len(found)


def check_section(section, books: dict) -> tuple[int, list[str]]:
    """How many annotations a section has, and what is wrong with any of them."""
    def find(target: str) -> chess.Board:
        return find_position(target, section.book, books)

    total, problems = 0, []

    def check(where: str, texts: dict, entries: list) -> None:
        nonlocal total
        total += len(entries)
        problems.extend(f"{section.id}, {where}: {p}" for p in weave(texts, entries, [], find)[1])

    check("intro/outro", {"intro": (section.intro, chess.Board()),
                          "outro": (section.outro, board_after(section.main_line()))},
          section.annotations)

    def walk(nodes: list[dict], path: list[str], moves: str) -> None:
        for node in nodes:
            line = f"{moves} {node['san']}".strip()
            if node.get("annotations"):
                check(line, node_texts(node, path), node["annotations"])
            walk(node.get("children", []), path + [node["uci"]], line)

    walk(section.root["children"], [], "")
    return total, problems


def node_texts(node: dict, before: list[str]) -> dict[str, tuple[str, chess.Board]]:
    """A move's two texts and their positions: `before` talks about the position the move was
    played from, `text` about the one it leads to."""
    return {"before": (node.get("before", ""), board_after(before)),
            "text": (node.get("text", ""), board_after(before + [node["uci"]]))}


def main(files: list[str]) -> int:
    from .library import load_library

    failed = 0
    for file in map(Path, files):
        books = load_library([file.parent])
        book = next((b for b in books.values() if b.file == file), None)
        if book is None:
            print(f"{file}: no such book")
            failed += 1
            continue
        total = 0
        for section in book.sections.values():
            n, problems = check_section(section, books)
            total += n
            failed += len(problems)
            for problem in problems:
                print(f"  {problem}")
        print(f"{file.name}: {total} annotations checked")
    if failed:
        print(f"{failed} left out")
    return 1 if failed else 0


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
