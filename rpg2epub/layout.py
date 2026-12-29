"""Turn positioned fragments into an ordered list of reading items.

Items are dicts with a "kind":
  h      level, runs, page      heading
  p      runs                   paragraph
  li     runs                   bullet
  talk   runs                   in-character comment (shadowtalk)
  sig    runs                   its signature
  table  rows (cells are runs)
  box    items                  sidebar
  img    image index, big
"""
import collections
import copy
import re
import statistics

import pymupdf

from . import handout, kinds, textfix
from .extract import inside
from .textfix import BREAK, BULLETS, append_line, finish_runs, runs_text

# ---------------------------------------------------------------- columns

def rows_of(frags):
    rows = []
    for f in sorted(frags, key=lambda f: (f.cy, f.x0)):
        if rows:
            r = rows[-1]
            ref = r[0]
            if min(f.y1, ref.y1) - max(f.y0, ref.y0) > 0.55 * min(f.y1 - f.y0, ref.y1 - ref.y0):
                r.append(f)
                continue
        rows.append([f])
    for r in rows:
        r.sort(key=lambda f: f.x0)
    return rows


def find_gutter(frags, least=150):
    """x of the best vertical gap with text on both sides, or None."""
    x0, x1 = min(f.x0 for f in frags), max(f.x1 for f in frags)
    width = x1 - x0
    if width < least or len(frags) < 6:
        return None
    best = None
    total = sum(f.y1 - f.y0 for f in frags)
    x = x0 + 0.2 * width
    while x < x0 + 0.8 * width:
        cross = [f for f in frags if f.x0 < x - 3 and f.x1 > x + 3]
        weight = sum(f.y1 - f.y0 for f in cross) / total
        if weight < 0.3:
            rest = [f for f in frags if not (f.x0 < x - 3 and f.x1 > x + 3)]
            left = [f for f in rest if f.cx < x]
            right = [f for f in rest if f.cx >= x]
            if len(left) >= 3 and len(right) >= 3:
                # Prefer clean, central gaps with real text either side.
                side = min(sum(f.x1 - f.x0 for f in left), sum(f.x1 - f.x0 for f in right))
                # Typical width, counted by ink: one stat block does not make a column a table.
                cell = min(sum((f.x1 - f.x0) ** 2 for f in part) / max(1, sum(f.x1 - f.x0 for f in part)) for part in (left, right))
                if cell < 0.12 * width:
                    x += 2
                    continue        # that is a table, not two columns
                score = (round(weight, 2) * 4 + abs(x - (x0 + width / 2)) / width - side / (total / 10 * width))
                if best is None or score < best[0]:
                    best = (score, x)
        x += 2
    return best[1] if best else None


def prose_columns(rows):
    """Three columns of running text side by side: long pieces, many of which begin mid-sentence."""
    frags = [f for r in rows for f in r]
    return (statistics.mean(len(f.text) for f in frags) > 26
            and sum(f.text[:1].islower() for f in frags) > 0.35 * len(frags))


def wide_table_rows(frags):
    """Rows of a table spanning the page, which must not be cut in columns."""
    if not frags:
        return []
    x0, x1 = min(f.x0 for f in frags), max(f.x1 for f in frags)
    width = x1 - x0
    def ok(r):
        return (len(r) >= 3 and all(f.x1 - f.x0 < 0.3 * width for f in r)
                and r[-1].x1 - r[0].x0 > 0.55 * width)

    def second_line(r, cur):
        """The second and later lines of cells: they begin where the columns do."""
        return r and cur and r[0].y0 - cur[-1][0].y1 < 0.8 * r[0].size and all(
            f.x1 - f.x0 < 0.3 * width and any(abs(f.x0 - g.x0) < 4 for c in cur[-8:] if len(c) >= 3 for g in c)
            for f in r) and (len(r) > 1 or r[0].x0 > x0 + 15 or r[0].x1 - x0 < 0.2 * width)

    rows, runs, i = rows_of(frags), [], 0
    while i < len(rows):
        j = i
        while j < len(rows) and ok(rows[j]):
            j += 1
        strict, k = j, i
        if j > i:
            while k < len(rows) and (ok(rows[k]) or second_line(rows[k], rows[i:k])):
                k += 1
            # A wide first column is a column of prose standing beside a table.
            first = [f.x1 - f.x0 for r in rows[i:k] for f in r[:1] if f.x0 < x0 + 15]
            if first and statistics.mean(first) < 0.2 * width and sum(map(ok, rows[i:k])) >= 3:
                j = k
        if j - i >= 3 and (j > strict or strict - i >= 3) and not prose_columns(rows[i:j]):
            runs.append(rows[i:j])
        i = max(j, i + 1)
    return runs


def columns(frags, depth=0, least=150, wide=False):
    """Split fragments into column segments in reading order."""
    frags = list(frags)
    if not frags:
        return []
    if depth < 6 and not wide:      # side by side columns of a landscape page look like cells
        for table in wide_table_rows(frags):
            ids = {id(f) for r in table for f in r}
            y0, y1 = table[0][0].y0, table[-1][0].y1
            above = [f for f in frags if id(f) not in ids and f.cy < (y0 + y1) / 2]
            below = [f for f in frags if id(f) not in ids and f.cy >= (y0 + y1) / 2]
            return (columns(above, depth + 1, least, wide) + [[f for r in table for f in r]]
                    + columns(below, depth + 1, least, wide))
    # The text of a whole page may be two narrow columns beside a picture.
    x = find_gutter(frags, least if depth else 0.7 * least) if depth < 6 else None
    if x is None:
        return [sorted(frags, key=lambda f: (f.y0, f.x0))]
    across = sorted((f for f in frags if f.x0 < x - 3 and f.x1 > x + 3), key=lambda f: f.y0)
    ids = {id(f) for f in across}
    rest = [f for f in frags if id(f) not in ids]
    out, used, i = [], set(), 0

    def band(limit):
        part = [f for f in rest if id(f) not in used and f.cy < limit]
        used.update(id(f) for f in part)
        for side in ([f for f in part if f.cx < x], [f for f in part if f.cx >= x]):
            if side:
                out.extend(columns(side, depth + 1, least, wide) if len(side) > 12 else [sorted(side, key=lambda f: (f.y0, f.x0))])

    while i < len(across):
        group = [across[i]]
        while i + 1 < len(across) and across[i + 1].y0 - group[-1].y1 < 1.2 * group[-1].size:
            i += 1
            group.append(across[i])
        band(group[0].cy)
        out.append(group)
        i += 1
    band(float("inf"))
    return out


# ---------------------------------------------------------------- tables

def stat_row(row, stats):
    words = [w for f in row for w in f.words]
    return len(words) >= 4 and sum(w[2].upper().strip(".") in stats for w in words) >= 0.8 * len(words)


