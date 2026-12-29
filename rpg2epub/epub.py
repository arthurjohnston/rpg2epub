"""Write the reading items as an EPUB 3 (with an EPUB 2 contents file)."""
import html
import io
import re
import uuid
import zipfile

import pymupdf
from PIL import Image, ImageStat

from .textfix import BREAK, runs_text

# Kindle Paperwhite 12th generation; smaller screens scale down.
SCREEN = (1264, 1680)
SPLIT = 180_000

CSS = """
body { margin: 0 2%; line-height: 1.35; }
p { margin: 0; text-indent: 1.3em; }
h1, h2, h3, h4 { text-align: left; line-height: 1.15; page-break-after: avoid; break-after: avoid; }
h1 { font-size: 1.7em; margin: 1em 0 0.8em; }
h2 { font-size: 1.35em; margin: 1.2em 0 0.4em; }
h3 { font-size: 1.15em; margin: 1em 0 0.3em; }
h4 { font-size: 1em; margin: 0.9em 0 0.2em; }
h1 + p, h2 + p, h3 + p, h4 + p { text-indent: 0; }
ul { margin: 0.4em 0; padding-left: 1.3em; }
.talk { font-family: sans-serif; font-size: 0.92em; text-indent: 0; margin: 0.5em 0 0 1em; }
.sig { font-family: sans-serif; font-size: 0.92em; text-indent: 0; margin: 0 0 0.6em 2.2em; font-style: italic; }
.box { border: 1px solid #777; background-color: #eee; padding: 0.5em 0.7em; margin: 1em 0; }
.box p { text-indent: 0; margin: 0.3em 0; }
.box .bh { font-weight: bold; font-family: sans-serif; }
table { border-collapse: collapse; margin: 0.8em 0; width: 100%; font-size: 0.8em; page-break-inside: avoid; }
td, th { border: 1px solid #888; padding: 0.15em 0.3em; text-align: left; vertical-align: top; }
th { background-color: #ddd; }
.pic { text-align: center; margin: 0.8em 0; }
.pic img { max-width: 100%; max-height: 60vh; }
.full { text-align: center; margin: 0; page-break-before: always; page-break-after: always;
        break-before: page; break-after: page; }
.full img { max-width: 100%; max-height: 98vh; }
.local { font-size: 0.85em; margin: 0 0 1.5em; border-left: 2px solid #999; padding-left: 0.7em; }
.local p { text-indent: 0; margin: 0.2em 0; }
.local .subs { font-size: 0.9em; margin-left: 1em; }
.bh { font-weight: bold; text-indent: 0; margin: 0.6em 0 0.2em; }
.toc p { text-indent: 0; margin: 0.25em 0; }
.t2 { padding-left: 1.2em; } .t3 { padding-left: 2.4em; } .t4 { padding-left: 3.6em; }
"""


def esc(t):
    return html.escape(t, quote=False).replace(BREAK, "<br/>")


def markup(runs):
    out = []
    for t, b, i in runs:
        t = esc(t)
        if i:
            t = f"<i>{t}</i>"
        if b:
            t = f"<b>{t}</b>"
        out.append(t)
    return "".join(out)


class Images:
    def __init__(self, doc, color=False):
        self.doc, self.color = doc, color
        self.files = {}
        self.cache = {}

    def add(self, it):
        key = (it["page"], it["rect"], it["xref"], it.get("turn"))
        if key not in self.cache:
            self.cache[key] = self.make(it)
        return self.cache[key]

    def make(self, it):
        pic = self.extract(it["xref"]) if it["xref"] else None
        if pic is None:
            pic = self.render(it["page"], it["rect"], it.get("turn"))
        if pic.width < 40 or pic.height < 40:
            return None
        if not it["big"] and ImageStat.Stat(pic.convert("L")).stddev[0] < 6:
            return None             # flat shading, not a picture
        return self.store(pic, f"img{len(self.files) + 1:04d}.jpg")

    def extract(self, xref):
        try:
            pix = pymupdf.Pixmap(self.doc, xref)
            mask = self.doc.extract_image(xref).get("smask", 0)
            if pix.colorspace is None:
                return None
            if pix.colorspace.n != 3 or pix.colorspace.name != "DeviceRGB":
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            if pix.alpha:
                pix = pymupdf.Pixmap(pix, 0)
            pic = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            if mask:
                m = pymupdf.Pixmap(self.doc, mask)
                if m.n != 1:
                    m = pymupdf.Pixmap(pymupdf.csGRAY, m)
                alpha = Image.frombytes("L", (m.width, m.height), m.samples).resize(pic.size)
                white = Image.new("RGB", pic.size, "white")
                white.paste(pic, mask=alpha)
                pic = white
            return pic
        except Exception:
            return None             # odd encodings: photograph the page instead

    def render(self, page, rect=None, turn=False):
        p = self.doc[page - 1]
        clip = pymupdf.Rect(rect) & p.rect if rect else p.rect
        wide, high = (clip.height, clip.width) if turn else (clip.width, clip.height)
        zoom = min(SCREEN[0] / wide, SCREEN[1] / high, 4)
        pix = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
        pic = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return pic.transpose(Image.Transpose.ROTATE_90) if turn else pic

    def store(self, pic, name, color=None):
        pic = pic.convert("RGB" if (self.color if color is None else color) else "L")
        pic.thumbnail(SCREEN, Image.LANCZOS)
        buf = io.BytesIO()
        pic.save(buf, "JPEG", quality=82, optimize=True)
        self.files[name] = buf.getvalue()
        return name


