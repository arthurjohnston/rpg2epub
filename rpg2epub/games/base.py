"""What a game module may supply. The defaults suit an unknown game."""
import collections
import re

# fonts: every pattern must match one of the book's main fonts.
# code, phrase: patterns for the file name and for the text; either may be None.
Edition = collections.namedtuple("Edition", "name fonts code phrase", defaults=((), None, None))


class Facts:
    """What is known about a book before its layout is worked out."""

    def __init__(self, filename, title, fonts, text):
        self.filename, self.title = filename, title
        self.text = text = re.sub(r"\s+", " ", text)      # some PDFs hold many spaces per gap
        total = max(1, sum(fonts.values()))
        self.fonts = [f for f, n in fonts.items() if n >= 0.005 * total]
        self.words = max(1, text.count(" "))


class Game:
    name = "generic"
    title = ""
    names = None            # pattern: the game's own name, in the file name or title
    terms = None            # pattern: words which only this game uses
    editions = ()
    stats = frozenset()     # column heads of a stat line, in capitals
    labels = None           # pattern: bold words which open a new line of a stat block
    credit = None           # pattern: a heading-like line which only names an author

    def __init__(self, facts):
        self.edition, self.evidence = self.find_edition(facts)

    @classmethod
    def score(cls, facts):
        """1 or more means "this is my game"."""
        points = 0.0
        if cls.names and re.search(cls.names, f"{facts.filename}\n{facts.title}"):
            points += 2
        if cls.terms:
            hits = len(re.findall(cls.terms, facts.text))
            if hits >= 3:           # 1 point for every 2 in 10,000 words
                points += 5000 * hits / facts.words
        if len(cls.find_edition(facts)[1]) >= 2:
            points += 1             # two signs of the same game
        return points

    @classmethod
    def find_edition(cls, facts):
        """Fonts show the design a book was laid out in, so they count most."""
        votes, why = collections.Counter(), []
        for e in cls.editions:
            if e.fonts and all(any(re.search(p, f) for f in facts.fonts) for p in e.fonts):
                votes[e.name] += 4
                why.append(f"fonts say {e.name}")
            if e.code and re.search(e.code, facts.filename):
                votes[e.name] += 3
                why.append(f"file name says {e.name}")
        said = {e.name: len(re.findall(e.phrase, facts.text)) for e in cls.editions if e.phrase}
        if said and max(said.values()) >= 2:
            name = max(said, key=said.get)
            votes[name] += 2
            why.append(f"text says {name}")
        return (votes.most_common(1)[0][0] if votes else None), why

    @property
    def label(self):
        return ", ".join(x for x in (self.title, self.edition) if x)

    # ---- in-character comments printed between paragraphs (kinds "talk" and "sig")

    def comment_styles(self, book):
        """(font, size) pairs used for comments only. May tidy odd markers."""
        return set()

    def is_comment(self, text):
        return False

    def is_fenced(self, text):
        """Does this comment run on until a closing mark?"""
        return False

    def closes(self, text):
        return False

    def strip_comment(self, runs):
        return runs

    def is_signature(self, text, name, after_comment):
        """text: the comment as printed; name: the same without its marks."""
        return False

    def dashed_signature(self, text):
        """An ordinary paragraph right after a comment which signs it."""
        return False

    # ----

    def fix_heading(self, text):
        return text
