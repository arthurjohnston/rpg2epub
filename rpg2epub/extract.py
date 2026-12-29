"""Read a PDF into positioned fragments, boxes and images; drop decoration."""
import collections
import re
import statistics

import pymupdf

from .textfix import BULLETS, UNKNOWN, UNKNOWNS, clean_char, decode_ligatures, is_word, join_initial, runs_text

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

FLAGS = (pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE
         | pymupdf.TEXT_MEDIABOX_CLIP)


class Frag:
    """A piece of one printed line, with no large gap inside it."""
    __slots__ = ("x0", "y0", "x1", "y1", "runs", "words", "font", "size", "bold", "lead", "block")

    def __init__(self, chars):
        # chars: (char, x0, y0, x1, y1, font, size, bold, italic)
        self.x0 = min(c[1] for c in chars)
        self.x1 = max(c[3] for c in chars)
        ink = [c for c in chars if c[0] != " "] or chars
        weight = collections.Counter()
        for c in ink:
            weight[(c[5], c[6], c[7])] += 1
        self.font, self.size, self.bold = weight.most_common(1)[0][0]
        same = [c for c in ink if c[6] == self.size] or ink
        self.y0 = min(c[2] for c in same)
        self.y1 = max(c[4] for c in same)
        self.lead = 0
        self.block = 0
        runs, words = [], []
        for c in chars:
            if runs and runs[-1][1:] == (c[7], c[8]):
                runs[-1] = (runs[-1][0] + c[0], c[7], c[8])
            else:
                runs.append((c[0], c[7], c[8]))
            if c[0] == " ":
                words.append(None)
            elif words and words[-1]:
                w = words[-1]
                words[-1] = (w[0], c[3], w[2] + c[0])
            else:
                words.append((c[1], c[3], c[0]))
        self.runs = runs
        self.words = [w for w in words if w]

    @property
    def text(self):
        return runs_text(self.runs)

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    @property
    def style(self):
        return (self.font, round(self.size))


class Page:
    def __init__(self, number, rect):
        self.number = number            # 1-based
        self.w, self.h = rect.width, rect.height
        self.frags = []
        self.boxes = []                 # rects
        self.images = []                # dicts: rect, xref, area, simple
        self.drawings = 0
        self.rules = []                 # heights of ruled lines
        self.chars = 0
        self.raw_images = []
        self.numbers = []               # lone numbers dropped from the edges


def family(font):
    return re.sub(r"^[A-Z]{6}\+", "", font)


def raw_page(page):
    """The page's characters. One the PDF gives no meaning for becomes a private
    character made from its glyph number, so that it can be worked out later."""
    raw = page.get_text("rawdict", flags=FLAGS)
    chars = [c for b in raw["blocks"] for l in b.get("lines", ()) for s in l["spans"] for c in s["chars"]]
    if any(c["c"] == "\ufffd" for c in chars):
        other = page.get_text("rawdict", flags=FLAGS | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE)
        named = [c for b in other["blocks"] for l in b.get("lines", ()) for s in l["spans"] for c in s["chars"]]
        if len(named) == len(chars):
            for c, n in zip(chars, named):
                if c["c"] == "\ufffd" and ord(n["c"]) < 0xFFF0:
                    c["c"] = chr(UNKNOWN + ord(n["c"]))
    return raw


def tight(a, b, size):
    """Is letter b printed right against letter a, whatever is stored between them?"""
    return a["c"].isalpha() and b["c"].isalpha() and -0.3 * size < b["bbox"][0] - a["bbox"][2] < 0.06 * size


