"""Smoke test: start Stockfish, analyse two positions, print the results.

Run from the project folder:  python tools/engine_test.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chess  # noqa: E402

from openview.engine import Engine  # noqa: E402

POSITIONS = {
    "Italian Game (1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5)": "e4 e5 Nf3 Nc6 Bc4 Bc5",
    "Mate in 1 check (Scholar's mate setup)": "e4 e5 Bc4 Nc6 Qh5 Nf6",
}

with Engine() as engine:
    print(f"Engine: {engine.name}\n")
    for title, moves in POSITIONS.items():
        board = chess.Board()
        for san in moves.split():
            board.push_san(san)
        start = time.perf_counter()
        lines = engine.analyse(board, seconds=3, multipv=3)
        took = time.perf_counter() - start
        print(f"{title}  ({took:.1f}s)")
        for line in lines:
            print(f"  {line.rank}. [{line.score_text():>6}] depth {line.depth:>2}  {line.pv_san[:70]}")
        print()