def table_html(rows):
    if not rows:
        return ""
    # Drop columns that are empty throughout.
    keep = [k for k in range(len(rows[0])) if any(r[k] for r in rows)]
    out = ["<table>"]
    for n, r in enumerate(rows):
        text = [runs_text(r[k]) for k in keep]
        filled = [k for k in keep if r[k]]
        head = n == 0 and len(rows) > 1 and not any(re.fullmatch(r"[\d+–—-]+[¥PSF%]?", t) for t in text)
        tag = "th" if head else "td"
        if len(filled) == 1 and len(keep) > 1 and filled[0] == keep[0]:
            out.append(f'<tr><td colspan="{len(keep)}">{markup(r[filled[0]])}</td></tr>')
            continue
        cells = "".join(f"<{tag}>{esc(t) if head else markup(r[k])}</{tag}>" for k, t in zip(keep, text))
        out.append(f"<tr>{cells}</tr>")
    out.append("</table>")
    return "".join(out)


class Writer:
    def __init__(self, items, images, title, author):
        self.images, self.title, self.author = images, title, author
        self.files = []         # (name, title, body)
        self.nav = []           # (level, title, href)
        self.body, self.length, self.count = [], 0, 0
        self.head = title
        for it in items:
            self.item(it)
        self.flush()
        self.chapter_lists()

    def chapter_lists(self):
        """Under each chapter title, link its sections and subsections."""
        for n, (level, _, href) in enumerate(self.nav):
            if level != 1:
                continue
            inner = []
            for entry in self.nav[n + 1:]:
                if entry[0] == 1:
                    break
                inner.append(entry)
            if len(inner) < 3:
                continue
            lines = []
            for lvl, text, link in inner:
                a = f'<a href="{link}">{esc(text)}</a>'
                if lvl <= 2 or not lines:
                    lines.append([a, []])
                elif lvl == 3:
                    lines[-1][1].append(a)
            block = '<div class="local">' + "".join(
                f"<p>{a}</p>" + (f'<p class="subs">{" · ".join(subs)}</p>' if subs else "") for a, subs in lines) + "</div>"
            name, anchor = href.split("#")
            for k, (f, title, body) in enumerate(self.files):
                if f == name:
                    end = body.index("</h1>", body.index(f'id="{anchor}"')) + 5
                    self.files[k] = (f, title, body[:end] + block + body[end:])

    def flush(self):
        if self.body:
            name = f"text{len(self.files) + 1:03d}.xhtml"
            self.files.append((name, self.head, "\n".join(self.close_lists(self.body))))
        self.body, self.length = [], 0

    @staticmethod
    def close_lists(parts):
        out, inlist = [], False
        for p in parts:
            li = p.startswith("<li>")
            if li and not inlist:
                out.append("<ul>")
            if inlist and not li:
                out.append("</ul>")
            inlist = li
            out.append(p)
        if inlist:
            out.append("</ul>")
        return out

    def item(self, it):
        if it["kind"] == "h" and it["level"] <= 4:
            text = runs_text(it["runs"])
            if it["level"] == 1 or it["level"] == 2 and self.length > SPLIT:
                self.flush()
                self.head = text
            self.count += 1
            anchor = f"s{self.count}"
            name = f"text{len(self.files) + 1:03d}.xhtml"
            self.nav.append((it["level"], text, f"{name}#{anchor}"))
            self.put(f'<h{it["level"]} id="{anchor}">{esc(text)}</h{it["level"]}>')
        else:
            if self.length > 1.5 * SPLIT and it["kind"] == "p":
                self.flush()
            self.put(self.render(it))

    def put(self, s):
        if s:
            self.body.append(s)
            self.length += len(s)

    def render(self, it, boxed=False):
        k = it["kind"]
        if k == "p":
            return f"<p>{markup(it['runs'])}</p>"
        if k == "h":
            return f'<p class="bh">{esc(runs_text(it["runs"]))}</p>'
        if k == "li":
            return f"<li>{markup(it['runs'])}</li>"
        if k == "talk":
            return f'<p class="talk">&gt;&gt; {markup(it["runs"])}</p>'
        if k == "sig":
            return f'<p class="sig">— {markup(it["runs"])}</p>'
        if k == "table":
            return table_html(it["rows"])
        if k == "box":
            inner = self.close_lists([s for s in (self.render(s, True) for s in it["items"]) if s])
            return f'<div class="box">{"".join(inner)}</div>' if inner else ""
        name = self.images.add(it)
        if not name:
            return ""
        return f'<div class="{"full" if it["big"] else "pic"}"><img src="images/{name}" alt="Page {it["page"]}"/></div>'


