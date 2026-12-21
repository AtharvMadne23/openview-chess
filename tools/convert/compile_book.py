"""Compile a book's sources (books_src/<book>/) into one .ovbook file.

    python tools/convert/compile_book.py books_src/fine-ideas books/fine-ideas.ovbook

Source layout
-------------
book.json     {"id", "title", "author", "year", "chapters": [{"id", "title", "subtitle",
               "sections": ["file.ovsrc", ...]}]}
*.ovsrc       one opening section. Header lines `@key: value` (id, title, pages, side), then
              a PGN-like body written in the book's own notation:

    {Text before the first move is the section intro. [p15]}
    1 P-K4 P-K4 2 P-Q4 {Explanation of the position after 2 P-Q4. [D2]}
      ( 2 ... P-Q3 {text} 3 Kt-KB3 )      variation = alternative to the move before it
    2 ... PxP 3 QxP ...
    @outro {Closing text of the section.}

  * moves may be descriptive (P-K4, KtxP, O-O) or modern (@exd5) when the book's own
    move is ambiguous; every move is checked against the board.
  * [p15] sets the PDF page from here on; [D2] marks the book's diagram No. 2.
  * <<5 ... B-K2; 6 B-Q2>> inside text is a move reference: it is checked, translated
    to modern notation and becomes a link that jumps to that position.
    A reference prefers the line the previous one went into; <<~...>> marks an aside
    ("instead of ...") that doesn't steer the next one.
  * <<fig FEN|caption>> shows a static diagram (e.g. a pawn skeleton).
  * *word* is emphasis; a blank line inside text starts a new paragraph.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from descriptive import NotationError, Origins, is_san, resolve, split_annotation  # noqa: E402

FORMAT_VERSION = 1


class SourceError(Exception):
    pass


@dataclass
class Node:
    board: chess.Board                    # position after this node's move
    origins: Origins
    parent: "Node | None" = None
    move: chess.Move | None = None
    san: str = ""
    desc: str = ""
    nag: str = ""
    text: str = ""
    before: str = ""
    page: int | None = None
    diagram: int | None = None
    children: list["Node"] = field(default_factory=list)

    @property
    def ply(self) -> int:
        return len(self.board.move_stack)

    def path(self) -> list[str]:
        out, n = [], self
        while n.parent is not None:
            out.append(n.move.uci())
            n = n.parent
        return out[::-1]

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


TOKEN = re.compile(r"""
    (?P<comment>\{[^}]*\})
  | (?P<open>\()
  | (?P<close>\))
  | (?P<directive>@outro)
  | (?P<number>\d+(?:\s*\.+)?(?=\s|$))
  | (?P<dots>\.{2,})
  | (?P<sep>[;,])
  | (?P<move>[^\s(){};,]+(?:\s+e\.\s?p\.)?)
