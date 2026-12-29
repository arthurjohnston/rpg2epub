"""Dungeons & Dragons. A start, tested on the free 5th edition rules (SRD 5.1) only."""
from .base import Edition, Game


class DnD(Game):
    name = "dnd"
    title = "Dungeons & Dragons"
    names = r"(?i)dungeons (?:&|and) dragons|\bD&D\b|\bSRD\b"
    terms = (r"(?i)\b(?:hit dice|armor class|saving throws?|spell slots?|dungeon master|beholders?|tieflings?"
             r"|halflings?|cantrips?|THAC0)\b")
    editions = (
        Edition("2nd edition", phrase=r"\bTHAC0\b"),
        Edition("3rd edition", phrase=r"(?i)\bbase attack bonus\b|\bflat-footed\b"),
        Edition("4th edition", phrase=r"(?i)\bhealing surges?\b"),
        Edition("5th edition", phrase=r"(?i)\bproficiency bonus\b|\bshort or long rest\b"),
    )
    stats = frozenset("STR DEX CON INT WIS CHA".split())
    # Bold words that open a new line in a stat block, and 'Multiattack. The aboleth ...'
    labels = (r"(Armor Class|Hit Points|Speed|Saving Throws|Skills|Senses|Languages|Challenge|Damage \w+|Condition \w+)\b"
              r"|[A-Z][\w’'(/–-]*( [\w’'(/)–-]+){0,5}\.( |$)")
