# OpenView Chess

An offline Windows desktop app for studying chess openings from books. Each section of a book
is shown as its moves, its variations and the author's own words, on a board you can play on,
with Stockfish running beside it.

![icon](Openview%20Shortcut.png)

## What it does

- **Read the book on the board.** Chapters and sections across the top; the text for the
  current position on the left; the main line and the book's variations on the right. Moves
  mentioned in the text are links that jump to that position.
- **Explanations acted out.** Click a phrase with a dotted blue underline and the board shows
  what it means: the pinned piece freezes, the attack lights up, the plan is played out. A
  phrase with dots after it holds several ideas, one per click. The board goes back to the
  position when you click again or move on.
- **Engine.** Stockfish analyses the current position live (three lines, with an
  evaluation bar). Switch it off any time.
- **Your own analysis.** Play a move the book doesn't cover and the Self-analysis button
  lights up. Explore freely, then save the positions you want to keep. Saved lines are marked
  in the Variations tab (red when the engine finds them losing), you can write notes on them,
  and a purple fork icon on the main line shows where you explored from. The book's text is
  never edited. Unsaved exploration is dropped when you close the app.
- **Memorization mode.** Practise a section's main line from memory, as the side the
  opening is played from or as both colors. A wrong move flashes the board red and sends you
  back 2 moves (4 with both colors). The book's comments for the moves you've played are
  shown, but hidden after a mistake until you're past the move you missed.
- **Named lines as variations.** In books made from a repertoire study, each section opens
  where it branches off an earlier line, and the other lines from the current position are
  listed in the Variations tab.

Keys: <kbd>←</kbd> <kbd>→</kbd> step, <kbd>Home</kbd> <kbd>End</kbd> start and end of the line,
<kbd>F</kbd> flip the board, <kbd>Esc</kbd> leave memorization mode.

## Getting started

Needs Windows 10 or 11 and [Python 3.10 or newer](https://www.python.org/downloads/) (tick
"Add python.exe to PATH" when installing).

1. Download this repository (green **Code** button → **Download ZIP**, then extract it, or
   `git clone`).
2. Double-click **`setup.bat`**. It:
   - installs the two Python packages the app needs (`chess`, `pywebview`);
   - downloads **Stockfish 19** from the [official release](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19)
     into `engine\stockfish.exe` (about 80 MB; the engine isn't stored in this repository
     because it's over GitHub's file size limit);
   - puts an **OpenView Chess** shortcut on the desktop.
3. Copy the books you've been given (`.ovbook` files) into the **`books`** folder.
4. Start the app from the desktop shortcut or **`Start OpenView.bat`**.

Run `setup.bat` again at any time; it skips what's already done. To install by hand
instead: `pip install -r requirements.txt`, put a Stockfish executable at
`engine\stockfish.exe`, and run `python OpenView.py`. Without Stockfish the app still works,
with no engine.

Your saved lines, notes and where you were in each section are kept in `userdata\` next to
the program.

## Books

Books live in `books\` as `.ovbook` files: one standard format for every course, whatever it
was made from (chapters, sections, and a move tree per section with the text attached to
positions). It is described in [docs/ovbook-format.md](docs/ovbook-format.md). The app reads
the files as they are; it never reads PDFs. One book is
included: **Sicilian (Accelerated Dragon)**, from a
[Lichess study](https://lichess.org/study/XcjzDJRi) by Monnt, Dr_KaspEvil and
Peng_Dehuai1898-1974. The others are the content of published, copyrighted books and
courses, so they're shared separately. Put the `.ovbook` files you receive into `books\`.

## Project layout

```
setup.bat            one-time setup (packages, Stockfish, desktop shortcut)
Start OpenView.bat   start the app without a console window
OpenView.py          the app's entry point
openview/            Python side: the window, position model, books, engine, saved study
ui/                  the web UI (chessground board, panels, memorization mode)
engine/              stockfish.exe goes here (setup downloads it)
books/               put .ovbook files here
annotations/         what the board acts out for each book (used only if you have the book)
```

## Credits

- [Stockfish](https://stockfishchess.org/) (GPLv3) for analysis.
- [chessground](https://github.com/lichess-org/chessground) (GPLv3) for the board.
- [python-chess](https://github.com/niklasf/python-chess) and
  [pywebview](https://pywebview.flowrl.com/).