""", re.X)


def move_label(board_before: chess.Board, move: chess.Move, force_number: bool) -> str:
    n = board_before.fullmove_number
    san = board_before.san(move)
    if board_before.turn == chess.WHITE:
        return f"{n}.{san}"
    return f"{n}...{san}" if force_number else san


class SectionCompiler:
    def __init__(self, path: Path):
        self.path = path
        self.page: int | None = None
        self.meta: dict[str, str] = {}
        self.intro = ""
        self.outro = ""
        start = chess.Board()
        self.root = Node(board=start, origins=Origins(start))

    def error(self, msg: str, pos: int, src: str) -> SourceError:
        line = src.count("\n", 0, pos) + 1
        return SourceError(f"{self.path.name}:{line}: {msg}")

    # ---------- text ----------

    def take_tags(self, text: str, node: Node | None) -> str:
        for page in re.findall(r"\[p(\d+)\]", text):
            self.page = int(page)
        diagrams = re.findall(r"\[D(\d+)\]", text)
        if diagrams and node is not None:
            node.diagram = int(diagrams[-1])
        # Drop just the marker: "in [p8]chess" keeps its space, "per[p11]manency" joins up.
        text = re.sub(r"\[(?:p|D)\d+\]", "", text)
        paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text.strip())]
        return "\n\n".join(p for p in paragraphs if p)

    # ---------- parsing ----------

    def parse(self) -> None:
        raw = self.path.read_text(encoding="utf-8")
        head, _, body = raw.partition("\n\n")
        for line in head.splitlines():
            m = re.fullmatch(r"@(\w+):\s*(.*)", line.strip())
            if not m:
                raise SourceError(f"{self.path.name}: bad header line {line!r}")
            self.meta[m[1]] = m[2]
        offset = len(head) + 2
        src = raw

        parent = self.root            # next move is played from here
        last: Node | None = None      # last move node in the current variation
        stack: list[tuple[Node, Node | None]] = []
        pending_before = ""
        expect: tuple[int, bool] | None = None   # (move number, black?) from a number token
        want_outro = False

        for m in TOKEN.finditer(src, offset):
            kind, value, pos = m.lastgroup, m.group(), m.start()
            if kind == "comment":
                text = value[1:-1]
                if want_outro:
                    self.outro = self.take_tags(text, None)
                    want_outro = False
                elif last is None:
                    text = self.take_tags(text, None)
                    if not stack:
                        self.intro = (self.intro + "\n\n" + text).strip()
                    else:
                        pending_before = (pending_before + "\n\n" + text).strip()
                else:
                    text = self.take_tags(text, last)
                    last.text = (last.text + "\n\n" + text).strip()
            elif kind == "directive":
                want_outro = True
            elif kind == "open":
                if last is None:
                    raise self.error("variation with no move before it", pos, src)
                stack.append((parent, last))
                parent, last = last.parent, None
            elif kind == "close":
                if not stack:
                    raise self.error("unbalanced ')'", pos, src)
                parent, last = stack.pop()
                parent = last  # continue the outer line after its last move
                expect = None
            elif kind == "number":
                expect = (int(re.match(r"\d+", value)[0]), value.count(".") >= 2)
            elif kind == "dots":
                if expect:
                    expect = (expect[0], True)
            elif kind == "move":
                node = self.play(parent, value, pos, src, expect)
                if pending_before:
                    node.before, pending_before = pending_before, ""
                parent = last = node
                expect = None
        if stack:
            raise SourceError(f"{self.path.name}: unclosed '('")

    def play(self, parent: Node, token: str, pos: int, src: str,
             expect: tuple[int, bool] | None) -> Node:
        board = parent.board
        if expect is not None:
            number, black = expect
            if board.fullmove_number != number or (board.turn == chess.BLACK) != black:
                who = "Black" if board.turn == chess.BLACK else "White"
                raise self.error(f"move {token!r} numbered {number}{'...' if black else ''}"
                                 f" but it is {who}'s move {board.fullmove_number}", pos, src)
        try:
            if is_san(token):
                clean = token.lstrip("@")
                nag = "".join(re.findall(r"[!?]", clean))
                move = board.parse_san(re.sub(r"[!?]", "", clean))
            else:
                _, nag = split_annotation(token)
                move = resolve(board, parent.origins, token)
        except (NotationError, ValueError) as exc:
            raise self.error(f"{exc}  [position: {board.fen()}]", pos, src) from None

        for child in parent.children:          # the same move again: reuse the node
            if child.move == move:
                return child
        origins = parent.origins.copy()
        origins.push(board, move)
        new_board = board.copy()
        new_board.push(move)
        node = Node(board=new_board, origins=origins, parent=parent, move=move,
                    san=board.san(move), desc=token, nag=nag, page=self.page)
        parent.children.append(node)
        return node

    # ---------- move references inside text ----------

    def resolve_refs(self) -> None:
        for node in self.root.walk():
            node.text = self.refs_in(node.text, node)
            node.before = self.refs_in(node.before, node)
        self.intro = self.refs_in(self.intro, self.root)
        self.outro = self.refs_in(self.outro, self.root)

    def refs_in(self, text: str, node: Node) -> str:
        anchor = [None]   # node the previous reference in this text ended on
        seen_positions: list[tuple] = []   # positions earlier references went through

        def sub(m):
            body = m.group(1).strip()
            if body.startswith("fig "):           # <<fig FEN|caption>>: a static diagram
                fen, _, caption = body[4:].partition("|")
                return f"[[fig|{fen.strip()}|{caption.strip()}]]"
            aside = body.startswith("~")        # <<~...>> doesn't steer later references
            # An aside also leaves no positions behind for later references.
            out, end = self.ref(body.lstrip("~"), node, anchor[0],
                                list(seen_positions) if aside else seen_positions)
            if not aside:
                anchor[0] = end
            return out
        return re.sub(r"<<(.+?)>>", sub, text, flags=re.S)

    def find(self, path: list[str]) -> Node | None:
        n = self.root
        for uci in path:
            n = next((c for c in n.children if c.move.uci() == uci), None)
            if n is None:
                return None
        return n

    def ref(self, seq: str, node: Node, anchor: Node | None,
            seen_positions: list) -> tuple[str, Node | None]:
        items, expect, first = [], None, None
        for m in TOKEN.finditer(seq):
            kind, value = m.lastgroup, m.group()
            if kind == "number":
                expect = (int(re.match(r"\d+", value)[0]), value.count(".") >= 2)
            elif kind == "dots" and expect:
                expect = (expect[0], True)
            elif kind == "move":
                items.append(value)
                if len(items) == 1:
                    first = expect
        if not items or first is None:
            raise SourceError(f"{self.path.name}: reference <<{seq}>> needs a move number")
        number, black = first
        ply = 2 * (number - 1) + (1 if black else 0)

        # Where can this sequence start? Prefer the line the previous reference went
        # into, then the reader's current line, then the rest of the section.
        ancestors = []
        n = node
        while n is not None:
            ancestors.append(n)
            n = n.parent
        starts = [(n.board, n.origins, n.path()) for n in (anchor.walk() if anchor else [])]
        # Then positions earlier references in this text went through, latest first, e.g.
        # "after 1.e4 e5 2.Nf3 ... while 2.b3 ..." when that line isn't in the move tree.
        starts += list(reversed(seen_positions))
        nodes = ancestors + list(node.walk()) + list(self.root.walk())
        starts += [(n.board, n.origins, n.path()) for n in nodes]
        tried = set()
        for s_board, s_origins, s_path in starts:
            key = " ".join(s_path)
            if key in tried or len(s_board.move_stack) != ply:
                continue
            tried.add(key)
            board, origins, labels = s_board.copy(), s_origins.copy(), []
            try:
                for i, token in enumerate(items):
                    move = (board.parse_san(token.lstrip("@").rstrip("!?")) if is_san(token)
                            else resolve(board, origins, token))
                    labels.append(move_label(board, move, i == 0))
                    origins.push(board, move)
                    board.push(move)
            except (NotationError, ValueError):
                continue
            path = s_path + [m.uci() for m in board.move_stack[ply:]]
            b, o = s_board.copy(), s_origins.copy()
            seen_positions.append((b.copy(), o.copy(), list(s_path)))
            for i, mv in enumerate(board.move_stack[ply:]):
                o.push(b, mv)
                b.push(mv)
                seen_positions.append((b.copy(), o.copy(), path[: ply + i + 1]))
            return f"[[{' '.join(labels)}|{' '.join(path)}]]", self.find(path)
        raise SourceError(f"{self.path.name}: reference <<{seq}>> fits no position "
                          f"(looked from {node.san or 'start'})")

    # ---------- output ----------

    def to_json(self) -> dict:
        def dump(n: Node) -> dict:
            d = {"san": n.san, "uci": n.move.uci(), "desc": n.desc}
            for key in ("nag", "text", "before"):
                if getattr(n, key):
                    d[key] = getattr(n, key)
            if n.page is not None:
                d["page"] = n.page
            if n.diagram is not None:
                d["diagram"] = n.diagram
            if n.children:
                d["children"] = [dump(c) for c in n.children]
            return d

        pages = [int(p) for p in re.findall(r"\d+", self.meta.get("pages", ""))]
        return {
            "id": self.meta["id"],
            "title": self.meta["title"],
            "heading": self.meta.get("heading", ""),
            "side": self.meta.get("side", "white"),
            "pages": pages,
            "intro": self.intro,
            "outro": self.outro,
            "moves": [dump(c) for c in self.root.children],
        }


def compile_book(src_dir: Path, out_file: Path) -> dict:
    spec = json.loads((src_dir / "book.json").read_text(encoding="utf-8"))
    chapters, problems, stats = [], [], {"sections": 0, "positions": 0}
    for ch in spec["chapters"]:
        sections = []
        for name in ch["sections"]:
            sc = SectionCompiler(src_dir / name)
            try:
                sc.parse()
                sc.resolve_refs()
            except SourceError as exc:
                problems.append(str(exc))
                continue
            sections.append(sc.to_json())
            stats["sections"] += 1
            stats["positions"] += sum(1 for _ in sc.root.walk()) - 1
        chapters.append({k: ch[k] for k in ("id", "title", "subtitle") if k in ch}
                        | {"sections": sections})
    if problems:
        raise SourceError("\n".join(problems))
    book = {"format": "openview-book", "version": FORMAT_VERSION,
            **{k: spec[k] for k in ("id", "title", "author", "year", "page_offset") if k in spec},
            "chapters": chapters}
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats


if __name__ == "__main__":
    try:
        stats = compile_book(Path(sys.argv[1]), Path(sys.argv[2]))
    except SourceError as exc:
        print("FAILED\n" + str(exc))
        sys.exit(1)
    print(f"OK: {stats['sections']} sections, {stats['positions']} positions -> {sys.argv[2]}")
