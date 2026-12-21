"""Litmus test for chess moves in OCR text, outside the app.

Finds every numbered move sequence in OCR'd pages ("9 R-K1, Kt-Q1; 10 P-Q4, Kt-K3"), plays it
on a board, and reports what holds up and what needs a human look at the scan:

    python tools/convert/check_moves.py work/fine/ocr_tess 71 76          # PDF pages 71-76
    python tools/convert/check_moves.py page.txt --from "1 P-K4, P-K4; 2 Kt-KB3, Kt-QB3"
    python tools/convert/check_moves.py --line "1 P-K4, P-QB4; 2 Kt-KB3, P-Q3; 3 P-Q4"
    ... --book books/fine-ideas.ovbook   use a converted book's positions as starting points
    ... --json out.json                  everything as data, for other tools
    ... --only-problems                  leave out sequences that are fine

Each move is resolved by legality (descriptive or modern notation). Statuses:
  OK          every move matched exactly one legal move, with no OCR repair
  REPAIRED    it only fits after fixing a typical OCR slip (S->5, O->Q, a lost dash, ...)
  STOPPED     a move matched no legal move, or several: the scan is needed from there
  UNSURE      it plays out from more than one known position: check which one Fine means
  UNANCHORED  no known position fits the first move (give --from or --book)
And per move, things a legality check can't settle, to compare with the scan:
  ! ? annotations (OCR invents and drops them), "1" that may be "!", a "ch" for a move that
  doesn't give check (often a wrong digit that is still legal), a check without "ch", a
  digit that had to be guessed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from descriptive import NotationError, Origins, candidates, is_san  # noqa: E402

# ---------------------------------------------------------------- reading the text

DASHES = re.compile(r"[—–−‒―]+|-{2,}")
PIECE = r"(?:[KQ]?(?:Kt|[RNB])?P|[KQ]?(?:Kt|[RNB])|Q|K)"
SQ = r"(?:(?:[KQO](?:Kt|[RNB])|Kt|[KQORNB])[1-8SIlZiO]?(?:(?<=[1-8])1(?!\d))?)"
DESC = (rf"(?:O-O(?:-O)?|0-0(?:-0)?|Castles(?:\s*\(?[KQ]R?\)?)?|"
        rf"{PIECE}(?:\({SQ}\))?\s?(?:-\s?{SQ}|[xX]\s?{PIECE}(?:\({SQ}\))?)(?:=?\(?[QRBN]\)?)?)")
SANP = r"(?:[NBRQK][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x?[a-h]?[1-8](?:=?[NBRQ])?)"
ANNOT = r"(?:\s?(?:dis\.?\s?ch|dbl\.?\s?ch|ch|mate|e\.?\s?p\.?)\b|[+#])?[!?]*"
PAGE = "{:03d}"   # page-break marker tools may put in the text, e.g. "071"
TOKEN = re.compile(
    r"(?P<pg>(?P<pgn>\d+))|"
    rf"(?P<num>\b\d{{1,2}}\b)(?!\s*[-/.]\s*\d)"
    rf"|(?P<dots>\.{{2,}}|…)"
    rf"|(?P<move>(?:{DESC}|{SANP}){ANNOT})"
    r"|(?P<open>\()|(?P<close>\))"
    r"|(?P<sep>[,;:])"
    r"|(?P<word>[A-Za-z']+|\S)")


def clean(text: str) -> str:
    t = DASHES.sub("-", text)
    # a move broken over a line end (or a page break)
    t = re.sub(r"(\w)-\s*\n\s*((?:\d+)?\s*)(\w)", r"\1-\2\3", t)
    t = t.replace("×", "x")
    t = re.sub(r"(?<=[KQ])\.(?=(?:Kt|[RBQ]))", "", t)      # K.Kt3 -> KKt3
    t = re.sub(r"\bRt(?=[-xX\d])", "Kt", t)                  # Rt -> Kt (R is never followed by t)
    t = re.sub(r"\b(\d{1,2})\s*\.\s+(?=\.)", r"\1 ", t)       # "9 . ..." -> "9 ..."
    # systematic OCR garbles in descriptive moves (counted over Fine, Chapters III-VI)
    piece = r"(?:\b(?:[KQ]?(?:Kt|[RB])|[KQRBP]))"
    t = re.sub(rf"({piece})\s?(?:-\s?[-~]+|~)\s?(?=[KQRBO0])", r"\1-", t)   # P- -Q4, B-~K2
    t = re.sub(r"(?<![A-Za-z])([KQ]?)(?:Ki|Kti|KEt|KL|Rt)(?=\s?-)", r"\1Kt", t)  # Ki-QB3
    t = re.sub(r"(?<![A-Za-z])[O0](?=Kt\s?-|R\s?-)", "Q", t)  # OKt-Q2 -> QKt-Q2
    t = re.sub(r"(?<=[-x])[O0](?=Q|[1-8])", "Q", t)          # P-O4, B-OQ3 -> P-Q4, B-QQ3
    t = re.sub(r"(?<=[-x])QQ(?=[1-8BRK])", "Q", t)            # ... -> B-Q3, P-QB4, P-QKt3
    t = re.sub(r"(?<=[-x])[O0](?=Kt|[BR][1-8])", "Q", t)     # Kt-OB3 -> Kt-QB3
    t = re.sub(r"(?<=[KQRB])S(?=[1-8])", "", t)               # P-KS5 -> P-K5
    # found by reading the scan where moves failed (work/fine/vision)
    t = re.sub(r"(?<=-[KQRB])z(?=[1-8])", "", t)               # B-Qz2 -> B-Q2
    t = re.sub(r"(?<=-[KQRB])z(?![a-z0-9])", "2", t)            # Kt-Qz -> Kt-Q2
    t = re.sub(r"(?<=Kt)s(?=[1-8])", "", t)                    # B-KKts5 -> B-KKt5
    t = re.sub(r"(-[KQ]?)K[1i](?=[1-8])", r"\1Kt", t)          # B-K15, B-Ki2 -> B-Kt5, B-Kt2
    t = re.sub(r"(-(?:[KQ]?(?:Kt|[RB])|[KQRB]))A(?=[1-8])", r"\1", t)   # P-QKtA4 -> P-QKt4
    t = re.sub(r"(-(?:[KQ]?(?:Kt|[RB])|[KQRB]))A", r"\g<1>4", t)        # P-KRA! -> P-KR4!
    t = re.sub(r"(?<=[xX]P)[Il](?=[\s,;:)])", "!", t)          # PXPI -> PXP!
    t = re.sub(r"\bP (?=[KQ](?:Kt|[RB])?[1-8])", "P-", t)      # "P K3" -> "P-K3"
    t = re.sub(r"(?<=-[KQRB])A(?=\d|[\s,;:!?)])", "4", t)    # P-KA -> P-K4
    t = re.sub(r"(?<=-[KQRB]|Kt)[^\x00-\x7f—](?=[1-8])", "", t)   # stray mark: P-K?4
    t = re.sub(r"(-(?:[KQ]Kt|[KQ][RB]|Kt|[KQRB])[1-8])[lI1](?=[\s,;:)])", r"\1!", t)  # P-K6l
    t = re.sub(r"x\s?X|X\s?x", "x", t)                         # BxXKt
    t = re.sub(r"(?<=[;,])(?=\d)", " ", t)                     # "K2;7 B-Q3"
    t = re.sub(r"(?<=[A-Za-z])(?=\d{1,2}\s*\.{2,})", " ", t)    # "After3.... PXP"
    t = re.sub(r"\b(\d{1,2})(?=(?:Kt|[KQRBP])\s?[-xX]|O-O)", r"\1 ", t)   # "4KtXP"
    t = re.sub(r"(?<=[1-8])(?=(?:and|or)\b)", " ", t)          # "P-K3and"
    return t


@dataclass
class Segment:
    """Moves written together, from a move number until the text moves on."""
    page: str
    line: int
    number: int
    black: bool                 # starts with Black's move ("9 .... Kt-Q1")
    tokens: list[str] = field(default_factory=list)
    depth: int = 0              # inside how many parentheses
    text: str = ""
    cont: bool = False          # continues the sequence before a parenthesis, exactly
    start: int = -1             # where it is in the cleaned text (see clean())
    end: int = -1
    spans: list = field(default_factory=list)    # (start, end) of each move

    @property
    def ply(self) -> int:
        return 2 * (self.number - 1) + (1 if self.black else 0)


def segments(text: str, page: str, cleaned: bool = False) -> list[Segment]:
    """Move sequences in `text`. Their positions (start, end, spans) refer to clean(text),
    or to `text` itself when it is already cleaned."""
    out: list[Segment] = []
    cur: Segment | None = None
    depth = 0
    t = text if cleaned else clean(text)
    line_starts = [m.start() for m in re.finditer(r"^", t, re.M)]

    def line_of(pos: int) -> int:
        lo = 0
        for i, s in enumerate(line_starts):
            if s <= pos:
                lo = i
        return lo + 1

    def close():
        nonlocal cur
        if cur and cur.tokens:
            out.append(cur)
        cur = None

    expect_num = None
    start_pos = 0
    outer: list[int | None] = []     # per open parenthesis: the ply the outer sequence is at
    for m in TOKEN.finditer(t):
        kind = m.lastgroup
        if kind in ("pg", "pgn"):
            page = f"p{int(m['pgn']):03d}"        # a page break doesn't end a sequence
            continue
        if kind == "num":
            n = int(m["num"])
            if cur and cur.tokens and n == expect_num and not cur_black_pending():
                expect_num = n + 1
                continue
            close()
            cur = Segment(page, line_of(m.start()), n, False, depth=depth, start=m.start())
            start_pos = m.start()
            expect_num = n + 1
        elif kind == "dots":
            if cur and not cur.tokens:
                cur.black = True
                expect_num = cur.number + 1
        elif kind == "move":
            if cur is not None:
                cur.tokens.append(re.sub(r"\s+", "", m["move"]).replace("X", "x"))
                cur.text = re.sub(r"\d+", "", t[start_pos:m.end()]).replace("\n", " ")
                cur.spans.append((m.start(), m.end()))
                if cur.start < 0:
                    cur.start = m.start()
                cur.end = m.end()
        elif kind == "open":
            outer.append(cur.ply + len(cur.tokens) if cur and cur.tokens else None)
            close()
            depth += 1
        elif kind == "close":
            close()
            depth = max(0, depth - 1)
            ply = outer.pop() if outer else None
            if ply is not None:      # moves after ")" carry on the outer sequence
                cur = Segment(page, line_of(m.start()), ply // 2 + 1, ply % 2 == 1,
                              depth=depth, cont=True)
                start_pos = m.end()
                expect_num = ply // 2 + 2 if ply % 2 else ply // 2 + 1
        elif kind == "word":
            # prose ends a sequence, except words that sit inside one ("ch", "e.p.")
            if cur and cur.tokens and m["word"] not in (".",):
                close()
    close()
    return out


def cur_black_pending() -> bool:      # kept simple: numbering decides continuation
    return False


# ---------------------------------------------------------------- resolving moves

DIGIT_FIX = {"S": "5", "s": "5", "I": "1", "l": "1", "i": "1", "Z": "2", "O": "0", "!": "1",
             "t": "1", "B": "8"}


@dataclass
class Variant:
    text: str
    note: str = ""      # what OCR repair it took
    cost: int = 0


def split_flags(token: str) -> tuple[str, dict]:
    """'Kt-KB3ch!' -> ('Kt-KB3', {'check': True, 'nag': '!'})"""
    t = token
    flags = {"check": False, "mate": False, "nag": ""}
    m = re.search(r"[!?]+$", t)
    if m:
        flags["nag"], t = m.group(), t[:m.start()]
    if re.search(r"(?:mate|#)$", t):
        flags["mate"], flags["check"] = True, True
        t = re.sub(r"(?:mate|#)$", "", t)
    if re.search(r"(?:dis\.?ch|dbl\.?ch|ch|\+)$", t):
        flags["check"] = True
        t = re.sub(r"(?:dis\.?ch|dbl\.?ch|ch|\+)$", "", t)
    t = re.sub(r"e\.?p\.?$", "", t)
    return t, flags


def variants(core: str) -> list[Variant]:
    out = [Variant(core)]
    t = core
    if re.fullmatch(r"0-0(?:-0)?", t):
        out.append(Variant(t.replace("0", "O"), "0 read as O", 1))
    # last character of a square that isn't a digit: S->5, I->1, ...
    m = re.match(r"^(.*?(?:Kt|[KQRNB]))([SIlZiO!tsB])$", t)
    if m and m[2] in DIGIT_FIX:
        out.append(Variant(m[1] + DIGIT_FIX[m[2]], f"'{m[2]}' read as {DIGIT_FIX[m[2]]}", 1))
    # "!" printed after the move and read as a final 1: Kt-R41 -> Kt-R4 (!)
    m = re.match(r"^(.*[1-8])1$", t)
    if m:
        out.append(Variant(m[1], "final '1' may be '!'", 1))
    # O for Q: P-OQ4, P-O4
    if "O" in t and not t.startswith("O-O"):
        out.append(Variant(t.replace("OQ", "Q").replace("O", "Q"), "'O' read as Q", 1))
    # a lost dash: KtKB3 -> Kt-KB3
    m = re.fullmatch(r"((?:[KQ]?(?:Kt|[RNB])?P?|Q|K))((?:[KQ](?:Kt|[RNB])?|Kt|[RNB])[1-8])", t)
    if m and "-" not in t and "x" not in t:
        out.append(Variant(f"{m[1]}-{m[2]}", "lost dash", 1))
    # a lost square digit: B-Kt -> B-Kt1..8 (guessed, so it always needs a look)
    if re.search(r"-(?:[KQ]?(?:Kt|[RNB])|[KQ])$", t):
        out += [Variant(t + str(d), "square digit missing, guessed", 2) for d in range(1, 9)]
    return out


def legal_for(board: chess.Board, org: Origins, text: str) -> list[chess.Move]:
    if is_san(text):
        try:
            return [board.parse_san(text.lstrip("@"))]
        except ValueError:
            return []
    try:
        return candidates(board, org, text)
    except NotationError:
        return []


@dataclass
class MoveResult:
    token: str
    san: str = ""
    uci: str = ""
    status: str = "ok"            # ok | repaired | none | ambiguous
    notes: list[str] = field(default_factory=list)


def resolve(board: chess.Board, org: Origins, token: str) -> MoveResult:
    core, flags = split_flags(token)
    res = MoveResult(token)
    by_cost: dict[int, dict[str, tuple[chess.Move, str]]] = {}
    for v in variants(core):
        for mv in legal_for(board, org, v.text):
            by_cost.setdefault(v.cost, {}).setdefault(mv.uci(), (mv, v.note))
    for cost in sorted(by_cost):
        found = by_cost[cost]
        if len(found) == 1:
            mv, note = next(iter(found.values()))
            res.san, res.uci = board.san(mv), mv.uci()
            if cost:
                res.status = "repaired"
                res.notes.append(f"OCR repair: {note}")
            if note == "final '1' may be '!'":
                flags["nag"] = flags["nag"] or "!"
            gives = board.gives_check(mv)
            if flags["check"] and not gives:
                res.notes.append("text says check but the move doesn't give check")
            elif gives and not flags["check"] and not res.san.endswith("#"):
                res.notes.append("move gives check but the text has no 'ch'")
            if flags["mate"]:
                b = board.copy(); b.push(mv)
                if not b.is_checkmate():
                    res.notes.append("text says mate but it isn't")
            if flags["nag"]:
                res.san += flags["nag"]
                res.notes.append(f"annotation '{flags['nag']}': confirm on the scan")
            return res
        res.status = "ambiguous"
        res.notes.append("could be " + ", ".join(board.san(m) for m, _ in found.values()))
        return res
    res.status = "none"
    res.notes.append("no legal move fits")
    return res


# ---------------------------------------------------------------- anchoring and reporting

@dataclass
class Pos:
    board: chess.Board
    org: Origins
    path: list[str]
    pages: tuple[int, ...] = ()     # for --book positions: the pages their section covers

    @property
    def ply(self) -> int:
        return len(self.path)


def play_line(moves: str) -> list[Pos]:
    """Every position along a line given as text ('1 P-K4, P-K4; 2 Kt-KB3' or '1.e4 e5')."""
    b = chess.Board()
    out = [Pos(b.copy(), Origins(b), [])]
    for seg in segments(moves, "--from"):
        for tok in seg.tokens:
            r = resolve(out[-1].board, out[-1].org, tok)
            if not r.uci:
                raise SystemExit(f"--from: can't play {tok!r}: {'; '.join(r.notes)}")
            prev = out[-1]
            b, o = prev.board.copy(), prev.org.copy()
            mv = chess.Move.from_uci(r.uci)
            o.push(b, mv)
            b.push(mv)
            out.append(Pos(b, o, prev.path + [r.uci]))
    return out


def book_positions(file: Path) -> list[Pos]:
    data = json.loads(file.read_text(encoding="utf-8"))
    out: list[Pos] = []

    def walk(nodes, b, o, path):
        for n in nodes:
            mv = chess.Move.from_uci(n["uci"])
            b2, o2 = b.copy(), o.copy()
            o2.push(b2, mv)
            b2.push(mv)
            out.append(Pos(b2, o2, path + [n["uci"]], pages))
            walk(n.get("children", []), b2, o2, path + [n["uci"]])
    for ch in data["chapters"]:
        for s in ch["sections"]:
            b = chess.Board()
            p = s.get("pages") or []
            pages = tuple(range(p[0], p[-1] + 1)) if p else ()
            walk(s["moves"], b, Origins(b), [])
    return out


def run_segment(seg: Segment, start: Pos) -> tuple[list[MoveResult], list[Pos]]:
    results, line = [], [start]
    for tok in seg.tokens:
        r = resolve(line[-1].board, line[-1].org, tok)
        results.append(r)
        if not r.uci:
            break
        b, o = line[-1].board.copy(), line[-1].org.copy()
        mv = chess.Move.from_uci(r.uci)
        o.push(b, mv)
        b.push(mv)
        line.append(Pos(b, o, line[-1].path + [r.uci]))
    return results, line


def check(pages: list[tuple[str, str]], anchors: list[Pos], cleaned: bool = False) -> list[dict]:
    report = []
    start = Pos(chess.Board(), Origins(chess.Board()), [])
    recent: list[Pos] = []          # positions of earlier sequences, newest last
    stack: list[list[Pos]] = []     # the line each parenthesis level continues from
    last_line: list[Pos] = [start]
    last_depth = 0
    for name, text in pages:
        for seg in segments(text, name, cleaned):
            ply = seg.ply
            while len(stack) > seg.depth:
                last_line = stack.pop()
            if seg.depth > last_depth:
                stack.append(last_line)
            last_depth = seg.depth
            if seg.cont:
                # right after ")": exactly where the outer sequence stopped, nowhere else
                pool_exact = [p for p in last_line if p.ply == ply][-1:]
            # where it could start: the line being discussed, then the lines around it,
            # then earlier sequences (newest first), then --from / --book positions
            # (tier, position): 0 = the line under discussion, the lines around it and, with
            # --book, the section printed on this page;
            # 1 = earlier sequences, newest first, 2 = --from / --book, 3 = the initial position
            here = int(re.sub(r"\D", "", seg.page) or -1)
            pool = [(0, p) for p in pool_exact] if seg.cont else (
                [(0, p) for p in last_line if p.ply == ply]
                + [(0, p) for p in anchors if p.ply == ply and here in p.pages]
                + [(0, p) for line in reversed(stack) for p in line if p.ply == ply]
                + [(1, p) for p in reversed(recent) if p.ply == ply]
                + [(2, p) for p in anchors if p.ply == ply]
                + ([(3, start)] if ply == 0 else []))
            best = None
            seen = set()
            fits = []          # other positions where the whole sequence also plays out
            best_tier = None
            for tier, cand in pool:
                key = tuple(cand.path)
                if key in seen:
                    continue
                if best is not None and best[0] == len(seg.tokens) and tier > best_tier:
                    break        # a closer context already fits it all; further ones don't count
                seen.add(key)
                results, line = run_segment(seg, cand)
                done = sum(1 for r in results if r.uci)
                if done == len(seg.tokens):
                    if best is not None and best[0] == done:
                        fits.append(cand)
                        if len(fits) >= 5:
                            break
                        continue
                if best is None or done > best[0]:
                    best, best_tier = (done, results, line, cand), tier
            bridged = None
            if (best is None or best[0] < len(seg.tokens)) and not seg.cont and len(seg.tokens) >= 2:
                bridged = bridge(seg, [last_line] + stack[::-1])
                if not bridged and (best is None or best[0] < len(seg.tokens) - 1)                         and len(seg.tokens) >= 4:
                    # a long sequence whose start the book never spelled out (a diagram, a
                    # move order told in words): from anywhere already known in this opening
                    bridged = bridge(seg, [recent[::-1] + [a for a in anchors if a.pages]],
                                     min_tokens=4)
                if not bridged and (best is None or best[0] < len(seg.tokens)) and not seg.cont:
                    m = master_search(seg)
                    if m and (best is None or m[0] > best[0]):
                        bridged = m[:4] + ([f"from master games: {m[4]} games reach it"
                                            + (f" (next best {m[5]})" if m[5] else "")],)
                if bridged and (best is None or bridged[0] > best[0]):
                    best = bridged[:4]
                    fits = []
                else:
                    bridged = None
            entry = {"page": seg.page, "line": seg.line, "text": seg.text.strip(),
                     "number": seg.number, "black": seg.black, "moves": [], "status": "",
                     "start": seg.start, "end": seg.end, "spans": seg.spans}
            if best is None or best[0] == 0:
                entry["status"] = "UNANCHORED" if best is None or best[1][0].status == "none" \
                    else "STOPPED"
                if best is not None and best[1][0].status == "ambiguous":
                    entry["moves"] = [vars(best[1][0])]
                report.append(entry)
                continue
            done, results, line, cand = best
            entry["from"] = cand.board.fen()
            entry["path"] = line[-1].path          # UCI moves from the initial position
            entry["moves"] = [vars(r) for r in results]
            if bridged:
                gap = bridged[4]
                from_games = gap and gap[0].startswith("from master games")
                entry["moves"][0]["notes"].append(
                    gap[0] + ": check it is the position Fine means" if from_games else
                    f"the move{'s' if len(gap) > 1 else ''} before could not be read: "
                    f"took {' '.join(gap)}, the only way this sequence plays out")
            entry["status"] = ("GAMES" if bridged and from_games and done == len(seg.tokens) else
                               "BRIDGED" if bridged and done == len(seg.tokens) else
                               "STOPPED" if done < len(seg.tokens) else
                               "UNSURE" if fits else
                               "REPAIRED" if any(r.status == "repaired" for r in results) else "OK")
            if fits:
                # the same moves fit elsewhere too: which position Fine means needs a look
                entry["also_fits"] = [chess.Board(p.board.fen()).fen() for p in fits]
                first = best[3]
                entry["moves"][0]["notes"].append(
                    f"also fits {len(fits)}{'+' if len(fits) >= 5 else ''} other position(s): "
                    f"check which line Fine means (chosen: after {san_path(first.path)})")
            report.append(entry)
            last_line = line
            recent.extend(line[1:])
    return report


def bridge(seg: Segment, lines: list[list[Pos]], min_tokens: int = 0):
    """When a sequence starts one or two moves after the line it continues stopped (an
    unreadable move in between), the moves that would connect them, if only one way works.
    Returns (done, results, line, start, gap_san) or None."""
    ply = seg.ply
    for gap in (1, 2):
        if len(seg.tokens) < max(1 + gap, min_tokens):
            continue
        fits = {}
        for line in lines:
            done_bases = set()
            for base in line:
                if base.ply != ply - gap or tuple(base.path) in done_bases:
                    continue
                done_bases.add(tuple(base.path))
                frontier = [(base, [])]
                for _ in range(gap):
                    nxt = []
                    for pos, sans in frontier:
                        for mv in pos.board.legal_moves:
                            b, o = pos.board.copy(), pos.org.copy()
                            san = b.san(mv)
                            o.push(b, mv)
                            b.push(mv)
                            nxt.append((Pos(b, o, pos.path + [mv.uci()]), sans + [san]))
                    frontier = nxt
                for cand, sans in frontier:
                    results, line2 = run_segment(seg, cand)
                    if all(r.uci for r in results):
                        fits[tuple(cand.path)] = (len(results), results, line2, cand, sans)
            if fits:
                break               # the closest line that works decides
        if len(fits) == 1:
            return next(iter(fits.values()))
        if fits:
            return None             # several ways: leave it to the reader
    return None


# ---------------------------------------------------------------- master games

GAMES = None            # a game_index.GameIndex, when the caller has one
MASTER_ROOTS: list = []  # positions the master-games search starts from (a section's own)
_frontier_cache: dict = {}
FRONTIER = 3000         # most-played positions kept at each depth


def master_positions(ply: int) -> list[tuple[int, list[str], chess.Board]]:
    """(games, path, board) for positions masters reach at `ply` from MASTER_ROOTS."""
    roots = tuple(tuple(r.path) for r in MASTER_ROOTS)
    ck = (roots, ply)
    if ck in _frontier_cache:
        return _frontier_cache[ck]
    import game_index
    level: dict[int, tuple[int, list[str], chess.Board]] = {}
    for r in MASTER_ROOTS:
        if r.ply <= ply:
            k = game_index.key(r.board)
            level.setdefault(r.ply, {})
    by_ply: dict[int, dict] = {}
    for r in MASTER_ROOTS:
        by_ply.setdefault(r.ply, {})[game_index.key(r.board)] = (GAMES.games(r.board) or 1, list(r.path), r.board)
    start = min(by_ply) if by_ply else ply + 1
    cur: dict = {}
    for p in range(start, ply + 1):
        cur.update(by_ply.get(p, {}))
        if p == ply:
            break
        nxt: dict = {}
        for g, path, b in cur.values():
            for mv in b.legal_moves:
                b2 = b.copy(stack=False)
                b2.push(mv)
                n = GAMES.games(b2)
                if n:
                    k = game_index.key(b2)
                    if k not in nxt or nxt[k][0] < n:
                        nxt[k] = (n, path + [mv.uci()], b2)
        cur = dict(sorted(nxt.items(), key=lambda kv: -kv[1][0])[:FRONTIER])
    out = sorted(cur.values(), key=lambda t: -t[0])
    _frontier_cache[ck] = out
    return out


def master_search(seg: Segment):
    """The position master games reach where the whole sequence plays out: the most
    played one, when it clearly beats the others. (done, results, line, start, games, rival)"""
    if GAMES is None or not MASTER_ROOTS or len(seg.tokens) < 2:
        return None
    fits = []
    for games, path, board in master_positions(seg.ply):
        if not resolve(board, Origins(board), seg.tokens[0]).uci:
            continue                # quick test with the first move
        b = chess.Board()
        o = Origins(b)
        for u in path:
            mv = chess.Move.from_uci(u)
            o.push(b, mv)
            b.push(mv)
        cand = Pos(b, o, list(path))
        results, line = run_segment(seg, cand)
        if all(r.uci for r in results):
            fits.append((games, results, line, cand))
            if len(fits) >= 2 and fits[0][0] >= 3 * games:
                break
    if not fits:
        return None
    rival = fits[1][0] if len(fits) > 1 else 0
    if rival and fits[0][0] < 3 * rival:
        return None                 # no clear favourite: leave it to the reader
    g, results, line, cand = fits[0]
    return len(results), results, line, cand, g, rival


def san_path(path: list[str]) -> str:
    b, out = chess.Board(), []
    for i, u in enumerate(path):
        mv = chess.Move.from_uci(u)
        out.append((f"{i // 2 + 1}." if i % 2 == 0 else "") + b.san(mv))
        b.push(mv)
    return " ".join(out[-6:]) if out else "the initial position"


def numbered(entry: dict) -> str:
    out, n, white = [], entry["number"], not entry["black"]
    for i, m in enumerate(entry["moves"]):
        if not m["uci"]:
            out.append(f"[{m['token']}?]")
            break
        if white:
            out.append(f"{n}.{m['san']}")
        else:
            out.append(f"{n}...{m['san']}" if i == 0 else m["san"])
            n += 1
        white = not white
    return " ".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", nargs="?", help="a text file, or a folder of pNNN.txt pages")
    ap.add_argument("first", nargs="?", type=int, help="first page (folder only)")
    ap.add_argument("last", nargs="?", type=int, help="last page (folder only)")
    ap.add_argument("--line", help="check one line of moves given here instead of a file")
    ap.add_argument("--from", dest="frm", action="append", default=[],
                    help="a line whose positions moves may continue from (repeatable)")
    ap.add_argument("--book", type=Path, help="an .ovbook whose positions may be starting points")
    ap.add_argument("--json", type=Path, help="also write the full report as JSON")
    ap.add_argument("--only-problems", action="store_true")
    a = ap.parse_args()

    if a.line:
        pages = [("--line", a.line)]
    elif a.source and Path(a.source).is_dir():
        files = sorted(Path(a.source).glob("p*.txt"))
        keep = [f for f in files if (a.first is None or int(f.stem[1:]) >= a.first)
                and (a.last is None or int(f.stem[1:]) <= (a.last or a.first))]
        pages = [(f.stem, f.read_text(encoding="utf-8")) for f in keep]
    elif a.source:
        pages = [(Path(a.source).stem, Path(a.source).read_text(encoding="utf-8"))]
    else:
        ap.error("give a file, a folder of pages, or --line")
    anchors = [p for line in a.frm for p in play_line(line)]
    if a.book:
        anchors += book_positions(a.book)

    report = check(pages, anchors)
    counts: dict[str, int] = {}
    for e in report:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
        flagged = [(m["token"], n) for m in e["moves"] for n in m["notes"]]
        if a.only_problems and e["status"] == "OK" and not flagged:
            continue
        print(f"{e['page']} line {e['line']:<3} {e['status']:<10} {e['text'][:70]}")
        if e["moves"]:
            print(f"    {numbered(e)}")
        for tok, note in flagged:
            print(f"    ! {tok}: {note}")
    moves = sum(len(e["moves"]) for e in report)
    ok = sum(1 for e in report for m in e["moves"] if m["uci"])
    print(f"\n{len(report)} sequences: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
          + f". {ok} moves resolved.")
    if a.json:
        a.json.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
