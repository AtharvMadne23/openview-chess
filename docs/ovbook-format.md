# The OpenView course format (`.ovbook`, version 2)

Every course the app reads, whatever it was made from (a scanned book, a Lichess study, a
PGN), is one `.ovbook` file in this format. Converters (in the separate OpenView Chess Workshop folder, `tools/convert/`) build a course in
whatever shape suits them and then pass it through `ovbook.finalize()` (in
`tools/convert/ovbook.py`), which puts it in this exact form, works out each section's start,
and checks every move. The app refuses any other version.

The file is UTF-8 JSON. Keys always appear in the order listed here.

## Book

| key | type | |
|---|---|---|
| `format` | `"openview-book"` | |
| `version` | `2` | |
| `id` | string | file name without `.ovbook`, e.g. `fine-ideas` |
| `title`, `author` | string | |
| `year` | number or null | |
| `source` | string | where it came from (URL or description), may be empty |
| `page_offset` | number | PDF page = book page + offset; `0` when there are no pages |
| `chapters` | list of chapters | |

## Chapter

`id`, `title`, `subtitle` (strings) and `sections` (a list). Chapters are the chips in the
top bar; sections are the tabs inside them.

## Section

| key | type | |
|---|---|---|
| `id` | string | lowercase letters, digits and `-`; unique in the book |
| `title` | string | tab label |
| `heading` | string | shown above the text; may name the opening's moves, e.g. `Evans Gambit: 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.b4` |
| `side` | `"white"` / `"black"` | the side the opening is played from (board orientation, memorization mode) |
| `pages` | list of numbers | book pages it covers, may be empty |
| `start` | number | how many moves of the main line lead to the position the section opens on |
| `intro`, `outro` | rich text | before the first move / after the last |
| `annotations` | list, optional | for phrases of the intro and outro, see below |
| `moves` | list of nodes | the move tree from the initial position; may be empty for a text-only section |

**Start.** When you open a section, or come back to it, the board goes to the position
after `start` moves of its main line. `finalize()` sets it to whichever is further along:

- the moves the heading names, when they are the start of the main line, or
- the point where the main line leaves the main line of an earlier section in the book.

A converter can set `start` itself to override this.

**Sections are lines of one repertoire.** In every course, a move on the board that leaves
the current section's tree but follows another section's moves takes you into that section,
and the other sections' lines leaving a position are listed in its Variations tab.

## Node

| key | | |
|---|---|---|
| `uci` | required | e.g. `g1f3` |
| `san` | required | e.g. `Nf3`; always regenerated from the board |
| `nag` | optional | `!`, `?`, `!?`, ... |
| `before` | optional | rich text shown before the move |
| `text` | optional | rich text shown after the move |
| `annotations` | optional | for phrases of `before` and `text`, see below |
| `page` | optional | book page where the move appears |
| `diagram` | optional | the book's diagram number at this position |
| `desc` | optional | the move as the source wrote it (e.g. descriptive `Kt-KB3`) |
| `children` | optional | the next moves; the first is the main line, the rest are variations |

Empty optional fields are left out.

## Rich text

Plain text with paragraphs separated by a blank line, plus:

- `*emphasis*`
- `[[label|e2e4 e7e5 g1f3]]`: a link to the position reached by those moves from the initial
  position (or `[[label|<FEN>]]` for a position outside the tree).

## Annotations

An annotation tells the board how to act out a phrase of the text when the reader clicks it, in the
notation of `visual-concepts.md`. A book's annotations are in `annotations/<book id>.json`, in the
folder beside `books`:

```json
{"format": "openview-annotations", "version": 1, "texts": {
"bb227d66892e": [[24, 20, "ng4->Be3"], [51, 14, "Bf4? Nxd4"]]
}}
```

- The key names a text: the first 12 hex digits of the SHA-1 of the moves to its position (UCI, separated
  by spaces), a line break, and the text. Sections that share a comment share its annotations.
- Each entry is where the phrase starts, how long it is, and what to show. The file quotes nothing
  from the book. Without the book it does nothing, and annotations for a text that has changed are
  left out.
- The phrase must be plain words (not across a link or `*emphasis*`), and phrases can't overlap.
- One phrase can hold several ideas, shown one click at a time: separate them with `next` or `or`.
- It plays from the position its text is about: for `text` the one after the move, for `before` the
  one before it, for `intro` the initial position, for `outro` the end of the main line. Start with
  `jump` for any other position.
- The app checks each one against the position and leaves out those that fail.
  `python -m openview.annotations books/<id>.ovbook`, run in the app's folder, lists them.

They are written as `phrase | note` lines in the workshop's `books_src/<id>/annotations.txt`;
`python tools/convert/annotate.py build <id>` checks them and makes the file. A small course can also
carry its own, in the `annotations` field of a section or node, as pairs of the phrase and the note:
`[["attacking the bishop", "ng4->Be3"]]`.

## Making a course

| source | converter |
|---|---|
| a book written up as `.ovsrc` files (descriptive or modern notation) | `python tools/convert/compile_book.py books_src/<id> books/<id>.ovbook` |
| a Lichess study / PGN with chapters | `python tools/convert/pgn_to_book.py books_src/<id>/book.json books/<id>.ovbook` |

A new kind of source needs only a new converter that ends with `ovbook.finalize()` and
`ovbook.write()`.
