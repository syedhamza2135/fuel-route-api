"""My own road, drawn like the ones for trips. The words are from https://syedhamza.xyz."""

from dataclasses import dataclass

import numpy as np

CODE = "https://github.com/syedhamza2135/fuel-route-api/blob/main/"
README = "https://github.com/syedhamza2135/fuel-route-api#"
SITE = "https://syedhamza.xyz"
HOLD = 0.3  # how much of the way between two chapters is level, so that a truck can stand there


@dataclass(frozen=True)
class Chapter:
    name: str
    up: float  # how high the road is there, in percent of the picture
    words: str
    link: tuple[str, str]  # where it shows up in this project


CHAPTERS = [
    Chapter(
        "As a kid",
        22,
        "The internet found me through a game. I played Battle Dawn, an online strategy and "
        "diplomacy game. Most of my time since then has gone into computers.",
        ("The code that plays the fuel game", CODE + "planner/optimizer.py"),
    ),
    Chapter(
        "2016",
        31,
        "I met code when I was sixteen. My first thought was that it’s like English, except you "
        "have to make a computer understand what you mean.",
        ("The file that plans a trip, step by step", CODE + "planner/trip.py"),
    ),
    Chapter(
        "COMSATS",
        42,
        "A year later I started a CS degree, on a full scholarship. What I’m good at is "
        "understanding the problem properly and coming up with the idea that solves it.",
        ("What the brief left open, and what I chose", README + "what-the-brief-left-open"),
    ),
    Chapter(
        "Fiverr and Upwork",
        60,
        "When COVID hit, I started freelancing, and it went well. My rule was simple: someone is "
        "trusting me with their money, so they get everything I’ve got.",
        ("The test that hunts for a cheaper plan", CODE + "tests/test_optimizer.py"),
    ),
    Chapter(
        "The prop firm",
        80,
        "Then financial markets pulled me in. I traded with a prop firm and did well. Once my "
        "payouts got big, they asked me to leave. It’s a casino, and the house doesn’t keep "
        "winners around.",
        ("The chart, with every price on it", "#road"),
    ),
    Chapter(
        "The agency",
        51,
        "So I started over. I worked with an agency in Mountain View on two of its clients, a VC "
        "firm and an AI guardrails startup. I built their content system and learned a bit about "
        "writing along the way.",
        ("The file that writes the reason for each stop", CODE + "planner/reasons.py"),
    ),
    Chapter(
        "Now",
        66,
        "I’m looking for the next chapter. My favorite part is the start, when the problem is "
        "still messy and nobody has written any code yet.",
        ("The messy part of this one", "#list"),
    ),
]

# The dip is where I had to leave the firm. It comes after five chapters and needs no words, so it
# gets less room. The columns in page.css are as wide as this.
DIP_AFTER, DIP_UP, DIP_WIDE = 5, 31, 0.75


def life() -> dict:
    """The same kind of picture as a trip's, in percent, and the chapters along it."""
    signs: list[Chapter | None] = [*CHAPTERS[:DIP_AFTER], None, *CHAPTERS[DIP_AFTER:]]
    wide = np.array([1 if chapter else DIP_WIDE for chapter in signs])
    places = 100 * (np.cumsum(wide) - wide / 2) / wide.sum()
    ups = np.array([chapter.up if chapter else DIP_UP for chapter in signs])

    lefts = np.linspace(0, 100, 201)
    between = np.interp(lefts, places, range(len(signs)))
    at = np.minimum(between.astype(int), len(signs) - 2)
    share = np.clip((between - at - HOLD / 2) / (1 - HOLD), 0, 1)
    heights = ups[at] + (ups[at + 1] - ups[at]) * share * share * (3 - 2 * share)
    line = "L".join(f"{left:g} {100 - up:.2f}" for left, up in zip(lefts, heights, strict=True))
    return {
        "surface": f"M{line}",
        "sky": f"M{line}L100 -1L0 -1Z",
        "signs": [
            {"chapter": chapter, "left": round(float(left), 2), "up": up}
            for chapter, left, up in zip(signs, places, ups.tolist(), strict=True)
        ],
        "chapters": CHAPTERS,
        "heights": [round(float(up), 2) for up in heights],
        "site": SITE,
    }