def split_words(row):
    """Explode a stat line into one cell per word."""
    cells = []
    for f in row:
        for w in f.words:
            if cells and (w[2].startswith("(") or cells[-1][2][0][0].endswith(",")):   # '21 (+5)', 'A1, I2': one value
                x0, _, runs = cells[-1]
                cells[-1] = (x0, w[1], [(runs[0][0] + " " + w[2], f.bold, False)])
            else:
                cells.append((w[0], w[1], [(w[2], f.bold, False)]))
    return cells


def cells_of(row):
    return [(f.x0, f.x1, f.runs) for f in row]


def column_starts(frags, least):
    """Left edges shared by many pieces of text."""
    out = []
    for x in sorted(f.x0 for f in frags):
        if out and x - out[-1][0] < 4:
            out[-1].append(x)
        else:
            out.append([x])
    return [statistics.median(c) for c in out if len(c) >= least]


def cut_frag(f, k):
    """Two frags from one: words before and from the k-th."""
    marks = [m.start() for m in re.finditer(r"\S+", f.text)]
    if len(marks) != len(f.words):
        return None
    at, left, right, n = marks[k], [], [], 0
    for t, bold, ital in f.runs:
        cut = min(max(at - n, 0), len(t))
        left += [(t[:cut], bold, ital)] if cut else []
        right += [(t[cut:], bold, ital)] if cut < len(t) else []
        n += len(t)
    left[-1] = (left[-1][0].rstrip(),) + left[-1][1:]
    out = []
    for runs, words in ((left, f.words[:k]), (right, f.words[k:])):
        g = copy.copy(f)
        g.runs, g.words, g.x0, g.x1 = runs, words, words[0][0], words[-1][1]
        out.append(g)
    return out


def part_cells(frags):
    """Neighbouring cells with a small gap are read as one line; cut them where columns begin."""
    rows = [r for r in rows_of(frags) if len(r) >= 3]
    if len(rows) < 3:
        return frags
    starts = column_starts([f for r in rows for f in r], max(3, 0.3 * len(rows)))
    top, bottom = rows[0][0].y0 - 2, rows[-1][0].y1 + 40
    out, todo = [], list(reversed(frags))
    while todo:
        f = todo.pop()
        cut = None
        if len(starts) >= 3 and top <= f.cy <= bottom:
            for k in range(1, len(f.words)):
                gap = f.words[k][0] - f.words[k - 1][1]
                if gap > 0.7 * f.size and any(abs(f.words[k][0] - x) < 3 for x in starts):
                    cut = cut_frag(f, k)
                    break
        if cut:
            out.append(cut[0])
            todo.append(cut[1])
        else:
            out.append(f)
    return out


def wrapped_rows(cells, tops, rules):
    """For each printed line of a table: does it continue the row above?"""
    n, width = len(cells), len(cells[0])
    full = [sum(map(bool, r)) for r in cells]
    # Lines ruled between rows settle it, if there is one between every two rows.
    if rules:
        groups = [0]
        for a, b in zip(tops, tops[1:]):
            groups.append(groups[-1] + any(a + 2 < y < b + 3 for y in rules))
        many = collections.Counter(groups)
        whole = collections.Counter(g for g, k in zip(groups, full) if k == width)
        if len(many) >= 3 and max(many.values()) <= 9 and max(whole.values(), default=0) <= 1:
            return [k > 0 and groups[k] == groups[k - 1] for k in range(n)]
    text = [[runs_text(c).strip() for c in r] for r in cells]
    gaps = [0] + [b - a for a, b in zip(tops, tops[1:])]
    open_rows = [k for k in range(1, n) if not text[k][0]]
    looks = [bool(re.match(r"[^\W\d_]", t) and t[0].islower() or text[k - 1][j].endswith("-"))
             for k in open_rows for j, t in enumerate(text[k]) if t]
    if len(open_rows) < 2 or sum(looks) < 0.5 * len(looks):
        return None                         # an empty first cell may mean "as above"
    inner = statistics.median(gaps[k] for k in open_rows)
    first = [gaps[k] for k in range(1, n) if text[k][0]]
    spaced = bool(first) and statistics.median(first) > 1.35 * inner
    out = [False]
    for k in range(1, n):
        tight = gaps[k] < 1.25 * inner
        out.append(tight and (not text[k][0] or spaced or text[k - 1][0].endswith("-")))
    return out


def build_table(rows, fixer, tops=None, rules=()):
    """rows: lists of (x0, x1, runs). Align cells to shared columns."""
    # The fullest rows define the columns; wide headings must not fuse them.
    most = max(len(r) for r in rows)
    spans = [[c[0], c[1]] for c in next(r for r in rows if len(r) == most)]
    for r in rows:
        if len(r) == most:
            for k, c in enumerate(r):
                low = spans[k - 1][1] if k else -1e9
                high = spans[k + 1][0] if k + 1 < most else 1e9
                spans[k] = [max(low, min(spans[k][0], c[0])), min(high, max(spans[k][1], c[1]))]
    grid = []
    for r in rows:
        cells = [[] for _ in spans]
        for x0, x1, runs in r:
            best = max(range(len(spans)), key=lambda k: min(x1, spans[k][1]) - max(x0, spans[k][0]))
            cells[best] = append_line(cells[best], runs, fixer)
        grid.append(cells)
    joins = wrapped_rows(grid, tops, rules) if tops and most >= 2 else None
    out = []
    for n, (r, cells) in enumerate(zip(rows, grid)):
        if joins is not None:
            more = joins[n]
        else:
            # A row with an empty first cell and few cells continues the one above.
            more = (out and not cells[0] and sum(map(bool, cells)) < len(cells) / 2 + 0.5 and len(r) < len(spans)
                    and all(out[-1][k] for k, c in enumerate(cells) if c))
        if more and out:
            for k, c in enumerate(cells):
                if c:
                    out[-1][k] = append_line(out[-1][k], c, fixer)
            continue
        out.append(cells)
    return [[finish_runs(c, fixer) for c in r] for r in out]


def tabular(frags):
    """Is most of this box a grid of short cells?"""
    rows = rows_of(frags)
    grid = [r for r in rows if len(r) >= 2 and max(len(f.text) for f in r) < 45]
    wide = [r for r in rows if len(r) >= 4 and max(len(f.text) for f in r) < 30]
    side_by_side = [r for r in rows if len(r) >= 2]
    if side_by_side and prose_columns(side_by_side):
        return False
    return len(grid) >= 3 and len(grid) >= 0.3 * len(rows) or len(wide) >= 2


DATED = re.compile(r"\s*((?:1\d|2[01])\d\d(?:\s?[-–/]\s?(?:\d{4}|\d\d))?)\s*[—–:]\s*[^\W\d]")


