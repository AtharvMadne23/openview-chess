"""Load processed books (.ovbook) and navigate their move trees.

A position inside a section is identified by its *path*: the list of UCI moves from
the start position. In every node's `children`, the first child is the book's main
line and the others are the book's variations.
"""
from __future__ import annotations

import json
from pathlib import Path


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
        self.root = {"children": data.get("moves", [])}
        self.branch = 0          # where this line leaves an earlier one (variation_sections books)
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


class Book:
    def __init__(self, data: dict, file: Path):
        if data.get("format") != "openview-book":
            raise ValueError(f"{file.name} is not an OpenView book")
        self.file = file
        self.id = data["id"]
        self.title = data["title"]
        self.author = data.get("author", "")
        self.year = data.get("year")
        self.page_offset = data.get("page_offset", 0)
        # Sections that are named lines of one repertoire (a study's chapters): each opens
        # where it leaves an earlier line, and they show up as each other's variations.
        self.variation_sections = bool(data.get("variation_sections", False))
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
        if self.variation_sections:
            seen: list[list[str]] = []
            for section in self.sections.values():
                line = section.main_line()
                best = 0
                for other in seen:
                    n = 0
                    while n < min(len(line), len(other)) and line[n] == other[n]:
                        n += 1
                    best = max(best, n)
                section.branch = best if best < len(line) else 0
                seen.append(line)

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
                          "sections": [{"id": s.id, "title": s.title} for s in c["sections"]]}
                         for c in self.chapters],
        }


def load_library(folders: list[Path]) -> dict[str, Book]:
    books: dict[str, Book] = {}
    for folder in folders:
        for file in sorted(folder.glob("*.ovbook")):
            try:
                book = Book(json.loads(file.read_text(encoding="utf-8")), file)
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                print(f"skipping {file}: {exc}")
                continue
            books[book.id] = book
    return books
