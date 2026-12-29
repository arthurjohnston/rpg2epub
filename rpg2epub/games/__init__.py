"""Game modules. Each one knows a single game line; the rest of the program knows none.

To add a game, write a module here with a subclass of Game and list it in GAMES.
"""
from .base import Edition, Facts, Game
from .dnd import DnD
from .shadowrun import Shadowrun

GAMES = [Shadowrun, DnD]


def pick(facts, name=None):
    """The game a book belongs to, or the neutral Game when none fits."""
    if name:
        for g in GAMES + [Game]:
            if g.name == name:
                return g(facts)
        raise ValueError(f"unknown game {name!r}")
    best = max(GAMES, key=lambda g: g.score(facts))
    return best(facts) if best.score(facts) >= 1 else Game(facts)