CONTENTS = re.compile(r"(?i)[\W_]*(table\s*of\s*)?contents[\W_]*")


def counts_up(numbers):
    """Page numbers in a contents list grow down each column; numbers in a stat block do not."""
    in_row = collections.Counter(round(y) for _, y, _ in numbers)
    if sum(n for n in in_row.values() if n >= 5) > 0.25 * len(numbers):
        return False                    # rows of attributes
    columns_ = collections.defaultdict(list)
    for x, y, n in numbers:
        columns_[round(x / 40)].append((y, n))
    steps = [b[1] >= a[1] for col in columns_.values() for a, b in zip(sorted(col), sorted(col)[1:])]
    return not steps or sum(steps) >= 0.75 * len(steps)


def dated_styles(frags):
    """Styles of timelines: at least three lines that begin "2055—Something"."""
    count = collections.Counter(f.style for f in frags if DATED.match(f.text))
    return {style for style, n in count.items() if n >= 3}


def bold_date(runs):
    """Timeline entries show their year in bold."""
    m = DATED.match(runs_text(runs))
    t, b, i = runs[0]
    if not m or b or len(t) < m.end(1):
        return runs
    return [(t[:m.end(1)].lstrip(), True, i), (t[m.end(1):], b, i)] + runs[1:]


def title_plate(rect, words, body_size, is_body):
    """A wide strip drawn behind a title. The title is kept as text, so the strip says nothing."""
    if rect.width < 2.2 * rect.height or any(is_body(f) for f in words):
        return False
    titles = [f for f in words if f.size >= 1.4 * body_size]
    return bool(titles) and sum(f.size for f in titles) >= 0.1 * rect.height


def is_verse(lines, width):
    """Lines of a poem: each begins with a capital and stops before the edge."""
    if len(lines) < 4 or max(f.x1 for f in lines) - min(f.x0 for f in lines) > 0.97 * width and len(lines) < 5:
        return False
    capital = [bool(re.match(r"[\W_]*[^\W\d_]", f.text)) and re.search(r"[^\W\d_]", f.text).group().isupper() for f in lines]
    ends = sum(f.text.rstrip().endswith("-") for f in lines)
    return sum(capital) >= 0.9 * len(lines) and not ends and statistics.mean(len(f.text) for f in lines) > 12


def labels_only(frags):
    """Scattered place names: a map, not a box of text."""
    if len(frags) < 8 or tabular(frags):
        return False
    sizes = [len(f.text) for f in frags]
    lefts = collections.Counter(round(f.x0 / 3) for f in frags).most_common(1)[0][1]
    return statistics.mean(sizes) < 18 and sum(s > 32 for s in sizes) <= 1 and lefts < 0.35 * len(frags)


def aligned(block):
    """Do two-cell rows line up by left edge, right edge or centre?"""
    for edge in (lambda f: f.x0, lambda f: f.x1, lambda f: f.cx):
        for side in (0, -1):
            v = [edge(r[side]) for r in block]
            if sum(abs(a - statistics.median(v)) < 4 for a in v) < 0.7 * len(v):
                break
        else:
            return True
    ends = [r[-1].x0 for r in block]
    return sum(abs(a - statistics.median(ends)) < 4 for a in ends) >= 0.7 * len(ends)


def value_table(frags):
    """A table whose values are centred beside several lines of text.
    Returns (lines above it, its rows) or None."""
    short = [f for f in frags if re.fullmatch(r"[\d+–—-]{1,5}[¥%]?", f.text.strip())]
    if len(short) < 3:
        return None
    middle = statistics.median(f.cx for f in short)
    values = sorted((f for f in short if abs(f.cx - middle) < 6), key=lambda f: f.cy)
    left = sorted((f for f in frags if f.x1 < middle - 4 or f.cx < middle - 25), key=lambda f: f.y0)
    if len(values) < 3 or len(left) + len(values) < len(frags) - 1 or len(left) < 1.4 * len(values):
        return None
    if all(any(abs(f.cy - v.cy) < 3 for f in left) for v in values):
        return None                         # each value has its own line: an ordinary table
    starts = []
    for v in values:
        before = [k for k, f in enumerate(left) if f.cy <= v.cy + 2]
        if not before or starts and before[-1] <= starts[-1]:
            return None
        starts.append(before[-1])
    head = [f for f in frags if f not in left and f not in values]
    title = [f for f in left[:starts[0]] if head and abs(f.cy - head[0].cy) < 3]
    if head and not title:
        return None
    rows = [[(0, 10, title[0].runs), (20, 30, head[0].runs)]] if head else []
    for k, v in zip(range(len(starts)), values):
        runs = []
        for f in left[starts[k]:starts[k + 1] if k + 1 < len(starts) else None]:
            runs += [(BREAK if f.text[:1].isupper() else " ", False, False)] * bool(runs) + f.runs
        rows.append([(0, 10, runs), (20, 30, v.runs)])
    return [f for f in left[:starts[0]] if f not in title], rows


def wrapped(rows, i, j):
    """Is line j, a single piece of text, the rest of a cell in the table begun at line i?"""
    f = rows[j][0]
    cells = [g for r in rows[max(i, j - 8):j] if len(r) >= 3 for g in r]
    if not cells or f.y0 - rows[j - 1][0].y1 > 0.8 * f.size:
        return False
    left = min(g.x0 for g in cells)
    return any(abs(f.x0 - g.x0) < 4 for g in cells) and (f.x0 > left + 15 or not any(
        left + 15 < g.x0 < f.x1 for g in cells))


