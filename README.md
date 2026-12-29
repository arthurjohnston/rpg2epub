# rpg2epub

Turns roleplaying books and zines from PDF into EPUB files that read well on a Kindle or other e-reader.

It puts two-column pages in reading order, moves sidebars out of the middle of sentences, rebuilds tables
and stat blocks, gives large art its own page, and makes chapters and sections into links. It runs entirely
on your computer.

**It can't convert scanned books yet.** Those are pictures of pages, and are skipped with a message.

## 1. Install (once)

You need [Python](https://www.python.org/downloads/) 3.11 or newer. Everything else is installed for you.

Open a terminal in this folder (the one with `README.md` in it) and run:

**Linux or Mac**

    python3 -m venv .venv
    .venv/bin/pip install -e .

**Windows**

    py -m venv .venv
    .venv\Scripts\pip install -e .

If Linux says `ensurepip is not available`, run `sudo apt install python3-venv` and try again.

## 2. Convert

Give it a PDF, or a folder to convert every PDF inside it:

    .venv/bin/rpg2epub "My Book.pdf"
    .venv/bin/rpg2epub "/path/to/my rpg pdfs"

On Windows, type `.venv\Scripts\rpg2epub` instead of `.venv/bin/rpg2epub`.

Keep the quotes if the name has spaces. The results go in a folder called `epubs`. Running it again
**replaces** books of the same name there. Your PDFs are never changed.

| Option | What it does |
|---|---|
| `-o FOLDER` | put the results somewhere other than `epubs` |
| `--color` | keep pictures in color (the default is grayscale) |
| `--type book`, `novel` or `handout` | use if it guessed the wrong kind of document |
| `--game NAME` | use if it guessed the wrong game; `--help` lists the names |
| `-j N` | convert N books at once; use `-j 1` if the computer runs out of memory |

## 3. Read

**On a Kindle:** go to [amazon.com/sendtokindle](https://www.amazon.com/sendtokindle), sign in, and drop the
EPUB files in. They show up in the Kindle's library once it is on Wi-Fi. This uploads the books to your
Amazon account. To avoid that, use a USB cable and the main window of [Calibre](https://calibre-ebook.com/)
("Send to device"). Copying an EPUB onto a Kindle by hand does not work.

**On other e-readers:** most open EPUB files directly.

**On a computer:** open the file in Calibre or any other EPUB reader.

## If something looks wrong

Each book gets a `.report.txt` beside it. It says what type and game were chosen and why, and lists pages
that were kept as pictures or handled specially.

| Message or problem | What to do |
|---|---|
| pictures are far too dark | run it from `.venv` as shown above, not with Ubuntu's own PyMuPDF |
| `scanned pages, needs OCR` | the PDF has no usable text; not supported yet |
| `not a readable PDF` | usually an unfinished download; download it again |
| `needs a password` | save a copy without the password first |
| most of a book came out as pictures | try `--type book` |
| a novel has odd boxes or tables | try `--type novel` |

Books are kept out of Git: `.gitignore` skips `epubs`, `example_pdfs` and every PDF, EPUB and report.

Two PDFs with the same file name in different folders would overwrite each other's result. Convert those
one at a time with different `-o` folders.

## License

rpg2epub is free software under the [GNU AGPL, version 3](LICENSE), as is PyMuPDF, which it uses to read
PDFs. The English word list has [its own license](rpg2epub/data/WORDS-LICENSE.txt). The license covers the
program, not the books you convert: those stay under their publishers' terms.

---

# For developers

Run the tests with `.venv/bin/python -m unittest discover tests`. Because of `-e` in the install step,
changes to the code take effect straight away.

| File | Job |
|---|---|
| `extract.py` | text, boxes and images from the PDF; removes page furniture and doubled text |
| `layout.py` | columns, tables, paragraphs, shadowtalk, headings, sidebar placement |
| `textfix.py` | broken letters, split words, unreadable characters |
| `kinds.py` | decides between book, novel and handout; finds the chapters of novels |
| `handout.py` | maps, forms, screens and cards: cuts pages into readable pictures |
| `games/` | one module per game line |
| `epub.py` | writes the EPUB; all styling is in `CSS` |
| `data/` | English word list (SCOWL, see `WORDS-LICENSE.txt`), used to rejoin split words |

Sidebar placement is in `Layout.place_sidebars`: each goes to the nearest subsection
boundary inside the section where it was printed.

## Types

- **book** - columns, sidebars, tables, headings, comments. The default.
- **novel** - one column of prose from edge to edge, 40 pages or more. No boxes or tables; chapters are
  numbers that count upward, `Prologue`, or a title in capitals above `by Author`.
- **handout** - short documents with little running text, or nothing but tables. Pages of prose stay text;
  the rest become pictures, cut in two (and turned) when the print would be too small to read.

## Adding a game

Shadowrun is well tested. D&D is a small start, tested only on the free 5th edition rules. Other games
use general rules.

Copy `games/dnd.py`, change it, and list the class in `games/__init__.py`. Everything is optional:

| Field | Use |
|---|---|
| `names`, `terms` | how to recognise the game: its name in the title or file name, words only it uses |
| `editions` | `Edition(name, fonts, code, phrase)`; fonts count most, then the file name, then the text |
| `stats` | the column heads of a stat line, in capitals |
| `labels` | bold words that open a new line in a stat block |
| `comment_styles`, `is_comment`, ... | in-character comments such as shadowtalk; see `games/shadowrun.py` |

Nothing outside `games/` may depend on one game.
