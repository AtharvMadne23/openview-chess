"""Turn a Lichess study export (PGN, one game per chapter) into an OpenView book.

    python tools/convert/pgn_to_book.py books_src/<book>/book.json books/<book>.ovbook

book.json:  {"id", "title", "author", "year", "pgn": "study.pgn",
             "groups": [{"title": ..., "match": "substring of the chapter name"}, ...]}

Each study chapter becomes one section. Chapters are grouped into book chapters by the
first "groups" entry whose `match` occurs in the chapter name (in order); names like
"Topic #2" become "Topic, part 2".

Comments: Chessable-style markers are cleaned up (@@StartBracket@@ → "(",
@@StartFEN@@<fen>@@EndFEN@@ fixes where the next move reference starts), runs of 3+
spaces become paragraph breaks, and move references such as "3...Nf6  4.d3" become
[[label|uci path]] links. A reference is played from the first of these where all its
moves are legal: the position its FEN marker names, positions passed by earlier
references in the same comment (latest first), the commented line itself, the rest of
the chapter, then the whole book. References that fit nowhere stay as plain text.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import chess
import chess.pgn

NAGS = {1: "!", 2: "?", 3: "!!", 4: "??", 5: "!?", 6: "?!"}
SAN = r"(?:O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h](?:x[a-h])?[1-8](?:=?[QRBN])?)[+#]?"
NUMBERED = re.compile(r"(\d+)\s?(\.\.\.|…|\.)\s?(" + SAN + r")([!?]*)")
BARE = re.compile(r"(" + SAN + r")([!?]*)")
FEN_MARK = re.compile(r"@@StartFEN@@(.*?)@@EndFEN@@")


def key(board: chess.Board) -> str:
    return " ".join(board.fen().split()[:4])


class Pos:
    """A position in some chapter's tree: its path from the start and its board."""
    def __init__(self, path: list[str], board: chess.Board, chapter: int):
        self.path, self.board, self.chapter = path, board, chapter


def topic_of(short: str) -> str:
    """Chapter name without its part number ("Topic #2", "Topic 1#")."""
    return re.sub(r"\s*(#\s*\d+|\d+\s*#)\s*$", "", short.strip()).replace("−", "–").strip()


def comment_of(node) -> str:
    c = getattr(node, "comments", None)
    return " ".join(c) if c is not None else (node.comment or "")


def starting_comment_of(node) -> str:
    c = getattr(node, "starting_comments", None)
    return " ".join(c) if c is not None else (node.starting_comment or "")


