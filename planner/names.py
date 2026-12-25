"""Names of towns and states, and the ways people write them."""

import re
import unicodedata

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
# From before there were two-letter codes. People still write them.
OLD_SHORT_FORMS = {
    "ALA": "AL", "ARIZ": "AZ", "ARK": "AR", "CALIF": "CA", "COLO": "CO", "CONN": "CT",
    "DEL": "DE", "FLA": "FL", "ILL": "IL", "IND": "IN", "KANS": "KS", "MASS": "MA",
    "MICH": "MI", "MINN": "MN", "MISS": "MS", "MONT": "MT", "NEB": "NE", "NEBR": "NE",
    "NEV": "NV", "OKLA": "OK", "ORE": "OR", "PENNA": "PA", "TENN": "TN", "TEX": "TX",
    "WASH": "WA", "WIS": "WI", "WISC": "WI", "WYO": "WY",
}  # fmt: skip
NEXT_DOOR = {
    "CANADA", "MEXICO", "AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK",
    "YT", "ALBERTA", "BRITISH COLUMBIA", "MANITOBA", "NEW BRUNSWICK", "NEWFOUNDLAND",
    "NOVA SCOTIA", "ONTARIO", "PRINCE EDWARD ISLAND", "QUEBEC", "SASKATCHEWAN", "YUKON",
}  # fmt: skip

NICKNAMES = {
    "NYC": ("New York", "NY"), "NEWYORKCITY": ("New York", "NY"), "NY": ("New York", "NY"),
    "LA": ("Los Angeles", "CA"), "SF": ("San Francisco", "CA"), "DC": ("Washington", "DC"),
    "PHILLY": ("Philadelphia", "PA"), "VEGAS": ("Las Vegas", "NV"),
    "NOLA": ("New Orleans", "LA"), "OKC": ("Oklahoma City", "OK"),
    "SLC": ("Salt Lake City", "UT"), "KC": ("Kansas City", "MO"), "ATL": ("Atlanta", "GA"),
    "INDY": ("Indianapolis", "IN"), "JAX": ("Jacksonville", "FL"),
    "STPETE": ("Saint Petersburg", "FL"),
}  # fmt: skip
SHORT_FORMS = {
    "ST": "SAINT", "STE": "SAINTE", "FT": "FORT", "MT": "MOUNT",
    "N": "NORTH", "S": "SOUTH", "E": "EAST", "W": "WEST",
}  # fmt: skip

# Written out or cut short, these say the same in an address.
SAME_IN_AN_ADDRESS = {
    "AVENUE": "AVE", "BOULEVARD": "BLVD", "CIRCLE": "CIR", "COURT": "CT", "DRIVE": "DR",
    "EXPRESSWAY": "EXPY", "FORT": "FT", "FREEWAY": "FWY", "HIGHWAY": "HWY", "LANE": "LN",
    "MOUNT": "MT", "PARKWAY": "PKWY", "PLACE": "PL", "ROAD": "RD", "SAINT": "ST",
    "SQUARE": "SQ", "STREET": "ST", "TERRACE": "TER", "NORTH": "N", "SOUTH": "S",
    "EAST": "E", "WEST": "W", "NORTHEAST": "NE", "NORTHWEST": "NW", "SOUTHEAST": "SE",
    "SOUTHWEST": "SW",
}  # fmt: skip
SMALL_WORDS = {"THE", "OF", "AT", "IN", "AND", "NEAR"}


def _words(text: str) -> list[str]:
    """In capitals, without accents or apostrophes: 'Cañon' is CANON and 'O'Fallon' is OFALLON."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper()
    return re.findall(r"[A-Z0-9]+", re.sub(r"['`]|(?<=\b[A-Z])\.(?=[A-Z]\b)", "", text))


def normalise(city: str) -> str:
    """One spelling for each town, to look it up by.

    'St. Louis' and 'Saint Louis' come out the same, and so do 'McAllen' and 'Mc Allen'.
    """
    words = _words(city)
    if len(words) > 1 and words[0] == "THE":  # The Bronx, The Dalles
        del words[0]
    return "".join([*(SHORT_FORMS.get(word, word) for word in words[:-1]), *words[-1:]])


def beginning(typed: str) -> str:
    """The same for a name that is still being typed. In 'st.' the first word is finished."""
    if typed and not typed[-1].isalnum():
        return normalise(typed + " x")[:-1]
    return normalise(typed)


def nickname(city: str) -> tuple[str, str] | None:
    """The (town, state) that everybody means by NYC or L.A."""
    return NICKNAMES.get("".join(_words(city)))


def address_words(text: str) -> set[str]:
    """What an address says, however it is written."""
    return {SAME_IN_AN_ADDRESS.get(word, word) for word in _words(text)} - SMALL_WORDS


def state_code(text: str) -> str | None:
    """'TX', 'Texas' and 'Tex.' are all 'TX'."""
    name = " ".join(_words(text))
    return name if name in STATES else STATE_CODES.get(name) or OLD_SHORT_FORMS.get(name)


def split_state(text: str) -> tuple[str, str | None]:
    """'Dallas, TX', 'Dallas TX' and 'Dallas, Texas' all give ('Dallas', 'TX')."""
    text = text.strip(", ")
    if not state_code(text):  # or 'West Virginia' would be a town called West
        # From the left, because 'Virginia' is also the end of 'West Virginia'.
        for gap in re.finditer(r"[,\s]+", text):
            if code := state_code(text[gap.end() :]):
                return text[: gap.start()], code
    return text, None


def split_zip(text: str) -> tuple[str, str | None]:
    """'Dallas, TX 75201' gives ('Dallas, TX', '75201')."""
    match = re.fullmatch(r"(.*?)[,\s]*\b(\d{5})(?:-\d{4})?", text)
    return (match[1], match[2]) if match else (text, None)


def is_next_door(text: str) -> bool:
    """Whether this ends in Canada or Mexico, or one of Canada's provinces."""
    _, comma, last = text.rpartition(",")
    return bool(comma) and " ".join(_words(last)) in NEXT_DOOR
