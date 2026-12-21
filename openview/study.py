"""The user's own work on a book: saved self-analysis lines and position notes.

Kept apart from the .ovbook so a book can be re-processed without losing anything.
One JSON file per book in the user data folder:

    {"lines": [{"id", "section", "path": [uci...], "branch": 7, "losing": false,
                "eval": "+0.35", "created": "..."}],
     "notes": {"<section>|<uci path>": "text"}}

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
        self.evals: dict[str, str] = data.get("evals", {})   # 5-second engine evals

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

    # ---------- notes ----------

    @staticmethod
    def _key(section: str, path: list[str]) -> str:
        return f"{section}|{' '.join(path)}"

    def eval_of(self, section: str, path: list[str]) -> str:
        return self.evals.get(self._key(section, path), "")

    def set_eval(self, section: str, path: list[str], text: str) -> None:
        self.evals[self._key(section, path)] = text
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
