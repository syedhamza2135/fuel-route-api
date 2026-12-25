"""Who made this, kept as a truck driver's daily log."""

from dataclasses import dataclass

ROWS = ("Playing", "Studying", "Trading", "Working")
HOURS = 24
CODE = "https://github.com/syedhamza2135/fuel-route-api/blob/main/"

DRIVER = {
    "name": "Syed Hamza",
    "home": "Pakistan, UTC+5",
    "carrier": "Open to one",
    "links": {
        "site": "https://syedhamza.xyz",
        "github": "https://github.com/syedhamza2135",
        "linkedin": "https://www.linkedin.com/in/syedhamza2135",
    },
}


@dataclass(frozen=True)
class Entry:
    when: str
    status: str
    # How wide it is drawn. They add up to 24, the hours on a real log. It is not a time scale.
    columns: int
    what: str  # from https://syedhamza.xyz
    here: str  # where it shows up in this project
    proof: tuple[str, str]  # a link to go and see that
    source: tuple[str, str] | None = None  # and one for something that somebody else says

    @property
    def tick(self) -> str:
        """What stands above the grid: the years that are known, and now."""
        return self.when if self.when.isdigit() or self.when == "Now" else ""

    @property
    def row(self) -> int:
        return ROWS.index("Working" if self.status == "Available" else self.status)


LOG = [
    Entry(
        when="As a kid",
        status="Playing",
        columns=4,
        what="The internet found me through a game. I played Battle Dawn, an online strategy and "
        "diplomacy game. It was my first time online and the first time I dealt with people "
        "I’d never met.",
        here="Fuel stops are a strategy game too. You can buy now or wait for cheaper fuel down "
        "the road. The planner reads the whole road before it picks.",
        proof=("See New York to Los Angeles", "/"),
    ),
    Entry(
        when="2016",
        status="Studying",
        columns=5,
        what="I met code when I was sixteen. My first thought was that it’s like English, "
        "except you have to make a computer understand what you mean.",
        here="I still want code to read that way. One short file follows a whole trip from top "
        "to bottom.",
        proof=("Read planner/trip.py", CODE + "planner/trip.py"),
    ),
    Entry(
        when="2017",
        status="Studying",
        columns=4,
        what="I started a CS degree at COMSATS, on a full scholarship. I never got into cramming "
        "method names. I look those up. What I’m good at is understanding the problem properly "
        "and coming up with the idea that solves it.",
        here="The brief leaves things open, like how much fuel is in the tank at the start. The "
        "README lists every one of those questions, my answer and the reason.",
        proof=("Read the answers", CODE + "README.md#what-the-brief-left-open"),
        source=(
            "U.S. News ranks COMSATS first in Pakistan for computer science.",
            "https://www.usnews.com/education/best-global-universities/pakistan/computer-science",
        ),
    ),
    Entry(
        when="2020",
        status="Working",
        columns=4,
        what="When COVID hit, I started freelancing on Fiverr and Upwork. My rule was simple: "
        "someone is trusting me with their money, so they get everything I’ve got.",
        here="The total is somebody’s money, so the tests check it against every possible plan "
        "on 600 small random trips.",
        proof=("See the test", CODE + "tests/test_optimizer.py"),
    ),
    Entry(
        when="After that",
        status="Trading",
        columns=3,
        what="Financial markets pulled me in. I traded with a prop firm and did well. I did well "
        "enough that once my payouts got big, they asked me to leave.",
        here="The price chart. It has miles along the bottom instead of time, and the truck "
        "fills up where the price is low.",
        proof=("See the chart", "/#chart"),
    ),
    Entry(
        when="Then",
        status="Working",
        columns=3,
        what="So I started over. I worked with an agency in Mountain View on two of its clients, "
        "an early-stage VC firm and an AI guardrails startup in San Francisco and New York. I "
        "built their content system and learned a bit about writing along the way.",
        here="Every fuel stop says in a sentence why it was picked, and every error says what "
        "to do about it.",
        proof=("See an error", "/?start=Springfield&finish=Denver%2C+CO"),
    ),
    Entry(
        when="Now",
        status="Available",
        columns=1,
        what="I’m looking for the next chapter: a team with a messy problem and room for one "
        "more builder. My favorite part is the start, when nobody has written any code yet.",
        here="This project started with a price list that has no coordinates, stations that are "
        "on it twice, and a road to Buffalo that cuts through Canada.",
        proof=("See the road to Buffalo", "/?start=Detroit%2C+MI&finish=Buffalo%2C+NY"),
    ),
]


def grid() -> dict:
    """The printed form and the line that the pen draws on it, in percent of the grid."""
    tall = 100 / len(ROWS)
    entries, pen, across = [], "", 0.0
    for entry in LOG:
        width = 100 * entry.columns / HOURS
        pen += f"{'V' if pen else 'M0 '}{(entry.row + 0.5) * tall}H{across + width:.2f}"
        entries.append({"entry": entry, "left": across, "width": width})
        across += width

    lines = "".join(f"M{100 * hour / HOURS:.2f} 0V100" for hour in range(HOURS + 1))
    lines += "".join(f"M0 {row * tall}H100" for row in range(len(ROWS) + 1))
    # Every hour is cut in quarters by ticks that hang from the line above, the middle one longer.
    ticks = "".join(
        f"M{100 * (hour + quarter / 4) / HOURS:.2f} {row * tall}v{length * tall}"
        for row in range(len(ROWS))
        for hour in range(HOURS)
        for quarter, length in ((1, 0.25), (2, 0.45), (3, 0.25))
    )
    return {"rows": ROWS, "entries": entries, "pen": pen, "lines": lines, "ticks": ticks}
