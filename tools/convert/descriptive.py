"""Translate English descriptive notation (P-K4, Kt-KB3, BxKtch, O-O) into real moves.

Descriptive notation names squares from the mover's side and often leaves out which
of two pieces or files is meant, so a move can only be resolved on a board: we try
every legal move and keep the ones the text describes. Exactly one must match.

Pieces are told apart the way the book does it: a "KKt"/"QB"/"KR" is the piece that
*started* on that side (we track every piece's origin square), while a "KBP"/"QP" is
the pawn currently standing on that file.
"""
from __future__ import annotations

import re

import chess

PIECE = {"P": chess.PAWN, "N": chess.KNIGHT, "B": chess.BISHOP,
         "R": chess.ROOK, "Q": chess.QUEEN, "K": chess.KING}
# Files of R/N/B squares on the queen's side and the king's side.
SIDE_FILES = {"R": (0, 7), "N": (1, 6), "B": (2, 5)}


class NotationError(ValueError):
    pass


class Origins:
    """Remembers which starting square every piece came from."""

    def __init__(self, board: chess.Board):
        self.of = {sq: sq for sq in board.piece_map()}

    def copy(self) -> "Origins":
        new = Origins.__new__(Origins)
        new.of = dict(self.of)
        return new

    def push(self, board: chess.Board, move: chess.Move) -> None:
        """Update for `move`, which is about to be played on `board`."""
        if board.is_en_passant(move):
            self.of.pop(chess.square(chess.square_file(move.to_square),
                                     chess.square_rank(move.from_square)), None)
        if board.is_castling(move):
            rank = chess.square_rank(move.from_square)
            kingside = chess.square_file(move.to_square) > 4
            rook_from = chess.square(7 if kingside else 0, rank)
            rook_to = chess.square(5 if kingside else 3, rank)
            king_to = chess.square(6 if kingside else 2, rank)
            self.of[king_to] = self.of.pop(move.from_square, move.from_square)
            self.of[rook_to] = self.of.pop(rook_from, rook_from)
            return
        self.of.pop(move.to_square, None)
        origin = self.of.pop(move.from_square, move.from_square)
        self.of[move.to_square] = None if move.promotion else origin


def normalize(token: str) -> str:
    t = token.strip()
    t = re.sub(r"[—–−‒―]", "-", t)
    t = t.replace("×", "x").replace("X", "x")
    t = t.replace("Kt", "N")
    t = re.sub(r"-+", "-", t)
    return t


_ANNOT = re.compile(r"(?:\s*(?:dis\.?\s*ch|dbl\.?\s*ch|ch|mate|e\.?\s*p\.?|[+#!?]))+$")
_SQ = r"[QK]?[RNB]?[1-8]"
_PIECE = r"[QK]?[RNB]?P|[QK]?[RNB]|Q|K"
_MOVE = re.compile(
    rf"^(?P<piece>{_PIECE})(?:\((?P<frm>{_SQ})\))?"
    rf"(?:-(?P<to>{_SQ})|x(?P<cap>{_PIECE})(?:\((?P<capsq>{_SQ})\))?)"
    r"(?:=?\(?(?P<promo>[QRBN])\)?)?$")


def split_annotation(token: str) -> tuple[str, str]:
    """'BxKtch!' -> ('BxKt', '!')"""
    t = normalize(token)
    nag = "".join(re.findall(r"[!?]", t[-3:])) if re.search(r"[!?]$", t) else ""
    return _ANNOT.sub("", t), nag


def _square_files(spec: str) -> tuple[set[int], int]:
    """'KB4' -> ({5}, 4);  'B4' -> ({2, 5}, 4);  'Q4' -> ({3}, 4)"""
    m = re.fullmatch(r"([QK]?)([RNB]?)([1-8])", spec)
    side, kind, rank = m.groups()
    if kind:
        q, k = SIDE_FILES[kind]
        files = {q} if side == "Q" else {k} if side == "K" else {q, k}
    else:
        if not side:
            raise NotationError(f"bad square {spec!r}")
        files = {3} if side == "Q" else {4}
    return files, int(rank)


