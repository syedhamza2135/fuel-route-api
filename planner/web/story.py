"""My own road, drawn like the ones for trips. The words are from https://syedhamza.xyz."""

from dataclasses import dataclass

import numpy as np

CODE = "https://github.com/syedhamza2135/fuel-route-api/blob/main/"
README = "https://github.com/syedhamza2135/fuel-route-api#"
SITE = "https://syedhamza.xyz"
HOLD = 0.35  # how much of the way between two chapters is level, so that a truck can stand there


@dataclass(frozen=True)
class Chapter:
    name: str
    up: float  # how high the road is there, in percent of the picture
    words: str
    link: tuple[str, str]  # where it shows up in this project
    dip: bool = False


CHAPTERS = [
    Chapter(
        "As a kid",
        24,
        "The internet found me through a game. I played Battle Dawn, an online strategy and "
        "diplomacy game.",
        ("Fuel is a strategy game too", CODE + "planner/optimizer.py"),
    ),
    Chapter(
        "2016",
        33,
        "I met code when I was sixteen. My first thought was that it’s like English, except you "
        "have to make a computer understand what you mean.",
        ("One file reads like the whole trip", CODE + "planner/trip.py"),
    ),
    Chapter(
        "COMSATS",
        41,
        "A CS degree, on a full scholarship. What I’m good at is understanding the problem "
        "properly and coming up with the idea that solves it.",
        ("What the brief left open", README + "what-the-brief-left-open"),
    ),
    Chapter(
        "Fiverr and Upwork",
        60,
        "When COVID hit, I started freelancing. My rule was simple: someone is trusting me with "
        "their money, so they get everything I’ve got.",
        ("The total is checked against every plan", CODE + "tests/test_optimizer.py"),
    ),
    Chapter(
        "The prop firm",
        84,
        "Then financial markets pulled me in. I did well enough that once my payouts got big, "
        "they asked me to leave.",
        ("Where you can see the rest of the chart", "#road"),
    ),
    Chapter(
        "The dip",
        35,
        "So I started over. I worked with an agency in Mountain View on two of its clients, a VC "
        "firm and an AI guardrails startup. I built their content system.",
        ("Every stop here says why", "#stops"),
        dip=True,
    ),
    Chapter(
        "Now",
        62,
        "I’m looking for the next chapter. My favorite part is the start, when the problem is "
        "still messy and nobody has written any code yet.",
        ("This one came as a list without coordinates", README + "how-it-works"),
    ),
]


def life() -> dict:
    """The same kind of picture as a trip's, in percent, and the chapters along it."""
    step = 100 / len(CHAPTERS)
    places = [step * (i + 0.5) for i in range(len(CHAPTERS))]
    lefts = np.linspace(0, 100, 201)
    between = np.interp(lefts, places, range(len(CHAPTERS)))
    at = np.minimum(between.astype(int), len(CHAPTERS) - 2)
    share = np.clip((between - at - HOLD / 2) / (1 - HOLD), 0, 1)
    ups = np.array([chapter.up for chapter in CHAPTERS])
    heights = ups[at] + (ups[at + 1] - ups[at]) * share * share * (3 - 2 * share)
    line = "L".join(f"{left:g} {100 - up:.2f}" for left, up in zip(lefts, heights, strict=True))
    return {
        "surface": f"M{line}",
        "sky": f"M{line}L100 -1L0 -1Z",
        "earth": f"M{line}L100 101L0 101Z",
        "chapters": [
            {"chapter": chapter, "left": round(left, 2)}
            for chapter, left in zip(CHAPTERS, places, strict=True)
        ],
        "heights": [round(float(up), 2) for up in heights],
        "site": SITE,
    }
