"""What sort of document is this: 'novel', 'handout' or 'book'?

Novels are plain prose from edge to edge. Handouts are maps, forms, screens and
cards that only make sense as they were printed. Everything else is a book.
"""
import collections
import re

KINDS = ("book", "novel", "handout")
LETTER = 612 * 792


def measure(book):
    """Numbers the choice rests on; they are printed in the report."""
    from .layout import rows_of
    words, full, prose, single = [], 0, 0, 0
    for p in book.pages:
        letters = sum(len(f.text) for f in p.frags)
        words.append(sum(len(f.words) for f in p.frags) * LETTER / (p.w * p.h))
        if letters < 200:
            continue
        full += 1
        rows = rows_of(p.frags)
        prose += sum(len(f.text) for f in p.frags if len(f.text) > 35) > 0.6 * letters
        single += len(p.frags) < 1.15 * len(rows)
    return dict(pages=len(book.pages), words=round(sorted(words)[len(words) // 2]),
                prose=round(prose / max(1, full), 2), single=round(single / max(1, full), 2))


def kind_of(m):
    if m["pages"] >= 40 and m["single"] >= 0.9 and m["prose"] >= 0.9:
        return "novel"
    # From 24 pages on, art between columns of text is a magazine, not a set of handouts.
    if m["pages"] <= 45 and m["words"] < (300 if m["pages"] < 24 else 200):
        return "handout"            # maps, forms and cards: little running text
    if m["pages"] <= 12 and m["prose"] <= 0.2:
        return "handout"            # reference sheets: nothing but tables
    return "book"


# ---------------------------------------------------------------- novels

UNITS = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen " \
        "seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty".split()
ROMAN = re.compile(r"(x{0,4})(ix|iv|v?i{0,3})", re.I)


def chapter_number(text):
    """3 for '3', 'THREE', 'III', 'Chapter 3'...; None for anything else."""
    t = re.sub(r"(?i)^chapter\s+", "", text.strip(" .:-–—*")).strip()
    if re.fullmatch(r"\d{1,2}", t):
        return int(t)
    low = t.lower()
    if t[:1].isupper():
        if low in UNITS:
            return UNITS.index(low) + 1
        parts = re.split(r"[\s-]+", low)
        if parts[0] in TENS and (len(parts) == 1 or len(parts) == 2 and parts[1] in UNITS[:9]):
            return 20 + 10 * TENS.index(parts[0]) + (UNITS.index(parts[1]) + 1 if len(parts) == 2 else 0)
    if t.isupper() and ROMAN.fullmatch(t):
        tens, ones = ROMAN.fullmatch(t).groups()
        return 10 * len(tens) + {"IX": 9, "IV": 4}.get(ones.upper(), 5 * ("V" in ones.upper()) + ones.upper().count("I"))
    return None


def chapter_chain(marks):
    """marks: [(line, number)]. The longest run which counts upward.

    Lone numbers are also scores, dates and stray page numbers. Real chapters
    count 1, 2, 3 ... through the whole book; one lost to a bad scan is allowed.
    """
    best = {}
    for k, (_, n) in enumerate(marks):
        before = [j for j in range(k) if 1 <= n - marks[j][1] <= 2]
        j = max(before, key=lambda j: (best[j][0] - (n - marks[j][1] - 1) * 0.5, j), default=None)
        best[k] = (1, None) if j is None else (best[j][0] + 1 - (n - marks[j][1] - 1) * 0.5, j)
    if not best:
        return []
    k = max(best, key=lambda k: best[k][0])
    first = marks[0][0] if marks[0][1] == 1 else None
    chain = []
    while k is not None:
        chain.append(marks[k][0])
        k = best[k][1]
    if len(chain) < 3:
        return []
    # A bad scan may have lost several early numbers, but not chapter 1.
    return ([first] if first is not None and first < chain[-1] else []) + chain[::-1]


def title_case(text):
    text = re.sub(r"(?<=[A-Z])1(?=[A-Z])", "I", text)       # a common misreading in scans
    words = [w[:1] + w[1:].lower() for w in text.split()]
    return " ".join(w.lower() if k and w in ("A", "An", "The", "Of", "In", "To", "And", "Or", "On", "At", "For") else w
                    for k, w in enumerate(words))


def novel_headings(lines):
    """lines: [(text, page)] of the whole novel. Returns {line: (heading, lines used, byline)}."""
    texts = [t.strip() for t, _ in lines]
    out = {}
    stories = 0
    for k, t in enumerate(texts):
        # 'Prologue', alone on its line. The printed contents list has them with page numbers.
        if re.fullmatch(r"(?i)(prologue|epilogue|acknowledge?ments?|foreword|introduction|afterword|glossary)", t) and t[:1].isupper() \
                or re.match(r"(GLOSSARY|CONTRIBUTORS|TIMELINE|ABOUT THE AUTHOR)\b", t) and t.isupper():
            out[k] = (title_case(t), 1, None)
        # Story collections: TITLE, then 'by Author'.
        elif re.match(r"^by [A-Z][\w.]+( [A-Z][\w.’']+){1,3}( and .*)?$", t):
            top = k
            while top and k - top < 3 and texts[top - 1].isupper() and len(texts[top - 1]) < 60 \
                    and not re.search(r"\d$|[:;]", texts[top - 1]):
                top -= 1
            if top < k:
                out[top] = (title_case(" ".join(texts[top:k])), k - top + 1, t)
                stories += 1
    if stories < 3:                 # otherwise the lone numbers are not chapters
        marks = [(k, chapter_number(t)) for k, t in enumerate(texts) if len(t) < 24 and chapter_number(t)]
        for k in chapter_chain(marks):
            t = texts[k]
            out[k] = (t if re.match(r"(?i)chapter", t) else f"Chapter {t.title() if t.isalpha() and len(t) > 2 else t}", 1, None)
    return out


def running_titles(lines):
    """Lines like 'A PLAGUE OF DEMONS   15' or '16   Tom Dowd' caught in the text."""
    near = lambda n, page: abs(int(n) - page) <= 0.1 * page + 12
    names, found = collections.Counter(), {}
    for k, (t, page) in enumerate(lines):
        m = re.match(r"^(\d{1,3})\s+([A-Z].{2,40})$", t.strip()) or re.match(r"^([A-Z].{2,40}?)\s+(\d{1,3})$", t.strip())
        if m:
            number, name = sorted(m.groups(), key=lambda g: not g.isdigit())
            if near(number, page):
                found[k] = name
                names[name] += 1
    out = {k for k, name in found.items() if names[name] >= 3 or name.isupper()}
    common = {name for name, n in names.items() if n >= 3}
    for k, (t, page) in enumerate(lines):
        if t.strip() in common:     # its number stands on a line of its own
            out.add(k)
        beside = [lines[j][0].strip() for j in (k - 1, k + 1) if 0 <= j < len(lines)]
        if re.fullmatch(r"\d{1,3}", t.strip()) and near(t, page) and common & set(beside):
            out.add(k)
    return out