def split_tables(frags, grid=False, stats=frozenset()):
    """Yield ('rows', rows) for tables and ('lines', frags) otherwise."""
    rows = rows_of(frags)
    kinds = []
    i = 0
    table = [False] * len(rows)
    explode = [False] * len(rows)
    for i, r in enumerate(rows):
        if stat_row(r, stats) and i + 1 < len(rows):
            count, below = len(split_words(r)), len(split_words(rows[i + 1]))
            if abs(count - below) <= 1:
                table[i] = table[i + 1] = explode[i] = explode[i + 1] = True
    multi = [len(r) >= 3 for r in rows]
    i = 0
    while i < len(rows):
        if multi[i] or len(rows[i]) == 2:
            j = i
            while j < len(rows) and (len(rows[j]) >= 2 or wrapped(rows, i, j)) and (
                    j == i or rows[j][0].y0 - rows[j - 1][0].y1 < 2.2 * rows[j][0].size):
                j += 1
            while len(rows[j - 1]) == 1:
                j -= 1
            block = [r for r in rows[i:j] if len(r) >= 2]
            if any(len(r) >= 3 for r in block) and j - i >= 2:
                good = True
            else:
                prose = sum(r[-1].text[:1].islower() and len(r[0].text) > 12 for r in block)
                good = len(block) >= 3 and aligned(block) and prose < 0.5 * len(block)
            if good:
                for k in range(i, j):
                    table[k] = True
                # Wrapped cells: short lone lines indented past the first column.
                while (j < len(rows) and len(rows[j]) == 1 and rows[j][0].x0 > rows[j - 1][0].x0 + 15
                       and rows[j][0].y0 - rows[j - 1][0].y1 < 0.6 * rows[j][0].size):
                    table[j] = True
                    j += 1
            i = max(j, i + 1)
        else:
            i += 1
    if grid and any(len(r) >= 2 for r in rows):     # a boxed grid: lone lines between its rows belong to it
        many = [k for k, r in enumerate(rows) if len(r) >= 2]
        for k in range(many[0], many[-1] + 1):
            table[k] = table[k] or len(rows[k]) >= 2 or len(rows[k][0].text) < 60
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and table[j] == table[i] and (
                j == i or explode[j] == explode[i] and not (explode[j] and stat_row(rows[j], stats))):
            j += 1
        if table[i]:
            yield "rows", ([split_words(r) if explode[i] else cells_of(r) for r in rows[i:j]],
                           None if explode[i] else [min(f.y0 for f in r) for r in rows[i:j]])
        else:
            yield "lines", [f for r in rows[i:j] for f in r]
        i = j


# ---------------------------------------------------------------- paragraphs

