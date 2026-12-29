"""Maps, forms, screens and cards: show the printed page, large enough to read."""
import collections
import re
import statistics

import pymupdf
from PIL import Image, ImageChops

from .epub import SCREEN

READABLE = 29       # height in screen pixels of type that is comfortable to read
LOOK = 0.75         # pixels per point when looking for margins and blank lines


def is_prose(page):
    """Ordinary text in one or two columns: better as text than as a picture."""
    from .layout import rows_of
    letters = sum(len(f.text) for f in page.frags)
    blanks = sum(bool(re.search(r":\s*$|_{3,}|/\s+/", f.text)) and len(f.text) < 50 for f in page.frags)
    if letters < 400 or blanks >= 6:
        return False                # 'Player: ____': a form
    rows = rows_of(page.frags)
    prose = sum(len(f.text) for f in page.frags if len(f.text) > 35)
    crowded = sum(len(r) >= 3 for r in rows)
    return prose > 0.6 * letters and crowded < 0.15 * len(rows) and page.drawings < 150


def title_of(page):
    """The largest words on the page name it."""
    names = [f for f in page.frags if re.search(r"[^\W\d_]{3}", f.text) and len(f.text) < 60]
    names = [f for f in names if re.match(r"[\W\d]*[A-Z]", f.text) and not re.search(r"(?i)www\.|http|@|\b(for|of|the|to|and|a)$", f.text)]
    if not names or max(f.size for f in names) < 1.15 * statistics.median(f.size for f in page.frags):
        return f"Page {page.number}"        # nothing stands out
    top = max(names, key=lambda f: (round(f.size), -f.y0))
    same = [f for f in names if f.style == top.style and abs(f.x0 - top.x0) < 60 and 0 <= f.y0 - top.y0 < 1.6 * top.size]
    if len({f.text for f in names if round(f.size) == round(top.size)}) > 6:
        return f"Page {page.number}"
    return " ".join(dict.fromkeys(f.text.strip() for f in same))


def one_copy(page):
    """Cards are printed three to a page, all alike. The rect of the first, or None."""
    places = collections.defaultdict(list)
    for f in page.frags:
        if len(f.text) > 3:
            places[f.text].append(f)
    repeated = [sorted(v, key=lambda f: f.x0) for v in places.values() if len(v) == 3]
    if len(repeated) < 8 or 3 * len(repeated) < 0.75 * sum(map(len, places.values())):
        return None
    steps = [v[1].x0 - v[0].x0 for v in repeated] + [v[2].x0 - v[1].x0 for v in repeated]
    step = statistics.median(steps)
    if step < 60 or sum(abs(s - step) < 4 for s in steps) < 0.8 * len(steps):
        return None
    left = min(v[0].x0 for v in repeated)
    right = max(v[0].x1 for v in repeated)
    return pymupdf.Rect(left - 5, 0, min(right + 4, left + step - 2), page.h)


def pieces(doc, page):
    """[(rect, turn)]: parts of the page, each filling the screen."""
    p = doc[page.number - 1]
    area = one_copy(page) or pymupdf.Rect(p.rect)
    pix = p.get_pixmap(matrix=pymupdf.Matrix(LOOK, LOOK), clip=area, colorspace=pymupdf.csGRAY, alpha=False)
    pic = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    ink = ImageChops.difference(pic, Image.new("L", pic.size, pic.getpixel((0, 0)))).point(lambda v: 255 if v > 24 else 0)
    box = ink.getbbox()
    if box:
        area = pymupdf.Rect(area.x0 + box[0] / LOOK - 4, area.y0 + box[1] / LOOK - 4,
                            area.x0 + box[2] / LOOK + 4, area.y0 + box[3] / LOOK + 4) & p.rect
        pic = pic.crop(box)
    frags = [f for f in page.frags if area.x0 <= f.cx <= area.x1 and area.y0 <= f.cy <= area.y1]
    wide = area.width > area.height
    short, long_ = sorted((area.width, area.height))
    scale = min(SCREEN[0] / short, SCREEN[1] / long_)
    words = sum(len(f.words) for f in frags)
    if words < 60 or statistics.median(f.size for f in frags) * scale >= READABLE:
        return [(area, wide)]
    # Cut near the middle, along the line which crosses the fewest letters and boxes.
    line = (lambda k: pic.crop((k, 0, k + 1, pic.height))) if wide else (lambda k: pic.crop((0, k, pic.width, k + 1)))
    size = pic.width if wide else pic.height
    def noise(k):
        v = line(k).tobytes()
        return (sum(abs(a - b) > 40 for a, b in zip(v, v[1:])), abs(k - size / 2))
    cut = min(range(int(0.35 * size), int(0.65 * size)), key=noise) / size
    if wide:
        x = area.x0 + cut * area.width
        halves = [pymupdf.Rect(area.x0, area.y0, x + 3, area.y1), pymupdf.Rect(x - 3, area.y0, area.x1, area.y1)]
    else:
        y = area.y0 + cut * area.height
        halves = [pymupdf.Rect(area.x0, area.y0, area.x1, y + 3), pymupdf.Rect(area.x0, y - 3, area.x1, area.y1)]
    return [(h, h.width > 1.1 * h.height) for h in halves]