def _squares(spec: str, color: chess.Color) -> set[int]:
    files, rank = _square_files(spec)
    r = rank - 1 if color == chess.WHITE else 8 - rank
    return {chess.square(f, r) for f in files}


def _piece_filter(spec: str):
    """Return (piece_type, test(square, origin)) for a piece spec like 'KN' or 'QBP'."""
    if spec.endswith("P"):
        side, kind = (spec[:-1][:1] if spec[:-1][:1] in "QK" else ""), spec[:-1].lstrip("QK")
        if len(spec) == 2 and spec[0] in "QK":      # QP / KP
            files = {3} if spec[0] == "Q" else {4}
        elif kind:
            q, k = SIDE_FILES[kind]
            files = {q} if side == "Q" else {k} if side == "K" else {q, k}
        else:
            files = None
        return chess.PAWN, (lambda sq, origin: files is None or chess.square_file(sq) in files)
    if spec in ("Q", "K"):
        return PIECE[spec], (lambda sq, origin: True)
    side, kind = (spec[0], spec[1]) if len(spec) == 2 else ("", spec)

    def test(sq, origin):
        if not side:
            return True
        if origin is None:
            return False
        return (chess.square_file(origin) < 4) == (side == "Q")
    return PIECE[kind], test


def candidates(board: chess.Board, origins: Origins, token: str) -> list[chess.Move]:
    t, _ = split_annotation(token)
    if re.fullmatch(r"(?:[O0]-[O0]-[O0]|Castles\s*\(?QR?\)?|Castles\s+QR)", t, re.I):
        return [m for m in board.legal_moves
                if board.is_castling(m) and chess.square_file(m.to_square) < 4]
    if re.fullmatch(r"(?:[O0]-[O0]|Castles(?:\s*\(?KR?\)?)?)", t, re.I):
        return [m for m in board.legal_moves
                if board.is_castling(m) and chess.square_file(m.to_square) > 4]
    m = _MOVE.match(t)
    if not m:
        raise NotationError(f"can't read move {token!r}")
    ptype, ptest = _piece_filter(m["piece"])
    out = []
    for mv in board.legal_moves:
        if board.piece_type_at(mv.from_square) != ptype or board.is_castling(mv):
            continue
        if not ptest(mv.from_square, origins.of.get(mv.from_square)):
            continue
        if m["frm"] and mv.from_square not in _squares(m["frm"], board.turn):
            continue
        if m["to"]:
            if board.is_capture(mv) or mv.to_square not in _squares(m["to"], board.turn):
                continue
        else:
            if not board.is_capture(mv):
                continue
            if board.is_en_passant(mv):
                cap_sq = chess.square(chess.square_file(mv.to_square),
                                      chess.square_rank(mv.from_square))
                cap_type = chess.PAWN
            else:
                cap_sq, cap_type = mv.to_square, board.piece_type_at(mv.to_square)
            ctype, ctest = _piece_filter(m["cap"])
            if cap_type != ctype or not ctest(cap_sq, origins.of.get(cap_sq)):
                continue
            if m["capsq"] and mv.to_square not in _squares(m["capsq"], board.turn):
                continue
        if mv.promotion and mv.promotion != PIECE[m["promo"] or "Q"]:
            continue
        out.append(mv)
    return out


def resolve(board: chess.Board, origins: Origins, token: str) -> chess.Move:
    """The one legal move `token` describes, or NotationError."""
    found = candidates(board, origins, token)
    if len(found) == 1:
        return found[0]
    who = "White" if board.turn else "Black"
    if not found:
        raise NotationError(f"{token!r} matches no legal move for {who}")
    raise NotationError(f"{token!r} is ambiguous for {who}: "
                        + ", ".join(board.san(m) for m in found))


SAN_LIKE = re.compile(r"^(?:[NBRQK]?[a-h]?[1-8]?x?[a-h][1-8](?:=?[NBRQ])?|O-O(?:-O)?)[+#]?[!?]*$")


def is_san(token: str) -> bool:
    """Modern moves are allowed in sources too (e.g. to settle an ambiguous PxP)."""
    return bool(SAN_LIKE.match(token.lstrip("@"))) and (token.startswith("@") or
                                                        re.search(r"[a-h]", token) is not None)
