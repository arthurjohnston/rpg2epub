"""Convert one PDF file."""
import collections
import os
import re
import time
import traceback

import pymupdf

from .epub import Images, write_epub
from . import kinds
from .extract import Book, classify
from .games import Facts, pick
from .layout import Layout

JUNK_TITLE = re.compile(r"(\.(doc|docx|pub|tmp|indd|qxd|pdf|rtf)$)|^microsoft word|^untitled|^acr\d", re.I)


def book_title(doc, path):
    title = (doc.metadata.get("title") or "").strip()
    name = os.path.splitext(os.path.basename(path))[0]
    if len(title) < 4 or JUNK_TITLE.search(title):
        title = name
    return re.sub(r"[\x00-\x1f\ufffd]", "", title)


def convert(job):
    path, out, color, kind, game_name = job
    began = time.time()
    try:
        with open(path, "rb") as fh:
            if b"%PDF" not in fh.read(1024):
                return "skipped", path, "not a readable PDF (unfinished download?)"
        doc = pymupdf.open(path, filetype="pdf")
        if doc.needs_pass:
            return "skipped", path, "needs a password"
        source = classify(doc)
        if source != "text":
            return "skipped", path, "scanned pages, needs OCR" if source == "scan" else "no text or images"
        book = Book(doc)
        name = os.path.splitext(os.path.basename(path))[0]
        title = book_title(doc, path)
        text = "\n".join(f.text for p in book.pages for f in p.frags)
        game = pick(Facts(name, title, book.fonts, text), game_name)
        sizes = kinds.measure(book)
        chosen = kind or kinds.kind_of(sizes)
        items = Layout(book, game, chosen).build()
        target = os.path.join(out, name + ".epub")
        author = re.sub(r"[\x00-\x1f\ufffd]", "", (doc.metadata.get("author") or "").strip())
        info = write_epub(target, items, Images(doc, color), title, author, game.label)
        tally = collections.Counter(it["kind"] for it in items)
        with open(os.path.join(out, name + ".report.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"{os.path.basename(path)}\npages {len(doc)}, links {info['links']}, images {info['images']}\n")
            fh.write(f"type: {chosen}" + (" (chosen by you)" if kind else "") + " - measured "
                     + ", ".join(f"{k} {v}" for k, v in sizes.items()) + "\n")
            fh.write(f"game: {game.label or game.name}" + (f" ({'; '.join(game.evidence)})" if game.evidence else "") + "\n")
            fh.write("items: " + ", ".join(f"{k} {v}" for k, v in sorted(tally.items())) + "\n")
            fh.write(f"boxes kept in place: {book.inline_boxes}\n\n" + "\n".join(book.log) + "\n")
        return "done", path, (f"{chosen}, {game.label or game.name}, {len(doc)} pages, {info['chapters']} chapters, {info['links']} links, "
                              f"{info['images']} images, {time.time() - began:.0f}s")
    except Exception as exc:
        return "failed", path, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