def survey(doc):
    """Reads the fonts before the pages: (what unknown characters mean, fonts with stray spaces)."""
    found = collections.defaultdict(set)
    spaces, stray, vocab = collections.Counter(), collections.Counter(), set()
    for page in doc:
        for block in raw_page(page)["blocks"]:
            for line in block.get("lines", ()):
                for span in line["spans"]:
                    font, chars = family(span["font"]), span["chars"]
                    letters = "".join(c["c"] for c in chars)
                    vocab.update(w for w in letters.split() if w.isalpha())
                    for word in re.findall(rf"[A-Za-z{UNKNOWNS}]+", letters):
                        for code in set(re.findall(f"[{UNKNOWNS}]", word)):
                            if re.search("[A-Za-z]", word):
                                found[font, code].add(word)
                    for a, gap, b in zip(chars, chars[1:], chars[2:]):
                        if gap["c"] == " " and a["c"].isalpha() and b["c"].isalpha():
                            spaces[font] += 1
                            stray[font] += tight(a, b, span["size"])
    # Where many spaces look like this, the letter widths are wrong and the spaces are real.
    return decode_ligatures(found), {f for f, n in stray.items() if 0 < n < 0.15 * spaces[f]}, vocab


def read_frags(page, codes, stray, vocab=frozenset()):
    seen = collections.defaultdict(list)    # glyphs of earlier lines
    frags = []
    raw = raw_page(page)
    for number, block in enumerate(raw["blocks"]):
        for line in block.get("lines", ()):
            if line["dir"][0] < 0.95:
                continue        # sideways chapter tabs, map labels
            chars, fresh = [], []
            lead = 0
            for span in line["spans"]:
                font = family(span["font"])
                low = font.lower()
                bold = bool(span["flags"] & 16) or bool(re.search(r"bold|black|heavy|-bd|extrab", low))
                ital = bool(span["flags"] & 2) or bool(re.search(r"ital|obli|-it$", low))
                size = round(span["size"], 1)
                for c in span["chars"]:
                    t = codes.get((font, c["c"])) or clean_char(c["c"], font)
                    if not t:
                        continue
                    x0, y0, x1, y1 = c["bbox"]
                    if t != " ":
                        # Shadow effects draw the same glyph twice.
                        # (Never compare loosely within a line: "ll" is narrow.)
                        gx, gy = int(x0 // 2), int(y0 // 2)
                        if any(abs(x0 - a) < 1.5 and abs(y0 - b) < 1.5
                               for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                               for a, b in seen.get((t, gx + dx, gy + dy), ())):
                            continue
                        if chars and chars[-1][0] == t and abs(chars[-1][1] - x0) < 0.4:
                            continue
                        fresh.append((t, gx, gy, x0, y0))
                    elif not chars:
                        lead += 1
                        continue
                    chars.append((t, x0, y0, x1, y1, font, size, bold, ital))
            for t, gx, gy, x0, y0 in fresh:
                seen[(t, gx, gy)].append((x0, y0))
            while chars and chars[-1][0] == " ":
                chars.pop()
            chars = close_words(chars, stray, vocab)
            parts = split_gaps(chars, lead)
            for f in parts:
                f.block = number
            frags.extend(parts)
    return merge_adjacent(frags)


def close_words(chars, stray, vocab=frozenset()):
    """Take out spaces which have no width on the page: "gr eyish" -> "greyish"."""
    spaces = [k for k in range(1, len(chars) - 1) if chars[k][0] == " "]
    thin = [k for k in spaces if chars[k][5] in stray and chars[k - 1][0].isalpha() and chars[k + 1][0].isalpha()
            and -0.3 * chars[k][6] < chars[k + 1][1] - chars[k - 1][3] < 0.06 * chars[k][6]]
    if not thin or len(thin) > 1 and len(thin) > 0.4 * len(spaces):
        return chars                    # wrong letter widths, not stray spaces
    text = "".join(c[0] if len(c[0]) == 1 else "\0" for c in chars)
    gone = set()
    for k in thin:
        left = re.search(r"[^\W\d_]*$", text[:k]).group()
        right = re.match(r"[^\W\d_]*", text[k + 1:]).group()
        if left.endswith("T") or left.endswith("f") and not right.startswith("f"):
            continue                    # a damaged "Th" or "ft": Fixer.ligatures knows better
        # Two real words stay apart, unless the book uses the joined one elsewhere.
        if not is_word(left + right) and left + right not in vocab and any(len(w) > 1 and is_word(w) for w in (left, right)):
            continue
        gone.add(k)
    return [c for k, c in enumerate(chars) if k not in gone]


def split_gaps(chars, lead):
    """Split a line where the ink has a table-sized gap."""
    out, cur, prev = [], [], None
    for c in chars:
        if c[0] != " " and prev is not None:
            gap = c[1] - prev[3]
            body = "".join(x[0] for x in cur).strip()
            marker = len(body) <= 3 and (body in BULLETS or body.strip(">•-–") == "" or re.fullmatch(r"\w{1,2}[.)]", body))
            # Loosely justified prose has wide spaces too.
            word = re.search(r"\S+$", body)
            prose = word and word.group(0).rstrip(",;").islower() and c[0].islower() and gap < 4 * c[6]
            if gap > max(1.3 * c[6], 9) and not marker and not prose:
                out.append(cur)
                cur = []
        if c[0] != " ":
            prev = c
        cur.append(c)
    if cur:
        out.append(cur)
    res = []
    for part in out:
        while part and part[-1][0] == " ":
            part.pop()
        while part and part[0][0] == " ":
            part.pop(0)
        if part:
            res.append(Frag(part))
    if res:
        res[0].lead = lead
    return res


def merge_adjacent(frags):
    """Join pieces of one line which the PDF stores separately."""
    frags.sort(key=lambda f: (round(f.cy), f.x0))
    out = []
    for f in frags:
        for g in reversed(out[-8:]):
            overlap = min(f.y1, g.y1) - max(f.y0, g.y0)
            gap = f.x0 - g.x1
            loose = f.block == g.block and f.text[:1].islower() and re.search(r"\b[a-z]+,?$", g.text)
            limit = 3 if loose or g.text.strip() == "•" else 1.3 if g.text.strip() and g.text.strip() in BULLETS + ">" else 0.45
            if (overlap > 0.6 * min(f.y1 - f.y0, g.y1 - g.y0)
                    and -1 <= gap < limit * max(f.size, g.size)
                    and max(f.size, g.size) < 1.6 * min(f.size, g.size)):
                space = [(" ", g.bold, False)] if gap > 0.12 * f.size else []
                g.runs = g.runs + space + f.runs
                g.words = g.words + f.words
                g.x1, g.y0, g.y1 = f.x1, min(f.y0, g.y0), max(f.y1, g.y1)
                if len(f.text) > len(g.text) / 2:
                    g.font, g.size, g.bold = f.font, f.size, f.bold
                break
        else:
            # Shadow text drawn with a larger offset.
            twin = any(g.text == f.text and abs(g.x0 - f.x0) < 4 and abs(g.y0 - f.y0) < 4 for g in out[-12:])
            if not twin:
                out.append(f)
    return out


def page_rows(frags):
    rows = []
    for f in sorted(frags, key=lambda f: (f.cy, f.x0)):
        if rows and abs(f.cy - rows[-1][0].cy) < 0.35 * f.size:
            rows[-1].append(f)
        else:
            rows.append([f])
    for r in rows:
        r.sort(key=lambda f: f.x0)
    return rows


def drop_caps(frags, body_size):
    # The large number of a step: "1 PCs have six abilities ..."
    for cap in [f for f in frags if re.fullmatch(r"\d", f.text) and f.size > 1.6 * body_size]:
        near = [f for f in frags if f is not cap and 0 <= f.x0 - cap.x1 + 4 < 20 and abs(f.cy - cap.cy) < 0.8 * cap.size
                and f.size < 1.3 * body_size and len(f.text) > 20]
        if len(near) >= 2:
            first = min(near, key=lambda f: f.y0)
            first.runs = [(cap.text + ". ", True, False)] + first.runs
            frags.remove(cap)
    for cap in [f for f in frags if len(f.text) == 1 and f.text.isalpha() and f.size > 2 * body_size]:
        near = [f for f in frags if f is not cap and 0 <= f.x0 - cap.x1 + 4 < 30 and abs(f.y0 - cap.y0) < cap.size]
        if near:
            first = min(near, key=lambda f: f.y0)
            gap = "" if first.text[:1].islower() or first.text[:1] in "’'" else " "
            t, b, i = first.runs[0]
            first.runs = [(join_initial(cap.text + gap + t), b, i)] + first.runs[1:]
            frags.remove(cap)
    return frags


def read_page(doc, index, codes, stray, vocab):
    p = doc[index]
    page = Page(index + 1, p.rect)
    page.frags = read_frags(p, codes, stray, vocab)
    page.chars = sum(len(f.text) for f in page.frags)
    area = page.w * page.h
    bounds = p.rect
    for info in p.get_image_info(xrefs=True):
        r = pymupdf.Rect(info["bbox"]) & bounds
        if r.is_empty:
            continue
        m = info["transform"]
        upright = abs(m[1]) < 1 and abs(m[2]) < 1 and m[0] > 0 and m[3] > 0
        full = pymupdf.Rect(info["bbox"])
        cropped = r.width * r.height < 0.8 * full.width * full.height
        key = info["xref"] or (info["width"], info["height"], tuple(round(v / 4) for v in r))
        page.raw_images.append(dict(rect=r, xref=info["xref"], key=key, area=r.width * r.height / area,
                                    simple=upright and not cropped))
    fills = []
    drawings = p.get_cdrawings()
    page.drawings = len(drawings)
    lines = [pymupdf.Rect(d["rect"]) for d in drawings]
    page.rules = sorted({round(r.y0) for r in lines if r.height < 2 and r.width > 25})
    for d in drawings:
        fill = d.get("fill")
        if not fill or min(fill) > 0.985:
            continue
        r = pymupdf.Rect(d["rect"]) & bounds
        if r.is_empty or r.width < 90 or r.height < 12:
            continue
        if r.width * r.height < 0.7 * area:
            fills.append(r)
    page.fills = fills
    return page


def overlap(a, b):
    r = a & b
    if r.is_empty:
        return 0
    return r.width * r.height / max(1, min(a.width * a.height, b.width * b.height))


def merge_rects(rects, gap=0, stack=False):
    rects = [pymupdf.Rect(r) for r in rects]
    changed = True
    while changed:
        changed = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                a, b = rects[i], rects[j]
                hit = overlap(a, b) > (0.3 if stack else 0)
                if not hit and stack:
                    side = min(a.x1, b.x1) - max(a.x0, b.x0)
                    dist = max(a.y0, b.y0) - min(a.y1, b.y1)
                    hit = side > 0.6 * min(a.width, b.width) and dist < gap
                elif not hit:
                    hit = not ((a + (-gap, -gap, gap, gap)) & b).is_empty
                if hit:
                    rects[i] = a | b
                    del rects[j]
                    changed = True
                    break
            if changed:
                break
    return rects


def inside(f, r):
    return r.x0 - 2 <= f.cx <= r.x1 + 2 and r.y0 - 2 <= f.cy <= r.y1 + 2


class Book:
    def __init__(self, doc):
        self.doc = doc
        self.log = []
        codes, stray, vocab = survey(doc)
        if codes:
            self.log.append("letters decoded: " + ", ".join(sorted({f"{v} in {font}" for (font, _), v in codes.items()})))
        self.pages = [read_page(doc, i, codes, stray, vocab) for i in range(len(doc))]
        self.landscape = sum(p.w > 1.25 * p.h for p in self.pages) > 0.5 * len(self.pages)
        self.find_body_style()
        self.remove_furniture()
        for p in self.pages:
            drop_caps(p.frags, self.body_size)
        self.find_images_and_boxes()

    def note(self, page, message):
        self.log.append(f"p{page.number}: {message}")

    def find_body_style(self):
        styles = collections.Counter()
        for p in self.pages:
            for f in p.frags:
                styles[f.style] += len(f.text)
        total = max(1, sum(styles.values()))
        self.share = collections.Counter({s: n / total for s, n in styles.items()})
        (self.body_font, size), _ = styles.most_common(1)[0] if styles else (("", 10), 0)
        sizes = [f.size for p in self.pages for f in p.frags if f.style == (self.body_font, size)]
        self.body_size = statistics.median(sizes) if sizes else 10
        self.fonts = collections.Counter()
        for (font, _), count in styles.items():
            self.fonts[font] += count

    def is_body(self, f):
        return f.font == self.body_font and abs(f.size - self.body_size) < 0.8

    def remove_furniture(self):
        """Page numbers, running titles and anything else that repeats."""
        n = len(self.pages)
        tops, bottoms = [], []
        for p in self.pages:
            ys = [f for f in p.frags if self.is_body(f) and len(f.text) > 15]
            if len(ys) > 8:
                tops.append(min(f.y0 for f in ys) / p.h)
                bottoms.append(max(f.y1 for f in ys) / p.h)
        if not tops:
            return
        q = lambda v, k: sorted(v)[int(k * (len(v) - 1))]
        top, bottom = q(tops, 0.1), q(bottoms, 0.9)
        norm = lambda t: re.sub(r"\W+", " ", re.sub(r"\d+", "#", t)).strip().lower()
        sign, texts, anywhere = collections.Counter(), collections.Counter(), collections.Counter()
        running = re.compile(r"^(?:\d+\s+)?([A-Z][A-Z'’.,:! -]{4,}?)(?:\s+\d+)?$")
        for p in self.pages:
            s1, s2, s3 = set(), set(), set()
            for f in p.frags:
                s1.add((f.font, round(f.size), round(f.y0 / 4)))
                s2.add((norm(f.text), round(f.y0 / 8)))
            for row in page_rows(p.frags):
                line = "  ".join(f.text for f in row)
                m = running.match(line)
                if m and re.search(r"\d", line):
                    s3.add(m.group(1).strip())
            sign.update(s1), texts.update(s2), anywhere.update(s3)
        # Printed page number = PDF page + a constant, wherever it is placed.
        shifts = collections.Counter()
        for p in self.pages:
            shifts.update({int(f.text) - p.number for f in p.frags if re.fullmatch(r"\d{1,3}", f.text)})
        shift, hits = shifts.most_common(1)[0] if shifts else (0, 0)
        if hits < max(4, 0.3 * n):
            shift = None
        # A large "Chapter 3" that is printed once is a heading, though it looks like the others.
        exact = collections.Counter(t for p in self.pages for t in {f.text.strip().lower() for f in p.frags})
        for p in self.pages:
            doomed, footers = set(), set()
            titles = {id(f) for f in p.frags if f.size >= 1.4 * self.body_size and exact[f.text.strip().lower()] <= 2
                      and re.fullmatch(r"(?i)(chapter|part|act|scene|book|section|appendix)\s+(\d{1,2}|[ivx]+|[a-z])", f.text.strip())}
            rows = page_rows(p.frags)
            for row in rows:
                line = "  ".join(f.text for f in row)
                far = row[0].y0 > 0.93 * p.h or row[0].y1 < 0.07 * p.h
                if far and shift is not None and len(line) < 110 and any(f.text == str(p.number + shift) for f in row):
                    footers.update(id(f) for f in row)
                m = running.match(line)
                if m and re.search(r"\d", line) and anywhere[m.group(1).strip()] >= 3:
                    doomed.update(id(f) for f in row)
            body = [g for g in p.frags if self.is_body(g) and len(g.text) > 15]
            x_min, x_max = min((g.x0 for g in body), default=0), max((g.x1 for g in body), default=0)
            for f in p.frags:
                out = f.y1 < top * p.h + 2 or f.y0 > bottom * p.h - 2
                edge = f.y1 < 0.13 * p.h or f.y0 > 0.87 * p.h
                t = norm(f.text)
                beside = body and (f.x1 < x_min or f.x0 > x_max)
                same_text = texts[(t, round(f.y0 / 8))]
                drop = (
                    not re.search(r"\w", f.text) and out
                    or (out or edge) and re.fullmatch(r"(?i)(page\s*)?\d{1,3}", f.text.strip())
                    or shift is not None and (out or edge or beside) and f.text == str(p.number + shift)
                    or edge and sign[(f.font, round(f.size), round(f.y0 / 4))] >= max(6, 0.25 * n) and f.size < 1.6 * self.body_size
                    and self.share[f.style] < 0.03
                    or edge and same_text >= max(3, min(5, 0.05 * n))
                    or out and f.size < 1.6 * self.body_size
                    and sign[(f.font, round(f.size), round(f.y0 / 4))] >= max(3, 0.08 * n)
                )
                if drop:
                    doomed.add(id(f))
                if shift is not None and (out or beside) and f.text == str(p.number + shift):
                    footers.add(id(f))
            for row in rows:        # a table row stays whole
                gone = sum(id(f) in doomed for f in row)
                if len(row) >= 3 and gone < len(row):
                    doomed -= {id(f) for f in row}
            doomed = (doomed | footers) - titles
            p.numbers = [f for f in p.frags if id(f) in doomed and re.fullmatch(r"\d{1,2}", f.text.strip())
                         and (shift is None or f.text.strip() != str(p.number + shift))]
            p.frags = [f for f in p.frags if id(f) not in doomed]

    def find_images_and_boxes(self):
        n = len(self.pages)
        uses = collections.Counter()
        for p in self.pages:
            uses.update({i["key"] for i in p.raw_images})
        limit = 3 if n > 12 else max(3, n // 2)
        boxed_body = total = 0
        for p in self.pages:
            p.boxes = self.boxes_on(p, p.fills)
            art = [i for i in p.raw_images
                   if uses[i["key"]] < limit and i["area"] > 0.004
                   and min(i["rect"].width, i["rect"].height) > 14]
            groups = merge_rects([i["rect"] for i in art], gap=1)
            for g in groups:
                area = g.width * g.height / (p.w * p.h)
                members = [i for i in art if overlap(i["rect"], g) > 0.5]
                if area < 0.015 or min(g.width, g.height) < 28 or not members:
                    continue
                words = [f for f in p.frags if inside(f, g)]
                ink = sum((f.x1 - f.x0) * (f.y1 - f.y0) for f in words) / (g.width * g.height)
                if any(overlap(b, g) > 0.7 and b.width * b.height > 0.7 * g.width * g.height for b in p.boxes):
                    continue            # shading behind a box
                prose = sum(len(f.text) > 28 for f in words)
                if len(words) >= 4 and (ink > 0.25 or prose >= 6 and ink > 0.12):
                    # A panel drawn behind text, not art.
                    if area < 0.7 and sum(len(f.text) for f in words) < 0.85 * p.chars:
                        p.boxes.append(g)
                    continue
                best = max(members, key=lambda i: i["area"])
                alone = best["xref"] and best["simple"] and best["area"] > 0.8 * area
                if not alone and best["xref"] and best["simple"] and best["area"] > 0.3 * area \
                        and sum(self.is_body(f) for f in words) >= 3:
                    g, area, alone = best["rect"], best["area"], True      # keep the text out of it
                    words = [f for f in words if inside(f, g)]
                p.images.append(dict(rect=g, area=area, xref=best["xref"] if alone else 0, words=words))
            p.boxes = merge_rects(p.boxes, gap=6, stack=True)
            for f in p.frags:
                total += len(f.text)
                if self.is_body(f) and any(inside(f, b) for b in p.boxes):
                    boxed_body += len(f.text)
        # Some games print their main rules in coloured panels: not sidebars.
        self.inline_boxes = boxed_body > 0.25 * max(1, total)

    def boxes_on(self, p, fills):
        out = []
        for r in merge_rects(fills, gap=6, stack=True):
            words = [f for f in p.frags if inside(f, r)]
            chars = sum(len(f.text) for f in words)
            if len(words) >= 2 and chars >= 20 and chars < 0.85 * max(1, p.chars):
                out.append(r)
            elif len(words) >= 2 and chars >= 0.85 * p.chars and p.chars and not any(self.is_body(f) for f in words):
                out.append(r)
        return out


def classify(doc):
    """'text', 'scan' or 'empty', judged from every page."""
    text = image = 0
    for p in doc:
        if len(p.get_text("text", flags=pymupdf.TEXT_MEDIABOX_CLIP).strip()) > 200:
            text += 1
        elif p.get_images():
            image += 1
    if text == 0 and image == 0:
        return "empty"
    return "text" if text >= image else "scan"