class Layout:
    def __init__(self, book, game, kind="book"):
        self.book, self.game, self.kind = book, game, kind
        self.chapters = {}              # novels: id(first line of a chapter) -> title
        self.fixer = textfix.Fixer(f.text for p in book.pages for f in p.frags)
        self.talk_styles = set() if kind == "novel" else game.comment_styles(book)
        if kind == "novel":
            self.plain_lines()
        self.find_display()
        self.find_toc()
        self.items = []

    dated = frozenset()
    stars = False               # does this column use * for its lists?
    rules = ()                  # heights of the lines ruled across this page
    local_size = 0              # of the ordinary text on this page

    def plain_lines(self):
        """A novel is one column of lines: no boxes, tables or comments."""
        lines, count = [], 0
        for p in self.book.pages:
            p.boxes = []
            spare = {id(f) for f in p.numbers}      # perhaps chapter numbers after all
            for row in rows_of(p.frags + p.numbers):
                first = row[0]
                for f in row[1:]:
                    first.runs = first.runs + [(" ", False, False)] + f.runs
                    first.words = first.words + f.words
                    first.x1 = max(first.x1, f.x1)
                lines.append((first, p, id(first) in spare))
            p.frags = []
        texts = [(f.text, p.number) for f, p, _ in lines]
        running = kinds.running_titles(texts)
        lines = [l for k, l in enumerate(lines) if k not in running]
        heads = kinds.novel_headings([(f.text, p.number) for f, p, _ in lines])
        skip = set()
        for k, (title, used, byline) in heads.items():
            self.chapters[id(lines[k][0])] = (title, byline)
            skip.update(range(k + 1, k + used))
        for k, (f, p, spare) in enumerate(lines):
            if k not in skip and (not spare or k in heads):
                p.frags.append(f)
        self.book.log.append(f"novel: {len(heads)} chapter headings found, {len(running)} running titles removed")

        kept = [f for p in self.book.pages for f in p.frags if len(f.text) > 30]
        self.margin = sorted(f.x1 for f in kept)[int(0.97 * len(kept))] if kept else 0
        # Paragraphs may start with typed spaces, with an indent, or only show by a short last line.
        lefts = collections.Counter(round(f.x0) for f in kept)
        common = max(lefts, key=lefts.get) if lefts else 0
        if sum(f.lead >= 2 for f in kept) > 0.03 * len(kept):
            self.starts = "spaces"
        elif sum(5 < f.x0 - common < 45 for f in kept) > 0.05 * len(kept):
            self.starts = "indent"
        else:
            self.starts = "short line"
        self.book.log.append(f"novel: paragraphs found by {self.starts}")
        self.last_line = None

    def new_paragraph(self, prev, f):
        """Does line f of a novel start a paragraph?"""
        ended = bool(re.search(r"[.!?…:][\"”'’)\]*]*$", prev.text.strip()))
        if f.text[:1].islower() and (not ended or self.starts != "spaces"):
            return False
        if self.starts == "spaces":
            return f.lead >= 2
        if not ended:
            return False
        if re.match(r"[\"“]", f.text) and re.search(r"[\"”]$", prev.text.strip()):
            return True                 # the next speaker
        first = f.words[0][1] - f.words[0][0] if f.words else 0
        return prev.x1 + first + 0.6 * f.size < self.margin - (0 if self.book.is_body(f) and "Courier" in f.font else 10)

    def novel_text(self, frags):
        if self.starts == "indent":     # like the paragraphs of any other book
            join = self.paragraphs
        else:
            join = self.typed_paragraphs
        out, part = [], []
        for f in frags:
            if id(f) in self.chapters:
                out += join(part)
                part, self.last_line = [], None
                title, byline = self.chapters[id(f)]
                head = dict(style=f.style, size=f.size, first=False)
                out.append(dict(head, kind="h", level=1, runs=[(title, False, False)]))
                if byline:
                    out.append(dict(head, kind="p", runs=[(byline, False, True)], indent=0, marked=True))
            else:
                part.append(f)
        return out + join(part)

    def typed_paragraphs(self, frags):
        out = []
        for f in frags:
            fresh = self.last_line is None or self.new_paragraph(self.last_line, f)
            if fresh or not out:
                out.append(dict(kind="p", runs=list(f.runs), style=f.style, size=f.size, indent=0, marked=False,
                                joins=not fresh))
            else:
                out[-1]["runs"] = append_line(out[-1]["runs"], f.runs, self.fixer)
            self.last_line = f
        return out

    def find_display(self):
        # Display faces: used large somewhere, and only for a little text.
        amount, biggest = collections.Counter(), collections.Counter()
        for p in self.book.pages:
            for f in p.frags:
                amount[f.font] += len(f.text)
                biggest[f.font] = max(biggest[f.font], f.size)
        total = sum(amount.values())
        talk = {s[0] for s in self.talk_styles}
        self.display = {f for f in amount if biggest[f] >= 1.35 * self.book.body_size
                        and amount[f] < 0.08 * total and f not in talk and f != self.book.body_font}

    @staticmethod
    def norm(text):
        return re.sub(r"[\W_]+", "", text).lower()

    def find_toc(self):
        toc = [(lvl, re.sub(r"\s+", " ", "".join(map(textfix.clean_char, title))).strip(), page)
               for lvl, title, page in self.book.doc.get_toc()]
        toc = [t for t in toc if self.norm(t[1]) and t[2] > 0]
        pagey = sum(bool(re.fullmatch(r"(page|p\.?)?\s*\d+", t[1].lower())) for t in toc)
        self.toc = toc if len(toc) >= 4 and pagey < len(toc) / 2 else []
        self.toc_index = collections.defaultdict(list)
        for k, (lvl, title, page) in enumerate(self.toc):
            self.toc_index[self.norm(title)].append((lvl, page, k))

    def text_size(self, p):
        """Contributors to one magazine use different sizes of ordinary text."""
        letters = collections.Counter()
        for f in p.frags:
            letters[f.style] += len(f.text)
        if letters:
            style, n = letters.most_common(1)[0]
            if n > 600 and n > 0.5 * sum(letters.values()):
                return statistics.median(f.size for f in p.frags if f.style == style)
        return 0

    def in_sentence(self, f, prev, after, right, leading):
        """A bold line in the middle of a sentence is not a heading."""
        full = right - 0.2 * (right - f.x0)
        close = 1.25 * max(leading, f.size)
        if f.size > max(self.book.body_size, self.local_size) + 0.9 or f.x1 <= full:
            return False
        if prev and prev.x1 > full and 0 < f.y0 - prev.y0 < close and self.line_kind(prev) == "p" \
                and not re.search(r"[.!?:…][”\"’')\]]*$", prev.text.strip()):
            return True
        return bool(after and 0 < after.y0 - f.y0 < close and after.text[:1].islower()
                    and self.line_kind(after) == "p")

    def line_kind(self, f):
        t = f.text.strip()
        b = self.book
        if self.kind == "novel":
            return "p"
        if self.game.is_comment(t):
            return "talk"
        if t[:1] in BULLETS and len(t) > 1 or self.stars and re.match(r"\* +\S", t):
            return "li"
        if f.style in self.talk_styles:
            return "talk+"
        if not re.search(r"[^\W\d_]{2}", t):
            return "p"
        if self.label(f):
            return "p"
        if f.size >= max(b.body_size, self.local_size) + 0.9 and len(t) < 90 and not re.search(r"[a-z]{2}\.$", t) \
                and not (t.endswith(",") and f.size < 1.25 * b.body_size):
            return "h"
        allbold = all(r[1] or not r[0].strip() for r in f.runs)
        distinct = f.font != b.body_font and f.size >= b.body_size - 0.6
        if f.font in self.display and len(t) < 60 and not re.search(r"[.;]$", t):
            return "h"
        if len(t) < 60 and (allbold or distinct and t.isupper()) and not re.search(r"[.:,;]$", t) and f.size >= b.body_size - 0.6:
            return "h"
        return "p"

    def paragraphs(self, frags, in_box=False):
        """Group the lines of one column into items."""
        if not frags:
            return []
        self.stars = sum(bool(re.match(r"\* +\S", f.text)) for f in frags) >= 2
        number = 0                          # of the last entry in a numbered list
        xs = collections.Counter(round(f.x0 / 2) * 2 for f in frags)
        common = [x for x, n in xs.items() if n >= max(2, 0.15 * len(frags))]
        left = min(common) if common else min(f.x0 for f in frags)
        right = max(f.x1 for f in frags)
        gaps = [b.y0 - a.y0 for a, b in zip(frags, frags[1:]) if 0 < b.y0 - a.y0 < 3 * a.size]
        leading = statistics.median(gaps) if gaps else 12
        square = sum(f.x1 > right - 5 for f in frags) > 0.5 * len(frags) and len(frags) >= 6
        out, cur, prev = [], None, None
        for n, f in enumerate(frags):
            kind = self.line_kind(f)
            if kind == "h" and self.in_sentence(f, prev, frags[n + 1] if n + 1 < len(frags) else None, right, leading):
                kind = "p"
            if f.style in self.dated and kind in ("p", "talk+"):
                kind = "li" if DATED.match(f.text) else "p"
            indent = f.x0 - left
            gap = f.y0 - prev.y0 if prev else 0
            # A lowercase start after an unfinished line is the same sentence.
            runs_on = (cur is not None and f.text[:1].islower() and (cur["kind"] != "h" or f.style == prev.style)
                       and kind in ("p", "talk+", "h")
                       and not re.search(r"[.!?:]['\"”’)\]]*$", prev.text) and gap < 2.2 * max(leading, prev.size)
                       and abs(f.size - prev.size) < 1.2 and gap > 0 and f.font == prev.font)
            quoted = cur is not None and cur["kind"] == "talk" and cur["fenced"] and kind == "p" and not self.game.closes(prev.text)
            # Timeline entries run on until the next date or an indented paragraph.
            dated = (cur is not None and cur["kind"] == "li" and kind == "p" and f.style in self.dated and f.style == prev.style
                     and 0 < gap < 1.4 * max(leading, prev.size) and not (cur["n"] > 1 and indent > 5 and prev.x0 - left < 4))
            entry = re.match(r"(\d{1,3})[.)] +\S", f.text)
            listed = bool(entry) and kind == "p" and int(entry[1]) in (1, number + 1)
            number = int(entry[1]) if listed else number
            fresh = not (runs_on or quoted or dated) and (
                cur is None
                or listed and cur["kind"] == "p"
                or kind in ("talk", "li")
                or (kind == "h") != (cur["kind"] == "h")
                or kind == "h" and (f.style != prev.style or gap > 1.9 * f.size)
                or cur["kind"] == "talk" and kind == "p" and (f.font != prev.font or cur["fenced"])
                or cur["kind"] != "talk" and kind == "talk+"
                or gap > 1.4 * max(leading, 1.0 * prev.size)
                or abs(f.size - prev.size) > 1.2
                or f.lead >= 2 and prev.lead < 2
                or kind == cur["kind"] == "p" and prev.text.endswith("]") and "[" in runs_text(cur["runs"]) and f.text[:1].isupper()
                # Justified text: a short line ends its paragraph.
                or square and kind == cur["kind"] == "p" and prev.x1 < right - 0.12 * (right - left)
                # ... unless the next word was simply too long to fit.
                and f.words and prev.x1 + (f.words[0][1] - f.words[0][0]) + 0.3 * f.size < right - 2
                # "Label: ..." lines of stat blocks.
                or kind == cur["kind"] == "p" and self.label(f)
                # Hanging indents: back at the first line's edge.
                or kind == cur["kind"] == "p" and prev.x0 > cur["x0"] + 4 and abs(f.x0 - cur["x0"]) < 2 and cur["n"] > 1
                and indent > 4
                or kind == "p" and cur["kind"] == "p" and 5 < indent < 45 and prev.x0 - left < 4
                or kind == "p" and cur["kind"] == "p" and re.match(r"[“\"]", f.text) and prev.x1 < right - 25
                or cur["kind"] == "li" and f.x0 < cur["x0"] - 1 and prev.x0 >= cur["x0"] - 1
            )
            if fresh:
                cur = dict(kind="talk" if kind == "talk+" else kind, runs=list(f.runs), x0=f.x0, size=f.size,
                           style=f.style, indent=indent, marked=kind == "talk", first=not out, n=1,
                           fenced=self.game.is_fenced(f.text), lines=[f])
                out.append(cur)
            else:
                cur["lines"].append(f)
                cur["runs"] = append_line(cur["runs"], f.runs, self.fixer)
                cur["n"] += 1
            cur["full"] = f.x1 > right - 12
            prev = f
        for k, it in enumerate(out):
            if it["kind"] == "p" and is_verse(it["lines"], right - left):
                it["runs"] = [r for n, f in enumerate(it["lines"]) for r in ([(BREAK, False, False)] if n else []) + f.runs]
            text = runs_text(it["runs"]).strip()
            if it["kind"] == "h" and (len(text) > 110 or text.count(" ") > 6 and re.search(r"[a-z]\.$", text)):
                it["kind"] = "p"
            if it["kind"] == "talk":
                it["runs"] = self.game.strip_comment(it["runs"])
                before = out[k - 1]["kind"] if k else "talk"
                name = runs_text(it["runs"]).strip()
                if it["marked"] and self.game.is_signature(text, name, before == "talk"):
                    it["kind"] = "sig"
            elif it["kind"] == "p" and k and out[k - 1]["kind"] == "talk" and self.game.dashed_signature(text):
                it["kind"] = "sig"
                it["runs"] = [(re.sub(r"^[—–-]\s*", "", text), False, False)]
            elif it["kind"] == "li":
                t, b, i = it["runs"][0]
                it["runs"][0] = (t.lstrip().lstrip(BULLETS + "*" * self.stars).lstrip(), b, i)
                if it["style"] in self.dated:
                    it["runs"] = bold_date(it["runs"])
        return out

    def label(self, f):
        r = f.runs[0]
        if self.game.labels and r[1] and re.match(self.game.labels, re.sub(r"\s+", " ", r[0]).strip()):
            return True
        if r[1] and re.match(r"^[A-Z][^.:]{1,34}: \S", f.text):
            return True
        if r[1] and len(f.runs) > 1 and not f.runs[1][1] and re.match(r"^\s*[—–]", f.runs[1][0]):
            return True                 # "April 7—UCAS: ..."
        return r[1] and not f.bold and bool(re.match(r"^[A-Z][^.]{1,40}:", r[0])) or (
            r[1] and len(f.runs) > 1 and bool(re.match(r"^[A-Z][^.]{1,40}:\s*$", r[0])))

    def segment(self, frags, in_box=False, grid=False):
        if self.kind == "novel":
            return self.novel_text(frags)
        out = []
        centred = value_table(frags) if in_box else None
        if centred:
            above, rows = centred
            return self.paragraphs(above, in_box) + [dict(kind="table", rows=build_table(rows, self.fixer))]
        for kind, part in split_tables(part_cells(frags), grid, self.game.stats):
            if kind == "rows":
                out.append(dict(kind="table", rows=build_table(part[0], self.fixer, part[1], self.rules)))
            else:
                out.extend(self.paragraphs(part, in_box))
        return out

    # ------------------------------------------------------------ pages

    def is_contents_line(self, f):
        return bool(re.search(r"((\.\s?){4,}|(…[.\s]*){2,})\s*\d*$", f.text))

    def drop_contents(self, page):
        """The printed contents list has page numbers that mean nothing here."""
        if page.number > max(12, 0.06 * len(self.book.pages)):
            return False
        rows = rows_of(page.frags)
        dots = [f for f in page.frags if self.is_contents_line(f)]
        numbered = [f for f in page.frags if re.search(r"[^\W\d]\s+\d{1,3}$", f.text)]
        lone = [f for f in page.frags if re.fullmatch(r"\d{1,3}", f.text.strip())]
        titles = any(re.search(r"contents|index", f.text, re.I) and f.size > 1.2 * self.book.body_size for f in page.frags)
        if len(dots) >= (4 if titles else 8):
            drop = {id(f) for f in dots}
            styles = {f.style for f in dots}
            drop |= {id(f) for f in lone}
            top, bottom = min(f.y0 for f in dots), max(f.y1 for f in dots)
            drop |= {id(f) for f in page.frags if f.style in styles and top - 5 <= f.cy <= bottom + 5}
        elif len(numbered) + len(lone) >= 20 and (titles or page.number <= 8) and counts_up(
                [(f.x1, f.y0, int(re.search(r"\d+$", f.text.strip()).group())) for f in numbered + lone]):
            both = numbered + lone
            top, bottom = min(f.y0 for f in both), max(f.y1 for f in both)
            edge = max(f.x1 for f in both)      # credits may stand to the right of the list
            drop = {id(f) for f in page.frags if top - 5 <= f.cy <= bottom + 5 and len(f.text) < 60 and f.x0 < edge
                    and not re.match(r"(?i)credits\b", f.text)}
            # The last entries, when their numbers went with the page number.
            styles = {f.style for f in page.frags if id(f) in drop}
            for f in sorted(page.frags, key=lambda f: f.y0):
                if f.style in styles and bottom < f.cy < bottom + 2.2 * f.size and len(f.text) < 40 and f.x0 < edge \
                        and not re.match(r"(?i)credits\b", f.text):
                    drop.add(id(f))
                    bottom = f.y1
        else:
            return False
        page.frags = [f for f in page.frags if id(f) not in drop
                      and not CONTENTS.fullmatch(f.text)]
        self.book.note(page, "printed contents list replaced by the linked one")
        return True

    def landscape(self, p):
        """A page of three or more columns, printed sideways like all the others."""
        return self.book.landscape and p.w > 1.25 * p.h

    def as_picture(self, p):
        """Pages that only make sense as a picture: maps, forms, art."""
        letters = sum(len(f.text) for f in p.frags)
        art = max((i["area"] for i in p.images), default=0)
        if p.w > 1.25 * p.h and p.w > 700 and not (self.book.landscape and letters > 400):
            return "wide or fold-out page"
        if letters < 200 and (art > 0.5 or p.drawings > 60 or any(i["area"] > 0.85 for i in p.raw_images) and art > 0.2):
            return "art, map or form page"
        short = sum(len(f.text) for f in p.frags if len(f.text) < 25)
        if p.drawings > 400 and letters < 1200 and short > 0.7 * letters:
            return "map or diagram"
        return None

    def page_items(self, p):
        if self.kind == "handout" and not handout.is_prose(p):
            parts = handout.pieces(self.book.doc, p)
            self.book.note(p, f"kept as printed, in {len(parts)} part(s)")
            return [dict(kind="h", level=1, runs=[(handout.title_of(p), False, False)], style=("", 0), size=20, first=False)] + [
                dict(kind="img", page=p.number, rect=tuple(r), xref=0, big=True, turn=turn) for r, turn in parts]
        if self.kind == "handout":      # a page of prose: one link to it is enough
            self.kind = "book"
            title = handout.title_of(p)
            items = self.page_items(p)
            self.kind = "handout"
            for it in items:
                if it["kind"] == "h":
                    it["level"] = 5
            if items and items[0]["kind"] == "h" and self.norm(runs_text(items[0]["runs"])) in self.norm(title):
                items.pop(0)
            return [dict(kind="h", level=1, runs=[(title, False, False)], style=("", 0), size=20, first=False)] + items
        parted = part_cells(p.frags)
        if wide_table_rows(parted):         # otherwise find the columns of the page first
            p.frags = parted
        self.rules = p.rules
        self.dated = dated_styles(p.frags)
        self.local_size = self.text_size(p)
        plates = [im for im in p.images if title_plate(im["rect"], im["words"], self.book.body_size, self.book.is_body)
                  or im["area"] < 0.045 and any(f.size >= 1.35 * self.book.body_size for f in im["words"])]
        if plates:
            p.images = [im for im in p.images if not any(im is x for x in plates)]
            self.book.note(p, "title artwork left out, title kept as text")
        listed = self.drop_contents(p)
        if listed and sum(len(f.text) for f in p.frags) < 40 and not p.images:
            return []
        if self.landscape(p) and sum(len(f.text) for f in p.frags if len(f.text) > 30) < 0.5 * sum(len(f.text) for f in p.frags):
            parts = handout.pieces(self.book.doc, p)
            self.book.note(p, f"lists side by side on a landscape page, kept as printed, in {len(parts)} part(s)")
            return [dict(kind="h", level=2, runs=[(handout.title_of(p), False, False)], style=("", 0), size=20, first=False)] + [
                dict(kind="img", page=p.number, rect=tuple(r), xref=0, big=True, turn=turn) for r, turn in parts]
        why = self.as_picture(p)
        if why:
            self.book.note(p, f"kept as a full-page image ({why})")
            heads = [f for f in p.frags if self.toc_index.get(self.norm(f.text))]
            out = [dict(kind="h", runs=f.runs, style=f.style, size=f.size, first=False) for f in heads[:1]]
            return out + [dict(kind="img", page=p.number, rect=None, xref=0, big=True)]
        out = []
        frags = p.frags
        pics = []
        for im in p.images:
            labels = [f for f in im["words"] if not self.book.is_body(f) and f.style not in self.talk_styles]
            if im["area"] > 0.85:
                labels = []
            big = im["area"] > 0.5
            # Labels belong to the picture, so photograph them together.
            boxed = any(inside(f, b) for f in labels for b in p.boxes)
            if labels and not boxed and len(labels) >= 3:
                gone = {id(f) for f in labels}
                frags = [f for f in frags if id(f) not in gone]
                xref = 0
            else:
                xref = im["xref"]
            pics.append((im["rect"], dict(kind="img", page=p.number, rect=tuple(im["rect"]), xref=xref, big=big)))
        boxes = []
        for b in sorted(p.boxes, key=lambda b: (b.y0, b.x0)):
            mine = [f for f in frags if inside(f, b)]
            if not mine:
                continue
            gone = {id(f) for f in mine}
            frags = [f for f in frags if id(f) not in gone]
            if labels_only(mine):
                area = b.width * b.height / (p.w * p.h)
                pics.append((b, dict(kind="img", page=p.number, rect=tuple(b), xref=0, big=area > 0.5)))
                self.book.note(p, "map kept as an image")
                continue
            items, grid = [], tabular(mine)
            for col in [mine] if grid else columns(mine, least=0.33 * p.w):
                part = []
                self.continue_column(part, self.segment(col, True, grid))
                for it in part:
                    self.add(items, it)
            boxes.append((b, dict(kind="box", items=items, page=p.number)))

        segs = [frags] if self.kind == "novel" and frags else columns(frags, least=(0.32 if self.landscape(p) else 0.5) * p.w, wide=self.landscape(p))
        floats = sorted(pics + boxes, key=lambda t: (t[0].y0, t[0].x0))
        placed = [[] for _ in segs]
        early = []
        for r, item in floats:
            if item["kind"] == "img" and item["big"]:
                early.append(item)
                continue
            # The column segment it sits in or, failing that, comes just after.
            best, where = None, 0
            for k, seg in enumerate(segs):
                sx0, sx1 = min(f.x0 for f in seg), max(f.x1 for f in seg)
                side = min(sx1, r.x1) - max(sx0, r.x0)
                dist = min(abs(f.cy - (r.y0 + r.y1) / 2) for f in seg)
                score = (0 if side > 0.3 * min(sx1 - sx0, r.width) else 1000) + dist
                if best is None or score < best:
                    best, where = score, k
            if segs:
                placed[where].append((r, item))
            else:
                early.append(item)
        out.extend(early)
        for seg, extra in zip(segs, placed):
            extra.sort(key=lambda t: t[0].y0)
            rest = seg
            for r, item in extra:
                above = [f for f in rest if f.cy < r.y0 + 2]
                rest = [f for f in rest if not f.cy < r.y0 + 2]
                part = self.segment(above)
                self.continue_column(out, part)
                out.append(item)
            self.continue_column(out, self.segment(rest))
        return out

    def continue_column(self, out, part):
        """Append a column, joining a paragraph that runs over the break."""
        if part and "runs" in part[0]:
            part[0]["starts_column"] = True
        out.extend(part)

    # ------------------------------------------------------------ whole book

    def build(self):
        flow = []
        for p in self.book.pages:
            items = self.page_items(p)
            for it in items:
                it.setdefault("page", p.number)
            for it in items:
                self.add(flow, it)
        self.heading_levels(flow)
        flow = self.insert_missing(flow)
        if not self.book.inline_boxes:
            flow = self.place_sidebars(flow)
        for it in flow:
            self.finish(it)
        self.items = [it for it in flow if it["kind"] in ("img", "table", "box") or it["runs"]]
        return self.items

    def add(self, flow, it):
        if it.get("starts_column") and it["kind"] in ("p", "talk", "li"):
            k = len(flow) - 1
            while k >= 0 and flow[k]["kind"] in ("img", "box"):
                k -= 1
            if k >= 0:
                last = flow[k]
                a, b = runs_text(last["runs"]).rstrip() if "runs" in last else "", runs_text(it["runs"]).strip()
                kinds = last["kind"] == it["kind"] or last["kind"] == "li" and it["kind"] == "p"
                same = kinds and not it.get("marked") and it["kind"] != "li" and (
                    last["style"][0] == it["style"][0] and abs(last["size"] - it["size"]) < 1)
                open_end = a and not re.search(r"[.!?:…][”\"’')\]]*$", a)
                if "joins" in it:
                    if it["joins"] and last["kind"] == "p":
                        last["runs"] = append_line(last["runs"], it["runs"], self.fixer)
                        return
                elif a and same and (a.endswith(("-", "\u00ad")) or b[:1].islower() or open_end and it["indent"] < 5
                                   or last.get("full") and it["indent"] < 3 and it["kind"] == "p"):
                    last["runs"] = append_line(last["runs"], it["runs"], self.fixer)
                    last["full"] = it.get("full")
                    return
        flow.append(it)

    def heading_levels(self, flow):
        heads = [it for it in flow if it["kind"] == "h"]
        votes = collections.defaultdict(collections.Counter)
        self.matched = {}
        for it in heads:
            key = self.norm(runs_text(it["runs"]))
            hits = [t for t in self.toc_index.get(key, ()) if abs(t[1] - it["page"]) <= 1 and t[2] not in self.matched]
            if hits:
                it["level"] = hits[0][0]
                self.matched[hits[0][2]] = it
                votes[it["style"]][hits[0][0]] += 1
        body = self.book.body_size
        # Without bookmarks: the biggest sizes that stay rare are chapters.
        sizes = collections.Counter(round(it["size"]) for it in heads)
        rich = len(self.toc) > 0.5 * len(self.book.pages)
        n, seen, chapter, section = len(self.book.pages), 0, 1e9, 1e9
        for s in sorted(sizes, reverse=True):
            seen += sizes[s]
            if s >= 1.35 * body and seen <= max(4, n / 7):
                chapter = s
            if s >= 1.12 * body and seen <= max(12, 1.2 * n):
                section = s
        for it in heads:
            text = runs_text(it["runs"]).strip()
            if self.game.credit and re.match(self.game.credit, text) and len(text) < 60:
                it["level"] = 5         # a credit line, not a section
            if "level" in it:
                continue
            v = votes.get(it["style"])
            if v:
                it["level"] = v.most_common(1)[0][0]
            elif rich and it["style"][0] not in self.display:
                it["level"] = 5         # map labels and the like: no link
                continue
            if v:
                if it["level"] == 1:
                    it["level"] = 2     # chapters come from the bookmarks
            else:
                s = round(it["size"])
                it["level"] = 1 if s >= chapter else 2 if s >= section else 3 if s >= 1.12 * body else 4
                if self.toc:
                    it["level"] = max(2, it["level"])
        for it in heads:
            it["level"] = min(5 if it["level"] == 5 else 4, it["level"])
            text = runs_text(it["runs"])

    def insert_missing(self, flow):
        """Bookmarks whose title is drawn as art still get a heading."""
        need = collections.defaultdict(list)
        for k, (lvl, title, page) in enumerate(self.toc):
            if lvl <= 2 and k not in self.matched and not CONTENTS.fullmatch(title):
                need[page].append(dict(kind="h", level=lvl, runs=[(title, False, False)], page=page,
                                       size=20, style=("", 0), made=True))
        if not need:
            return flow
        # One title for the page, also printed there (whole or in pieces): it goes where it is printed.
        spots, repeats = {}, set()
        for page, made in need.items():
            title = self.norm(runs_text(made[0]["runs"]))
            pieces = [it for it in flow if it["page"] == page and it["kind"] == "h"
                      and len(self.norm(runs_text(it["runs"]))) >= 4 and self.norm(runs_text(it["runs"])) in title]
            if len(made) == 1 and sum(len(self.norm(runs_text(it["runs"]))) for it in pieces) >= 0.5 * len(title):
                spots[id(pieces[0])] = page
                repeats |= {id(it) for it in pieces}
        out = []
        pages = sorted(set(need) - set(spots.values()))
        for it in flow:
            while pages and it["page"] >= pages[0]:
                out.extend(need[pages.pop(0)])
            if id(it) in spots:
                out.extend(need[spots[id(it)]])
            if id(it) not in repeats:
                out.append(it)
        for page in pages:
            out.extend(need[page])
        return out

    def place_sidebars(self, flow):
        """Move each sidebar to the nearest subsection boundary that is
        still inside the section it was printed in."""
        body = [it for it in flow if it["kind"] != "box"]
        size = lambda it: len(runs_text(it["runs"])) if "runs" in it else 200
        marks = [0]
        for it in body:
            marks.append(marks[-1] + size(it))
        moved = collections.defaultdict(list)
        k = 0
        for it in flow:
            if it["kind"] != "box":
                k += 1
                continue
            start = k - 1
            while start >= 0 and not (body[start]["kind"] == "h" and body[start]["level"] <= 2):
                start -= 1
            level = body[start]["level"] if start >= 0 else 1
            end = k
            while end < len(body) and not (body[end]["kind"] == "h" and body[end]["level"] <= level):
                end += 1
            spots = [j for j in range(start + 2, end) if body[j]["kind"] == "h" and body[j - 1]["kind"] != "h"]
            spots.append(end)
            spot = min(spots, key=lambda j: (abs(marks[j] - marks[k]), j))
            moved[spot].append(it)
        out = []
        for j in range(len(body) + 1):
            out.extend(moved.get(j, ()))
            if j < len(body):
                out.append(body[j])
        return out

    def finish(self, it):
        if it["kind"] == "box":
            for sub in it["items"]:
                self.finish(sub)
            it["items"] = [s for s in it["items"] if s["kind"] in ("img", "table", "box") or s["runs"]]
        elif "runs" in it:
            it["runs"] = finish_runs(it["runs"], self.fixer)
            if it["kind"] == "h":
                it["runs"] = [(re.sub(r"^(\. ?){2,}|( ?\.){3,}$", "", t).strip() if len(it["runs"]) == 1 else t, b, i)
                              for t, b, i in it["runs"]]
                it["runs"] = [(textfix.join_initial(t), b, i) for t, b, i in it["runs"]]
            text = runs_text(it["runs"])
            twice = it["kind"] == "h" and it["size"] >= 1.6 * self.book.body_size and re.fullmatch(r"(.{4,}) \1", text)
            if twice:                       # its shadow is printed too far off to be caught earlier
                text = twice.group(1)
                it["runs"] = [(text, False, False)]
            if it["kind"] == "h" and (text.islower() or it["style"][0] in self.display and text[:1].islower()):
                # Small-capital display faces store their text in lowercase.
                text = re.sub(r"(?<![\w’'])[a-z]", lambda m: m.group(0).upper(), text)
                it["runs"] = [(self.game.fix_heading(text), False, False)]
