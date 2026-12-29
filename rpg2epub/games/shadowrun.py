"""Shadowrun: shadowtalk, stat lines and editions."""
import collections
import re

from ..textfix import BULLETS, LIG, runs_text
from .base import Edition, Game

TALK = re.compile(r"^>+\s*\[?\s*")


class Shadowrun(Game):
    name = "shadowrun"
    title = "Shadowrun"
    names = r"(?i)shadowrun|\bSRM ?\d|\bSRM Season|\bTSS - \d"
    terms = (r"(?i)\b(?:shadowrun\w*|nuyen|metahuman\w*|cyberdecks?|credsticks?|technomancers?|megacorp\w*"
             r"|sixth world|street samurai|renraku|aztechnology|mitsuhama|knight errant|UCAS)\b")
    editions = (
        Edition("1st/2nd edition", (), r"^7[1-57-9]\d\d\b"),
        Edition("3rd edition", (r"^Frit?zQuadrata(-|$)", r"^AvantGarde"), r"^(25\d{3}|10\d{3}|700\d)\b|SRM01",
                r"(?i)shadowrun,? third edition|\bSR3\b"),
        Edition("4th edition", (r"^Klavika",), r"^26(\d{3}|S\d{3})\b|SRM0[2-4]",
                r"(?i)shadowrun,? (?:fourth|4th) edition|\bSR4A?\b"),
        Edition("5th edition", (r"^FrizQuadrataStd", r"^(UniversLTStd|ArmaduraSolid)"), r"^27\w{3,4}\b|SRM ?(0[5-8]|Season [5-8])",
                r"(?i)shadowrun,? fifth edition|\bSR5\b"),
        Edition("6th edition", (r"^SabonLTStd", r"^Amplitude"), r"^28\w{3}\b",
                r"(?i)shadowrun,? sixth world|\bSR6\b"),
    )
    stats = frozenset(
        "B A R S C I L W E M Q P BOD AGI REA STR CHA INT LOG WIL EDG EDGE ESS ESS. INIT IP MAG RES CM "
        "BODY AGILITY REACTION STRENGTH CHARISMA INTUITION LOGIC WILLPOWER ESSENCE INITIATIVE MAGIC "
        "HAND HANDL SPEED ACCEL PILOT ARMOR SENS SENSOR SENSORS SIG AUTO LOAD CARGO DR I/ID AC MOVE".split())
    credit = r"(?i)(posted )?by:? "

    def comment_styles(self, book):
        """Fonts used for shadowtalk: whatever follows a '>' marker."""
        fonts = collections.Counter()
        # Fan books use a symbol font whose marker reads as some odd letter.
        odd = collections.Counter(
            f.text[0] for p in book.pages for f in p.frags
            if re.match(r"[^\x00-\x7f] \S", f.text) and f.text[0] not in BULLETS + LIG + "—–“”‘’…¥©®™°½¼¾×")
        markers = {c for c, n in odd.items() if n >= 8}
        for p in book.pages:
            for f in p.frags:
                if f.text[:1] in markers:
                    t, b, i = f.runs[0]
                    f.runs[0] = (">" + t[1:], b, i)
                if f.text.startswith(">") and len(f.text) > 12:
                    fonts[f.style] += 1
        # Books that print shadowtalk in the body font need the marker alone.
        return {s for s, n in fonts.items()
                if n >= 3 and (s[0] != book.body_font or abs(s[1] - book.body_size) > 1)}

    def is_comment(self, text):
        return text.startswith(">") and len(text) > 1

    def is_fenced(self, text):
        return text.startswith(">>>>")

    def closes(self, text):
        return "<<" in text

    def strip_comment(self, runs):
        m = TALK.match(runs_text(runs))
        cut = len(m.group(0)) if m else 0
        out = []
        for t, b, i in runs:
            take = min(cut, len(t))
            cut -= take
            if t[take:]:
                out.append((t[take:], b, i))
        if out:
            t, b, i = out[-1]
            out[-1] = (re.sub(r"\]?\s*<{2,}\s*$", "", t), b, i)
        return out

    def is_signature(self, text, name, after_comment):
        return after_comment and not text.startswith(">>") and len(name) < 45 \
            and not re.search(r"[.!?…”\"]$", name)

    def dashed_signature(self, text):
        return bool(re.match(r"^[—–-]\s?\S.*\(\s*\d", text))

    def fix_heading(self, text):
        return re.sub(r"\bSr(?=\d)", "SR", text)
