"""Names of towns and states, and the ways people write them."""

import re

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
STATE_CODES = {name.upper(): code for code, name in STATES.items()}
SHORT_FORMS = {"ST": "SAINT", "STE": "SAINTE", "FT": "FORT", "MT": "MOUNT"}


def normalise(city: str) -> str:
    """'St. Louis' and 'Saint Louis' should be the same town."""
    city = re.sub(r"[.'`’]", "", city.upper())
    words = re.sub(r"[-/\s]+", " ", city).split()
    if len(words) > 1:
        words[0] = SHORT_FORMS.get(words[0], words[0])
    return " ".join(words)


def split_state(text: str) -> tuple[str, str | None]:
    """'Dallas, TX', 'Dallas TX' and 'Dallas, Texas' all give ('Dallas', 'TX')."""
    text = re.sub(r"\s+\d{5}(-\d{4})?$", "", text)  # 'Dallas, TX 75201'
    for mark in (",", " "):
        head, _, tail = text.rpartition(mark)
        tail = tail.replace(".", "").strip().upper()
        code = tail if tail in STATES else STATE_CODES.get(tail)
        if head and code:
            return head.strip(), code
    return text, None