class Converter:
    def __init__(self, spec: dict, src: Path):
        self.spec = spec
        games = []
        with open(src / spec["pgn"], encoding="utf-8") as f:
            while (g := chess.pgn.read_game(f)) is not None:
                if g.errors:
                    raise ValueError(f"{g.headers.get('ChapterName')}: {g.errors[0]}")
                games.append(g)
        self.games = games
        # Every position in the book, for resolving references.
        self.positions: list[Pos] = []
        self.by_fen: dict[str, list[Pos]] = {}
        for ci, g in enumerate(games):
            self._index(g, [], ci)
        self.links = self.unresolved = 0

    def _index(self, node, path: list[str], ci: int) -> None:
        board = node.board()
        pos = Pos(path, board, ci)
        self.positions.append(pos)
        self.by_fen.setdefault(key(board), []).append(pos)
        for child in node.variations:
            self._index(child, path + [child.move.uci()], ci)

    # ---------- comments ----------

    def text(self, raw: str, path: list[str], ci: int) -> str:
        raw = re.sub(r"\[%[^\]]*\]", "", raw)
        raw = raw.replace("@@StartBracket@@", "(").replace("@@EndBracket@@", ")")
        paras = [p.strip() for p in re.split(r" {3,}|\n\s*\n", raw)]
        seen: list[tuple[list[str], chess.Board]] = []
        out = [self._links(re.sub(r"\s+", " ", p), path, ci, seen) for p in paras if p.strip()]
        out = [p.replace(" ,", ",").replace(" .", ".").replace("( ", "(").replace(" )", ")")
               for p in out if p and not FEN_MARK.fullmatch(p)]
        return "\n\n".join(p for p in out if p)

    def _links(self, para: str, path: list[str], ci: int, seen: list) -> str:
        out, i, fen = [], 0, None
        while i < len(para):
            fm = FEN_MARK.match(para, i)
            if fm:
                fen = fm.group(1).strip()
                i = fm.end()
                continue
            m = NUMBERED.match(para, i)
            if m and (i == 0 or not para[i - 1].isalnum()):
                moves, end = self._sequence(para, m)
                resolved = self._resolve(moves, path, ci, seen, fen)
                fen = None
                label = para[i:end].strip()
                label = re.sub(r"\s+", " ", label)
                if resolved:
                    out.append(f"[[{label}|{' '.join(resolved)}]]")
                    self.links += 1
                else:
                    out.append(label)
                    self.unresolved += 1
                i = end
                continue
            out.append(para[i])
            i += 1
        return "".join(out)

    @staticmethod
    def _sequence(para: str, m) -> tuple[list[tuple[int, str]], int]:
        """A numbered move plus any moves that follow it directly. Returns
        [(ply, san)...] and the end index."""
        n, dots = int(m.group(1)), m.group(2)
        ply = 2 * (n - 1) + (0 if dots == "." else 1)
        moves, end = [(ply, m.group(3))], m.end()
        while True:
            ws = re.match(r"\s+", para[end:])
            if not ws:
                break
            j = end + ws.end()
            nm = NUMBERED.match(para, j)
            if nm:
                n2, d2 = int(nm.group(1)), nm.group(2)
                p2 = 2 * (n2 - 1) + (0 if d2 == "." else 1)
                if p2 != moves[-1][0] + 1:
                    break
                moves.append((p2, nm.group(3))); end = nm.end(); continue
            bm = BARE.match(para, j)
            if bm and (bm.end() == len(para) or not para[bm.end()].isalnum()) \
                    and (moves[-1][0] + 1) % 2 == 1:
                moves.append((moves[-1][0] + 1, bm.group(1))); end = bm.end(); continue
            break
        return moves, end

    def _resolve(self, moves, path, ci, seen, fen) -> list[str] | None:
        ply = moves[0][0]
        cands: list[tuple[list[str], chess.Board]] = []
        if fen:
            try:
                k = key(chess.Board(fen))
            except ValueError:
                k = None
            hits = self.by_fen.get(k, [])
            hits = sorted(hits, key=lambda p: (p.chapter != ci, len(p.path)))
            cands += [(p.path, p.board) for p in hits]
        cands += [s for s in reversed(seen) if s[1].ply() == ply]
        if ply <= len(path):
            b = chess.Board()
            for u in path[:ply]:
                b.push_uci(u)
            cands.append((path[:ply], b))
        for p in self.positions:
            if p.chapter == ci and len(p.path) == ply and p.path[:len(path)] == path:
                cands.append((p.path, p.board))
        for p in self.positions:
            if p.chapter == ci and len(p.path) == ply:
                cands.append((p.path, p.board))
        for p in self.positions:
            if len(p.path) == ply:
                cands.append((p.path, p.board))
        for base, board in cands:
            if board.ply() != ply:
                continue
            b, line, passed = board.copy(), list(base), [(list(base), board.copy())]
            try:
                for _, san in moves:
                    mv = b.parse_san(san)
                    b.push(mv)
                    line.append(mv.uci())
                    passed.append((list(line), b.copy()))
            except ValueError:
                continue
            seen.extend(passed)
            return line
        return None

    # ---------- tree ----------

    def node(self, n, path: list[str], ci: int) -> dict:
        board = n.parent.board()
        d = {"san": board.san(n.move), "uci": n.move.uci()}
        path = path + [d["uci"]]
        nag = "".join(NAGS[x] for x in sorted(n.nags) if x in NAGS)
        if nag:
            d["nag"] = nag
        before = starting_comment_of(n).strip()
        if before:
            d["before"] = self.text(before, path[:-1], ci)
        text = comment_of(n).strip()
        if text:
            d["text"] = self.text(text, path, ci)
        if n.variations:
            d["children"] = [self.node(c, path, ci) for c in n.variations]
        return d

    def build(self) -> dict:
        groups = [dict(g, sections=[]) for g in self.spec["groups"]]
        counts: dict[str, int] = {}
        for ci, g in enumerate(self.games):
            name = g.headers.get("ChapterName", f"Chapter {ci + 1}")
            short = name.split(" - ", 1)[-1].strip()
            group = next((x for x in groups if x["match"] in name), None)
            if group is None:
                raise ValueError(f"no group matches chapter {name!r}")
            topic = topic_of(short)
            part = re.search(r"#\s*(\d+)|(\d+)\s*#\s*$", short)
            counts[topic] = counts.get(topic, 0) + 1
            n = int(part.group(1) or part.group(2)) if part else counts[topic]
            same = sum(1 for x in self.games
                       if topic_of(x.headers.get("ChapterName", "").split(" - ", 1)[-1]) == topic)
            prefix = topic_of(group["match"].split(" - ", 1)[-1])
            rest = topic[len(prefix):].strip(" –-") if topic.startswith(prefix) else topic
            if same == 1:
                title = rest or topic
            else:
                title = f"{rest}, part {n}" if rest else f"Part {n}"
            heading = topic if same == 1 else f"{topic} (part {n})"
            sid = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
            group["sections"].append({
                "id": sid, "title": title, "heading": heading,
                "side": g.headers.get("Orientation", "white"), "pages": [],
                "intro": self.text(" ".join(getattr(g, "comments", []) or [g.comment]), [], ci)
                if (getattr(g, "comments", None) or getattr(g, "comment", "")) else "",
                "outro": "",
                "moves": [self.node(c, [], ci) for c in g.variations],
            })
        ids = [s["id"] for gr in groups for s in gr["sections"]]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            raise ValueError(f"duplicate section ids: {dup}")
        chapters = [{"id": f"ch{i + 1}", "title": g["title"], "subtitle": g.get("subtitle", ""),
                     "sections": g["sections"]} for i, g in enumerate(groups) if g["sections"]]
        return {"format": "openview-book", "version": 1, "id": self.spec["id"],
                "title": self.spec["title"], "author": self.spec.get("author", ""),
                "year": self.spec.get("year"), "page_offset": 0,
                "variation_sections": self.spec.get("variation_sections", True),
                "chapters": chapters}


def main() -> None:
    spec_file, out = Path(sys.argv[1]), Path(sys.argv[2])
    conv = Converter(json.loads(spec_file.read_text(encoding="utf-8")), spec_file.parent)
    book = conv.build()
    out.write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
    secs = sum(len(c["sections"]) for c in book["chapters"])
    print(f"OK: {len(book['chapters'])} chapters, {secs} sections, "
          f"{len(conv.positions)} positions, {conv.links} links, "
          f"{conv.unresolved} unresolved references -> {out}")


if __name__ == "__main__":
    main()
