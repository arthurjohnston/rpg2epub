"""Text repair: broken ligatures, split words, unreadable characters.

Text is handled as "runs": lists of (text, bold, italic).
"""
import collections
import gzip
import os
import re

LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "ft", "ﬆ": "st"}
LIG = "".join(LIGATURES)
BULLETS = "•●▪■►◼▶◆·"
WORDLIST = os.path.join(os.path.dirname(__file__), "data", "words.txt.gz")

BREAK = chr(0xE00A)     # a line of verse ends here
UNKNOWN = 0xF0000       # added to the glyph number of characters the PDF does not explain
UNKNOWNS = f"{chr(UNKNOWN)}-{chr(UNKNOWN + 0xFFEF)}"

SMALL = set("a an and any are as at be but by can did do for get go had has he her him his how i if in is it its let may me my no "
            "nor not now of on one or our out over own put saw say see set she side so ten the to too two up us was way we who why yet you".split())

_dictionary = None


def dictionary():
    """American and British English words; the list ships with the program."""
    global _dictionary
    if _dictionary is None:
        with gzip.open(WORDLIST, "rt", encoding="utf-8") as fh:
            _dictionary = set(fh.read().split("\n"))
    return _dictionary


def is_word(text):
    return text.lower() in dictionary()


def clean_char(c, font=""):
    """Map one character to readable text, or '' when it cannot be read."""
    o = ord(c)
    if c in "\t\n\r\u00a0\u2002\u2003\u2009\u200a":
        return " "
    if o < 32 or 0x7F <= o < 0xA0 or o in (0xFFFD, 0xFEFF, 0x200B, 0x200C, 0x200D, 0x2028, 0x2029, 0xFFFE, 0xFFFF):
        return ""
    if o >= UNKNOWN:
        return ""
    if 0xE000 <= o <= 0xF8FF:
        # Symbol/Wingdings private codes: keep the usual bullets only.
        return "•" if o in (0xF0B7, 0xF0A7, 0xF06E, 0xF0D8, 0xF076) else ""
    return c


def decode_ligatures(samples):
    """Some fonts store "ff" or "Th" under a glyph number which means nothing. Try each
    joined pair and keep the one that turns the words around it into real words.

    samples: {(font, code): set of words containing the code}. Returns {(font, code): letters}."""
    out = {}
    for key, words in samples.items():
        code, best = key[1], (0, "")
        bare = sum(re.sub(f"[{UNKNOWNS}]", "", w).lower() in dictionary() for w in words if len(w) > 3)
        for letters in ("ff", "fi", "fl", "ffi", "ffl", "Th", "tt", "ft", "ti", "tf", "ct", "st"):
            hits = sum(w.replace(code, letters).lower() in dictionary() for w in words if len(w) > 1)
            if hits > best[0]:
                best = (hits, letters)
        if best[0] > bare and best[0] >= 0.4 * len(words):
            out[key] = best[1]
    return out


def join_initial(text):
    """A heading's large first letter is stored apart: "H ORRORS" -> "HORRORS"."""
    def join(m):
        whole, rest = (m.group(1) + m.group(2)).lower(), m.group(2).lower()
        lone = m.group(1) in "AI" and rest in dictionary()
        if lone or whole not in dictionary():
            return m.group(0)
        return m.group(1) + (m.group(2) if m.group(2).isupper() else rest)
    return re.sub(r"\b([A-Z]) ([A-Z]{2,}|[A-Z]?[a-z]{2,})\b", join, text)


