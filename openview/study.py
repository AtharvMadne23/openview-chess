"""The user's own work on a book: saved self-analysis lines and position notes.

Kept apart from the .ovbook so a book can be re-processed without losing anything.
One JSON file per book in the user data folder:

    {"lines": [{"id", "section", "path": [uci...], "branch": 7, "losing": false,
                "eval": "+0.35", "created": "..."}],
     "notes": {"<section>|<uci path>": "text"},
     "evals": {"<section>|<uci path>": {"text": "+0.35", "depth": 20, "cp": 35, "mate": null}}}

`path` is the whole line from the start position; `branch` is the index of its first
move that isn't in the book (where the self-analysis begins).
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path


def write_json(file: Path, data) -> None:
    """Write atomically so a crash never leaves a half-written file."""
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(file.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, file)


class Study:
    def __init__(self, file: Path):
        self.file = file
        data = {}
        if file.exists():
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                file.rename(file.with_suffix(".corrupt.json"))  # keep it, start fresh
        self.lines: list[dict] = data.get("lines", [])
        self.notes: dict[str, str] = data.get("notes", {})
        # engine evals of analysis positions (older files hold just the text, depth unknown)
        self.evals: dict[str, dict | str] = data.get("evals", {})

    def save(self) -> None:
        write_json(self.file, {"lines": self.lines, "notes": self.notes, "evals": self.evals})

    # ---------- lines ----------

    def lines_through(self, section: str, path: list[str]) -> list[dict]:
        n = len(path)
        return [l for l in self.lines if l["section"] == section and l["path"][:n] == path]

    def is_saved(self, section: str, path: list[str]) -> bool:
        return bool(self.lines_through(section, path))

    def save_line(self, section: str, path: list[str], branch: int,
                  losing: bool, evaluation: str) -> dict:
        # A line that just extends an existing saved line replaces it.
        for line in self.lines:
            if line["section"] == section and path[:len(line["path"])] == line["path"]:
                line.update(path=list(path), losing=losing, eval=evaluation,
                            branch=min(line["branch"], branch))
                self.save()
                return line
        line = {"id": uuid.uuid4().hex[:8], "section": section, "path": list(path),
                "branch": branch, "losing": losing, "eval": evaluation,
                "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
        self.lines.append(line)
        self.save()
        return line

    def delete_line(self, line_id: str) -> None:
        self.lines = [l for l in self.lines if l["id"] != line_id]
        self.save()

    def delete_from(self, section: str, path: list[str], move: str | None = None) -> int:
        """Remove what your saved lines add beyond `path` (only those continuing with `move`,
        if given): a line that leaves the book at `path` or later goes entirely, one you're
        already inside is cut back to `path`. Returns how many lines were removed or shortened."""
        n, kept, changed = len(path), [], 0
        for line in self.lines:
            if line["section"] != section or line["path"][:n] != path or len(line["path"]) <= n                     or (move and line["path"][n] != move):
                kept.append(line)
                continue
            changed += 1
            if n > line["branch"]:                 # path is inside this line: keep its start
                line["path"] = list(path)
                kept.append(line)
        # a shortened line that's now just the start of another saved line adds nothing
        out = []
        for line in kept:
            covered = any(o is not line and o["section"] == line["section"]
                          and len(o["path"]) > len(line["path"])
                          and o["path"][:len(line["path"])] == line["path"] for o in kept)
            if not covered:
                out.append(line)
        self.lines = out
        self.save()
        return changed

    def forget_positions(self, section: str, keep) -> None:
        """Drop notes and evals of `section` whose positions `keep(path)` no longer allows."""
        for store in (self.notes, self.evals):
            for key in list(store):
                sec, _, moves = key.partition("|")
                if sec == section and not keep(moves.split() if moves else []):
                    del store[key]
        self.save()

    # ---------- notes ----------

    @staticmethod
    def _key(section: str, path: list[str]) -> str:
        return f"{section}|{' '.join(path)}"

    def eval_entry(self, section: str, path: list[str]) -> dict | None:
        found = self.evals.get(self._key(section, path))
        if isinstance(found, str):
            return {"text": found, "depth": 0, "cp": None, "mate": None}
        return found

    def eval_of(self, section: str, path: list[str]) -> str:
        found = self.eval_entry(section, path)
        return found["text"] if found else ""

    def set_eval(self, section: str, path: list[str], entry: dict) -> None:
        self.evals[self._key(section, path)] = entry
        self.save()

    def update_line_eval(self, section: str, path: list[str], text: str, losing) -> None:
        """A deeper eval of where saved lines end: `losing(branch)` says if it's losing."""
        changed = False
        for line in self.lines:
            if line["section"] == section and line["path"] == list(path):
                line.update(eval=text, losing=losing(line["branch"]))
                changed = True
        if changed:
            self.save()

    def note(self, section: str, path: list[str]) -> str:
        return self.notes.get(self._key(section, path), "")

    def set_note(self, section: str, path: list[str], text: str) -> None:
        key = self._key(section, path)
        if text.strip():
            self.notes[key] = text
        else:
            self.notes.pop(key, None)
        self.save()
