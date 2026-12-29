# rpg2epub

Turns roleplaying books and zines from PDF into e-books that read well on a Kindle or other e-reader.

It puts two-column pages in reading order, moves sidebars out of the middle of sentences, rebuilds tables
and stat blocks, gives large art its own page, and makes chapters and sections into links. It runs on your
own computer: your books are not uploaded anywhere, and your PDFs are never changed.

**It can't convert scanned books yet.** Those are photos of pages, and are skipped with a message.

## 1. Get it (once)

1. Install **Python** from [python.org/downloads](https://www.python.org/downloads/): download it, open it,
   and accept the suggested choices. Any version from 3.11 on works.
2. **[Download rpg2epub](https://github.com/arthurjohnston/rpg2epub/archive/refs/heads/main.zip)** (a ZIP file).
3. Unpack it. On Windows, right-click the ZIP and choose **Extract All**. On a Mac, double-click it. You get
   a folder called `rpg2epub-main`. Put it somewhere it can stay, such as Documents.

## 2. Convert your books

The first time takes a minute or two longer, because it downloads the parts it needs.

### Windows

Open the `rpg2epub-main` folder and **drag a PDF onto `convert.bat`**. You can also drag several PDFs, or a
whole folder of them. (Windows may show the name as just `convert`.)

If Windows says it "protected your PC", click **More info**, then **Run anyway**. It says this about most
small programs from the internet.

### Mac and Linux

1. Open the **Terminal** app. (On a Mac: press Command and Space, type `terminal`, press Return.)
2. Type `bash` and a space. Don't press Return yet.
3. Drag the file `convert.sh` from the `rpg2epub-main` folder into the Terminal window.
4. Type a space if there isn't one, then drag in your PDF, or a folder of PDFs.
5. Press Return.

### Where are my books?

In a folder called `epubs`, inside `rpg2epub-main`. A long book takes up to a minute. Converting a book again
replaces the earlier result.

## 3. Read them

**Kindle:** go to [amazon.com/sendtokindle](https://www.amazon.com/sendtokindle), sign in, and drop in the
files that end in `.epub`. They show up in the Kindle's library once it is on Wi-Fi. This uploads the books
to your Amazon account. To avoid that, use a USB cable and the free program
[Calibre](https://calibre-ebook.com/) ("Send to device"). Copying an EPUB onto a Kindle by hand does not work.

**Other e-readers:** most open EPUB files directly.

**On a computer:** open the file in Calibre, or in Apple Books on a Mac.

## If something goes wrong

| What you see | What to do |
|---|---|
| `Python 3.11 or newer is needed` | install Python (step 1), then try again |
| `Setup failed` | check your internet connection, then try again |
| `scanned pages, needs OCR` | the PDF is photos of pages; not supported yet |
| `not a readable PDF` | usually an unfinished download; download it again |
| `needs a password` | save a copy without the password first |

**Found a badly converted page?** [Report it here](https://github.com/arthurjohnston/rpg2epub/issues) (you
need a free GitHub account). Give the book's title, the page and what looks wrong, and paste in the book's
`.report.txt` file, which is next to the EPUB. Please **don't attach the PDF or EPUB**: they are copyrighted.

## License

rpg2epub is free software under the [GNU AGPL, version 3](LICENSE), as is PyMuPDF, which it uses to read
PDFs. The English word list has [its own license](rpg2epub/data/WORDS-LICENSE.txt). The license covers the
program, not the books you convert: those stay under their publishers' terms.

---

# For people who like the command line

    python3 -m venv .venv
    .venv/bin/pip install -e .
    .venv/bin/rpg2epub "My Book.pdf" "/path/to/a folder"

On Windows: `py -m venv .venv`, then `.venv\Scripts\pip` and `.venv\Scripts\rpg2epub`. The same options work
after `convert.sh`.

| Option | What it does |
|---|---|
| `-o FOLDER` | put the results somewhere other than `epubs` |
| `--color` | keep pictures in color (the default is grayscale) |
| `--type book`, `novel` or `handout` | use if it guessed the wrong kind of document |
| `--game NAME` | use if it guessed the wrong game; `--help` lists the names |
| `-j N` | convert N books at once; use `-j 1` if the computer runs out of memory |

If most of a book came out as pictures, try `--type book`. If a novel has odd boxes or tables, try
`--type novel`. If pictures are far too dark, you are using Ubuntu's own PyMuPDF; use the one in `.venv`.

Two PDFs with the same file name in different folders overwrite each other's result. Convert those
one at a time with different `-o` folders.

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