def page_html(title, body, extra=""):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en" xml:lang="en">'
            f'<head><title>{esc(title)}</title><link rel="stylesheet" type="text/css" href="style.css"/></head>'
            f"<body{extra}>\n{body}\n</body></html>")


def tidy_nav(nav):
    """Nesting may only go one level deeper at a time."""
    out, stack = [], []
    for level, title, href in nav:
        while stack and stack[-1] >= level:
            stack.pop()
        stack.append(level)
        out.append((len(stack), title, href))
    return out


def nested(nav, open_, close, item):
    out, depth = [], 0
    for level, title, href in nav:
        if level > depth:
            out.append(open_)
        else:
            out.append(item[1])
            for _ in range(depth - level):
                out.append(close + item[1])
        depth = level
        out.append(item[0](title, href))
    for _ in range(depth):
        out.append(item[1] + close)
    return "".join(out)


def write_epub(path, items, images, title, author, subject=""):
    cover = images.store(images.render(1), "cover.jpg", color=True)
    w = Writer(items, images, title, author)
    if not w.files:
        raise ValueError("no readable content found")
    nav = tidy_nav(w.nav) or [(1, title, w.files[0][0])]
    contents = '<div class="toc"><h1>Contents</h1>' + "".join(
        f'<p class="t{min(level, 4)}"><a href="{href}">{esc(t)}</a></p>' for level, t, href in nav if level <= 2) + "</div>"
    seq = [0]

    def point(t, href):
        seq[0] += 1
        return (f'<navPoint id="n{seq[0]}" playOrder="{seq[0]}"><navLabel><text>{esc(t)}</text></navLabel>'
                f'<content src="{href}"/>')

    ident = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, title + author))
    nav_doc = page_html("Contents", '<nav epub:type="toc"><h1>Contents</h1>' + nested(
        nav, "<ol>", "</ol>", (lambda t, h: f'<li><a href="{h}">{esc(t)}</a>', "</li>")) + "</nav>")
    ncx = ('<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
           f'<head><meta name="dtb:uid" content="{ident}"/></head><docTitle><text>{esc(title)}</text></docTitle><navMap>'
           + nested(nav, "", "", (point, "</navPoint>")) + "</navMap></ncx>")
    pages = [("cover.xhtml", "Cover", f'<div class="full"><img src="images/{cover}" alt="Cover"/></div>'),
             ("contents.xhtml", "Contents", contents)] + w.files
    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                '<item id="css" href="style.css" media-type="text/css"/>']
    manifest += [f'<item id="{n[:-6]}" href="{n}" media-type="application/xhtml+xml"/>' for n, _, _ in pages]
    manifest += [f'<item id="pic-{n[:-4]}" href="images/{n}" media-type="image/jpeg"'
                 f'{" properties=" + chr(34) + "cover-image" + chr(34) if n == cover else ""}/>' for n in images.files]
    spine = "".join(f'<itemref idref="{n[:-6]}"/>' for n, _, _ in pages)
    opf = ('<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{ident}</dc:identifier>'
           f"<dc:title>{esc(title)}</dc:title><dc:language>en</dc:language>"
           + (f"<dc:creator>{esc(author)}</dc:creator>" if author else "")
           + (f"<dc:subject>{esc(subject)}</dc:subject>" if subject else "")
           + '<meta property="dcterms:modified">2000-01-01T00:00:00Z</meta><meta name="cover" content="pic-cover"/></metadata>'
           f'<manifest>{"".join(manifest)}</manifest><spine toc="ncx">{spine}</spine></package>')
    stamp = (2000, 1, 1, 0, 0, 0)       # same input, same bytes

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        def add(name, data, method=zipfile.ZIP_DEFLATED):
            info = zipfile.ZipInfo(name, stamp)
            info.compress_type = method
            z.writestr(info, data)
        add("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        add("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        add("OEBPS/content.opf", opf)
        add("OEBPS/nav.xhtml", nav_doc)
        add("OEBPS/toc.ncx", ncx)
        add("OEBPS/style.css", CSS)
        for n, t, body in pages:
            add(f"OEBPS/{n}", page_html(t, body))
        for n, data in images.files.items():
            add(f"OEBPS/images/{n}", data, zipfile.ZIP_STORED)
    return dict(chapters=sum(level == 1 for level, _, _ in nav), links=len(nav), images=len(images.files))
