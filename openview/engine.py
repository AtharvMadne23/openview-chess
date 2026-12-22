"""Stockfish wrapper: start the engine, analyse positions, return readable lines."""
from __future__ import annotations

import os
import subprocess
import sys
from collections import OrderedDict
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import chess
import chess.engine

from .paths import stockfish_path


@dataclass
class Line:
    """One candidate line from a multi-PV search. Scores are from White's side."""

    rank: int               # 1 = engine's best move
    depth: int
    score_cp: int | None    # centipawns, + is good for White; None when a mate is found
    mate: int | None        # mate in N moves, + White mates, - Black mates
    moves: list[chess.Move]
    pv_san: str             # e.g. "4. c3 Nf6 5. d4 exd4"

    @property
    def best_move(self) -> chess.Move | None:
        return self.moves[0] if self.moves else None

    def score_text(self) -> str:
        if self.mate is not None:
            return f"#{self.mate}"
        return f"{self.score_cp / 100:+.2f}"


def _default_threads() -> int:
    # Leave a couple of cores free so the UI stays responsive.
    return max(1, (os.cpu_count() or 2) - 2)


class Engine:
    """A running Stockfish process. Use as a context manager or call close()."""

    def __init__(self, path: str | os.PathLike | None = None,
                 threads: int | None = None, hash_mb: int = 256):
        popen_args = {}
        if sys.platform == "win32":  # no console window flashing up in the GUI app
            popen_args["creationflags"] = subprocess.CREATE_NO_WINDOW
        self._engine = chess.engine.SimpleEngine.popen_uci(
            str(path or stockfish_path()), **popen_args)
        self._engine.configure({"Threads": threads or _default_threads(),
                                "Hash": hash_mb})

    @property
    def name(self) -> str:
        return self._engine.id.get("name", "UCI engine")

    def analyse(self, board: chess.Board, *, seconds: float | None = None,
                depth: int | None = None, multipv: int = 3) -> list[Line]:
        """Search the position and return up to `multipv` lines, best first."""
        if seconds is None and depth is None:
            seconds = 2.0
        infos = self._engine.analyse(board, chess.engine.Limit(time=seconds, depth=depth),
                                     multipv=multipv)
        lines = []
        for rank, info in enumerate(infos, start=1):
            score = info["score"].white()
            moves = info.get("pv", [])
            lines.append(Line(rank=rank, depth=info.get("depth", 0),
                              score_cp=score.score(), mate=score.mate(),
                              moves=moves, pv_san=board.variation_san(moves)))
        return lines

    def best_move(self, board: chess.Board, seconds: float = 1.0) -> chess.Move:
        return self._engine.play(board, chess.engine.Limit(time=seconds)).move

    def close(self) -> None:
        self._engine.quit()

    def _start_analysis(self, board: chess.Board, multipv: int):
        return self._engine.analysis(board, multipv=multipv)

    def __enter__(self) -> "Engine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def position_key(board: chess.Board) -> str:
    """The position without the move counters: the same position reached by another order
    of moves, or again later, has the same key."""
    return " ".join(board.fen().split()[:4])


