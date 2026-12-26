import re

from django import template
from django.utils.html import format_html

from ..reasons import gallons

register = template.Library()
register.filter(gallons)

EXIT = r"\bEX(?:ITS?)?\s+([0-9]+(?:\s?-?[A-Z]\b)?)"


@register.filter
def pump_price(dollars) -> str:
    """$3.07⁹, the way American stations write it, with the last tenth of a cent raised."""
    whole = f"{dollars:.3f}"
    return format_html("${}<sup>{}</sup>", whole[:-1], whole[-1])


@register.filter
def rounded(number: float, digits: int) -> float:
    """The way the API does it. floatformat makes 2795.5 of 2795.45, and Python 2795.4."""
    return round(number, digits)


@register.filter
def ordinal_word(number: int) -> str:
    """'an eighth', for a sentence about one stop more."""
    words = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth"]
    if number > len(words):
        return "one more"
    return f"{'an' if number == 8 else 'a'} {words[number - 1]}"


@register.filter
def exit_number(address: str) -> str:
    """'I-44, EXIT 283 & US-69' gives '283'."""
    match = re.search(EXIT, address, re.I)
    return match[1].upper() if match else ""


@register.filter
def without_exit(address: str) -> str:
    """'I-44, EXIT 283 & US-69' gives 'I-44 & US-69'."""
    return re.sub(r",?\s*" + EXIT, "", address, flags=re.I).strip(" ,&")