class Fixer:
    """Holds the vocabulary of one book, used to decide how words rejoin."""

    def __init__(self, lines=()):
        self.vocab = collections.Counter()
        self.gapped = 0         # "Th e", "aft er": a gap after joined letters
        self.broken = 0         # signs that this book has damaged ligatures
        for text in lines:
            # The last word may be a hyphenated half, and halves around a
            # broken ligature are not words either.
            self.broken += len(re.findall(rf"\bT (?:e|is|at|ey|en|ere)\b|[{LIG}] [a-z]", text))
            self.gapped += len(re.findall(r"\bTh [a-z]|\b[Aa]ft er\b|\b[Ff]i ft ", text))
            words = re.findall(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*-?", text)
            for w in words:
                if not w.endswith("-") and not any(c in LIG for c in w):
                    self.vocab[w.lower()] += 1

    def known(self, word, least=2):
        w = word.lower().replace("’", "'")
        return w in dictionary() or self.vocab[w] >= least

    def ligatures(self, text):
        # "ﬁ rst" -> "ﬁrst", but "oﬀ the" stays two words.
        def rejoin(m):
            left, right = m.group(1), m.group(2)
            whole = self._plain(left) + self._plain(right)
            left_ok = self._plain(left).lower() in dictionary()
            right_ok = self._plain(right).lower() in dictionary()
            if self._plain(whole).lower() in dictionary():
                if left_ok and right_ok and len(right) > 2:
                    return m.group(0)
                return left + right
            return m.group(0) if left_ok and right_ok else left + right

        if any(c in LIG for c in text):
            pattern = rf"([^\W\d_]*[{LIG}]) ([^\W\d_]+)"
            for _ in range(3):
                new = re.sub(pattern, rejoin, text)
                if new == text:
                    break
                text = new
            text = self._plain(text)

        # "Th" is never a word: "Th ey" -> "They".
        text = re.sub(r"\bTh ([a-z]+)", lambda m: "Th" + m.group(1) if is_word("Th" + m.group(1)) else m.group(0), text)
        if self.gapped >= 3:
            # "off er", "soft ware" -> "offer", "software", but "off to" stays.
            def close(m):
                left, right = m.group(1), m.group(2)
                loose = not is_word(left) or len(right) <= 4 and right not in SMALL
                return left + right if loose and is_word(left + right) else m.group(0)
            text = re.sub(r"\b([Ff]i) (ft) ?([a-z]+)\b", lambda m: "".join(m.groups()) if is_word("".join(m.groups())) else m.group(0), text)
            text = re.sub(r"\b([^\W\d_]*f[filt]) ([a-z]+)\b", close, text)
            text = re.sub(r"(?<=f[filt]) (?=['’]s\b|-[a-z])", "", text)

        if self.broken < 3:
            return text

        # The "Th" ligature is stored as a bare "T": "T e" -> "The".
        def th(m):
            word = "Th" + m.group(1)
            return word if word.lower() in dictionary() else m.group(0)

        text = re.sub(r"\bT ([a-z]+)", th, text)
        if self.broken < 20:
            return text

        # Fonts which spell the ligature out but still leave the gap.
        def plain(m):
            left, right = m.group(1).lower(), m.group(2)
            words = dictionary()
            if left + right in words and not (left in words and right in words):
                return m.group(1) + right
            return m.group(0)

        text = re.sub(r"\b([^\W\d_]*f[fil]) ([a-z]+)\b", plain, text)

        # The "ft" ligature is stored as a bare "f": "of en", "lef behind".
        def ft(m):
            left, right = m.group(1), m.group(2) or ""
            words = dictionary()
            whole = (left + "t" + right).lower()
            if right and whole in words:
                return left + "t" + right
            if left.lower() not in words and (left + "t").lower() in words:
                return left + "t" + (" " + right if right else "")
            return m.group(0)

        text = re.sub(r"\b([^\W\d_]*f)(?: ([a-z]+))?\b", ft, text)
        return re.sub(r"(?<=[^\W\d_]) (?=[,;](?:\s|$)|\.(?:\s|$))", "", text)

    @staticmethod
    def _plain(text):
        for k, v in LIGATURES.items():
            text = text.replace(k, v)
        return text

    def join_hyphen(self, left, right):
        """Rejoin 'commu-' + 'nities ...'. Returns the text between them:
        '' to drop the hyphen, '-' to keep it."""
        a = re.search(r"([^\W\d_]+)[-\u00ad]$", left)
        b = re.match(r"[^\W\d_]+", right)
        if not a or not b:
            return "-"
        a, b = self._plain(a.group(1)), self._plain(b.group(0))
        if left.endswith("\u00ad"):
            return ""
        if b[0].isupper():
            return "-"
        if self.vocab[f"{a}-{b}".lower()]:
            return "-" if not self.known(a + b) else ""
        if self.known(a + b):
            return ""
        # Unknown joined: a real compound when both halves are real words.
        if len(a) > 2 and len(b) > 2 and a.lower() in dictionary() and b.lower() in dictionary():
            return "-"
        return ""


def runs_text(runs):
    return "".join(r[0] for r in runs)


def merge_runs(runs):
    out = []
    for t, b, i in runs:
        if not t:
            continue
        if out and (out[-1][1:] == (b, i) or not t.strip()):
            out[-1] = (out[-1][0] + t,) + out[-1][1:]
        else:
            out.append((t, b, i))
    return out


def append_line(runs, line, fixer):
    """Append one printed line to a paragraph, repairing a split word."""
    if not runs:
        return list(line)
    if not line:
        return runs
    runs, line = list(runs), list(line)
    left, right = runs_text(runs).rstrip(), runs_text(line).lstrip()
    t, b, i = runs[-1]
    t = t.rstrip()
    line[0] = (line[0][0].lstrip(),) + line[0][1:]
    if re.search(r"[^\W\d_][-\u00ad]$", left) and right[:1].isalpha():
        t = t[:-1] + fixer.join_hyphen(left, right)
    elif not left.endswith(("—", "–", "/")):
        t += " "
    runs[-1] = (t, b, i)
    return merge_runs(runs + line)


def finish_runs(runs, fixer):
    out = []
    for t, b, i in merge_runs(runs):
        t = re.sub(r"\s+", " ", fixer.ligatures(re.sub(r"\s+", " ", t)))
        t = re.sub(r"[-\u00ad\u2010\u2011]{2,}(?=\w)", lambda m: "-" if m.group(0).strip("-") else m.group(0), t).replace("\u00ad", "")
        out.append((t, b, i))
    if out:
        out[0] = (out[0][0].lstrip(),) + out[0][1:]
        out[-1] = (out[-1][0].rstrip(),) + out[-1][1:]
    return [r for r in out if r[0]]
