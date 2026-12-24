"""Load processed books (.ovbook) and navigate their move trees.

Every course, whatever it was converted from, is in the same format (docs/ovbook-format.md).
Sections are named lines of one repertoire: a move into another section's line moves you
into that section, and lines that leave a position are offered as its variations.

A position inside a section is identified by its *path*: the list of UCI moves from
the start position. In every node's `children`, the first child is the book's main
line and the others are the book's variations.
"""
from __future__ import annotations

import json
from pathlib import Path

from .annotations import add_annotations

FORMAT_VERSION = 2   # tools/convert/ovbook.py writes this version


class Section:
    def __init__(self, book: "Book", chapter: dict, data: dict):
        self.book = book
        self.chapter = chapter
        self.id = data["id"]
        self.title = data["title"]
        self.heading = data.get("heading", "")
        self.side = data.get("side", "white")   # the side the opening is played from
        self.pages = data.get("pages", [])
        self.intro = data.get("intro", "")
        self.outro = data.get("outro", "")
        self.annotations = data.get("annotations", [])   # for the intro and outro
        self.root = {"children": data.get("moves", [])}
        # Where the section opens: the position it's about, on its main line (see
        # docs/ovbook-format.md). Arriving in the section always lands here.
        self.start = int(data.get("start", 0))
        self._main: list[str] | None = None

    @property
    def key(self) -> str:
        return f"{self.book.id}/{self.id}"

    def node(self, path: list[str]) -> dict | None:
        node = self.root
        for uci in path:
            node = next((c for c in node.get("children", []) if c["uci"] == uci), None)
            if node is None:
                return None
        return node

    def nodes_along(self, path: list[str]) -> list[dict]:
        """Book nodes for each move of `path`, stopping where the path leaves the book."""
        out, node = [], self.root
        for uci in path:
            node = next((c for c in node.get("children", []) if c["uci"] == uci), None)
            if node is None:
                break
            out.append(node)
        return out

    def main_continuation(self, path: list[str]) -> list[str]:
        node = self.node(path)
        out = []
        while node and node.get("children"):
            node = node["children"][0]
            out.append(node["uci"])
        return out

    def main_line(self) -> list[str]:
        if self._main is None:
            self._main = self.main_continuation([])
        return list(self._main)

    def start_path(self) -> list[str]:
        """The moves to the position the section is about (its named opening begins here)."""
        return self.main_line()[:self.start]


class Book:
    def __init__(self, data: dict, file: Path):
        if data.get("format") != "openview-book":
            raise ValueError(f"{file.name} is not an OpenView book")
        if data.get("version") != FORMAT_VERSION:
            raise ValueError(f"{file.name} is format version {data.get('version')}, this app "
                             f"reads version {FORMAT_VERSION}: rebuild it with the book tools")
        self.file = file
        self.id = data["id"]
        self.title = data["title"]
        self.author = data.get("author", "")
        self.year = data.get("year")
        self.source = data.get("source", "")
        self.page_offset = data.get("page_offset", 0)
        self.chapters = []
        self.sections: dict[str, Section] = {}
        for ch in data["chapters"]:
            chapter = {"id": ch["id"], "title": ch.get("title", ""),
                       "subtitle": ch.get("subtitle", ""), "sections": []}
            for s in ch["sections"]:
                section = Section(self, chapter, s)
                chapter["sections"].append(section)
                self.sections[section.id] = section
            self.chapters.append(chapter)
        self.parent: dict[str, str | None] = {}
        for ch in self.chapters:
            self._nest(ch["sections"])

    def _nest(self, sections: list[Section]) -> None:
        """Each section's parent in its chapter: the earlier section whose starting position
        comes last on the way to its own. (The book introduces an opening before its
        variations.) A section with no moves heads a chapter only when it comes first."""
        for i, s in enumerate(sections):
            mine, best = s.start_path(), None
            for j, t in enumerate(sections[:i]):
                theirs = t.start_path()
                if mine[:len(theirs)] != theirs or (not theirs and j != 0):
                    continue
                if best is None or len(theirs) >= len(best[1]):   # a tie: the nearer one
                    best = (t, theirs)
            self.parent[s.id] = best[0].id if best else None

    def entering(self, path: list[str], exclude: "Section") -> "Section | None":
        """The other section whose named opening begins exactly at `path`, if any."""
        if not path:
            return None
        for s in self.sections.values():
            if s is not exclude and s.start and s.start_path() == path:
                return s
        return None

    def lines_from(self, path: list[str], exclude: "Section") -> list[tuple[str, list["Section"]]]:
        """Other sections whose main line passes through `path`, grouped by their next move."""
        out: dict[str, list[Section]] = {}
        n = len(path)
        for section in self.sections.values():
            if section is exclude:
                continue
            line = section.main_line()
            if len(line) > n and line[:n] == path:
                out.setdefault(line[n], []).append(section)
        return list(out.items())

    def section_with(self, path: list[str], exclude: "Section") -> "Section | None":
        """The first other section whose book tree contains `path` (main line preferred)."""
        others = [s for s in self.sections.values() if s is not exclude]
        for s in others:
            if s.main_line()[:len(path)] == path:
                return s
        return next((s for s in others if s.node(path) is not None), None)

    def summary(self) -> dict:
        return {
            "id": self.id, "title": self.title, "author": self.author, "year": self.year,
            "chapters": [{"id": c["id"], "title": c["title"], "subtitle": c["subtitle"],
                          "sections": [{"id": s.id, "title": s.title, "parent": self.parent.get(s.id)}
                                       for s in c["sections"]]}
                         for c in self.chapters],
        }


def load_library(folders: list[Path]) -> dict[str, Book]:
    """The books in these folders, with their annotations from the `annotations` folder beside
    each. Annotations for a book that isn't there are ignored."""
    books: dict[str, Book] = {}
    for folder in folders:
        for file in sorted(folder.glob("*.ovbook")):
            try:
                book = Book(json.loads(file.read_text(encoding="utf-8")), file)
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                print(f"skipping {file}: {exc}")
                continue
            books[book.id] = book
    for folder in folders:
        for file in sorted((folder.parent / "annotations").glob("*.json")):
            if file.stem not in books:
                continue
            try:
                lost = add_annotations(books[file.stem], file)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"skipping {file}: {exc}")
                continue
            if lost:
                print(f"{file}: {lost} annotated texts aren't in the book any more")
    return books
