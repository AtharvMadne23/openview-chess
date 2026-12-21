"""An index of the positions master games reach in the opening, to place a book's lines.

    python tools/convert/game_index.py build <games.pgn | games.7z> <index.npz> [--plies 24]

Reads a PGN (or a .7z holding one, through 7-Zip, without unpacking it to disk), keeps
master games (both players 2200+, or played before 1975, before ratings), and stores every
position they reach in their first --plies half-moves as a 64-bit fingerprint with how many
games reached it. Positions reached in fewer than 3 games are dropped.

The checker (check_moves.py --games) uses it to find the position a sequence starts from
when the book never gives the moves to it (a diagram, a move order told in words): it walks
from a known position through moves masters play, and tries the sequence on each.
"""
from __future__ import annotations

import re
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path

import chess
import numpy as np

SEVEN_ZIP = r"C:\Program Files\7-Zip\7z.exe"
MIN_GAMES = 3


def key(board: chess.Board) -> int:
    """The position's fingerprint: pieces, side to move, castling and en passant."""
    return hash(board._transposition_key())


# ------------------------------------------------------------------ build

MOVE = re.compile(r"(?:O-O-O|O-O|[NBRQK][a-h]?[1-8]?x?[a-h][1-8]|[a-h](?:x[a-h])?[1-8](?:=[NBRQ])?)")


def keys_of(args) -> np.ndarray:
    movetext, plies = args
    text = re.sub(r"\{[^}]*\}", " ", movetext)
    while "(" in text:                       # variations, innermost first
        new = re.sub(r"\([^()]*\)", " ", text)
        if new == text:
            break
        text = new
    board, out = chess.Board(), []
    for san in MOVE.findall(text)[:plies]:
        try:
            board.push_san(san)
        except ValueError:
            break
        out.append(key(board))
    return np.array(out, dtype=np.int64)


def games(stream, plies: int):
    """(movetext, plies) for every master game in a PGN byte stream."""
    elo_w = elo_b = 0
    year = 9999
    moves: list[str] = []
    in_moves = False
    for raw in stream:
        line = raw.decode("utf-8", "replace")
        if line.startswith("["):
            if in_moves:
                if (elo_w >= 2200 and elo_b >= 2200) or year < 1975:
                    yield " ".join(moves), plies
                elo_w = elo_b = 0
                year = 9999
                moves, in_moves = [], False
            if line.startswith("[WhiteElo "):
                elo_w = int(re.sub(r"\D", "", line) or 0)
            elif line.startswith("[BlackElo "):
                elo_b = int(re.sub(r"\D", "", line) or 0)
            elif line.startswith("[Date "):
                m = re.search(r'"(\d{4})', line)
                year = int(m[1]) if m else 9999
        elif line.strip():
            in_moves = True
            if len(moves) < 6:                # the opening is in the first lines
                moves.append(line.strip())
    if in_moves and ((elo_w >= 2200 and elo_b >= 2200) or year < 1975):
        yield " ".join(moves), plies


def build(source: Path, out: Path, plies: int) -> None:
    if source.suffix == ".7z":
        proc = subprocess.Popen([SEVEN_ZIP, "e", "-so", str(source)], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, bufsize=1 << 20)
        stream = proc.stdout
    else:
        stream = open(source, "rb")
    chunks, n, pending = [], 0, []
    with Pool() as pool:
        for arr in pool.imap_unordered(keys_of, games(stream, plies), chunksize=2000):
            pending.append(arr)
            n += 1
            if len(pending) >= 200_000:
                chunks.append(np.concatenate(pending))
                pending = []
                print(f"{n:,} games", flush=True)
    if pending:
        chunks.append(np.concatenate(pending))
    allkeys = np.concatenate(chunks)
    del chunks
    uniq, counts = np.unique(allkeys, return_counts=True)
    keep = counts >= MIN_GAMES
    np.savez(out, keys=uniq[keep], counts=counts[keep].astype(np.int32))
    print(f"{n:,} master games, {len(allkeys):,} positions, "
          f"{int(keep.sum()):,} reached in {MIN_GAMES}+ games -> {out}")


# ------------------------------------------------------------------ lookup

class GameIndex:
    def __init__(self, file: Path):
        data = np.load(file)
        self.keys, self.counts = data["keys"], data["counts"]

    def games(self, board: chess.Board) -> int:
        """How many master games reached this position (0: fewer than 3)."""
        k = key(board)
        i = int(np.searchsorted(self.keys, k))
        return int(self.counts[i]) if i < len(self.keys) and self.keys[i] == k else 0


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] != "build":
        raise SystemExit(__doc__)
    plies = int(sys.argv[sys.argv.index("--plies") + 1]) if "--plies" in sys.argv else 24
    build(Path(sys.argv[2]), Path(sys.argv[3]), plies)