class LiveAnalysis:
    """Analyse a position until told otherwise, calling on_update(board, lines) as the
    search deepens. Starting a new position stops the previous search.

    The deepest lines found for each position are kept, so coming back to one shows them at
    once; the search there carries on, and only reports again once it goes deeper."""

    CACHE_SIZE = 20000

    def __init__(self, engine: Engine, on_update: Callable[[chess.Board, list[Line]], None],
                 interval: float = 0.3):
        self._engine = engine
        self._on_update = on_update
        self._interval = interval
        self._lock = threading.Lock()
        self._current = None   # running SimpleAnalysisResult
        self._thread = None
        self._cache: "OrderedDict[str, list[Line]]" = OrderedDict()   # position -> deepest lines

    @staticmethod
    def _depth(lines: list[Line]) -> int:
        return min((l.depth for l in lines), default=0)

    def cached(self, board: chess.Board) -> list[Line] | None:
        """The deepest lines found so far for this position, if it has been analysed."""
        with self._lock:
            return self._cache.get(position_key(board))

    def _keep(self, board: chess.Board, lines: list[Line]) -> None:
        key = position_key(board)
        with self._lock:
            self._cache[key] = lines
            self._cache.move_to_end(key)
            while len(self._cache) > self.CACHE_SIZE:
                self._cache.popitem(last=False)

    def start(self, board: chess.Board, multipv: int = 3) -> None:
        self.stop()
        board = board.copy()
        if board.is_game_over():
            self._on_update(board, [])
            return
        known = self.cached(board)
        if known:
            self._on_update(board, known)
        with self._lock:
            self._current = self._engine._start_analysis(board, multipv)
            self._thread = threading.Thread(target=self._run, args=(self._current, board, multipv),
                                            daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            current, thread = self._current, self._thread
            self._current = self._thread = None
        if current is not None:
            current.stop()
        if thread is not None:
            thread.join(timeout=2)

    def _run(self, result, board: chess.Board, multipv: int) -> None:
        # Send once every line of a depth has arrived (fewer lines if few legal moves).
        last_rank = min(multipv, board.legal_moves.count())
        by_rank: dict[int, Line] = {}
        last_sent = 0.0
        known = self.cached(board)
        shown = self._depth(known) if known and len(known) >= last_rank else 0
        try:
            for info in result:
                if "pv" not in info or "score" not in info:
                    continue
                rank = info.get("multipv", 1)
                score = info["score"].white()
                by_rank[rank] = Line(rank=rank, depth=info.get("depth", 0),
                                     score_cp=score.score(), mate=score.mate(),
                                     moves=info["pv"], pv_san=board.variation_san(info["pv"]))
                now = time.monotonic()
                if rank == last_rank and now - last_sent >= self._interval:
                    lines = [by_rank[r] for r in sorted(by_rank)]
                    if self._depth(lines) <= shown:
                        continue                 # not yet past what was found here before
                    last_sent, shown = now, self._depth(lines)
                    self._keep(board, lines)
                    if self._current is result:  # ignore a search we've moved on from
                        self._on_update(board, lines)
        except chess.engine.AnalysisComplete:
            pass


class BackgroundEvaluator:
    """A second, small Stockfish that evaluates positions one at a time to a fixed depth,
    newest request first, calling callback(key, line) with each result. It never touches
    the live analysis on screen, so you can move on while it works."""

    def __init__(self, depth: int = 20, max_seconds: float = 20, threads: int = 2,
                 hash_mb: int = 64):
        self.depth = depth
        self._max_seconds = max_seconds
        self._threads, self._hash = threads, hash_mb
        self._jobs: "OrderedDict[object, tuple[chess.Board, Callable]]" = OrderedDict()
        self._running = None
        self._cond = threading.Condition()
        self._closed = False
        self._engine: Engine | None = None
        threading.Thread(target=self._work, daemon=True).start()

    def request(self, key, board: chess.Board, callback: Callable, urgent: bool = True) -> None:
        """Queue a position. Urgent ones (the position you're on) go first; the others wait
        behind everything already queued."""
        with self._cond:
            if key == self._running:
                return
            if key not in self._jobs:
                self._jobs[key] = (board.copy(), callback)
            self._jobs.move_to_end(key, last=urgent)
            self._cond.notify()

    def pending(self, key) -> bool:
        with self._cond:
            return key == self._running or key in self._jobs

    def _work(self) -> None:
        while True:
            with self._cond:
                while not self._jobs and not self._closed:
                    self._cond.wait()
                if self._closed:
                    return
                key, (board, callback) = self._jobs.popitem(last=True)
                self._running = key
            try:
                if self._engine is None:
                    self._engine = Engine(threads=self._threads, hash_mb=self._hash)
                line = self._engine.analyse(board, seconds=self._max_seconds, depth=self.depth,
                                            multipv=1)[0]
            except Exception:
                line = None                       # engine gone (closing) or failed
            with self._cond:
                self._running = None
            if line is not None:
                try:
                    callback(key, line)
                except Exception:
                    pass

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._jobs.clear()
            self._cond.notify_all()
        if self._engine:
            try:
                self._engine.close()
            except Exception:
                pass
