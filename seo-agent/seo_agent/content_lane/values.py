"""Typed reading of a printed cell."""
import re
from decimal import Decimal, InvalidOperation

ABSENT = {"—", "–", "-", "N/A", "n/a"}       # how a table says "not offered"
_INT = re.compile(r"^(\d{1,3}(,\d{3})+|\d+)$")


class ValueError_(Exception):
    pass


def parse(text, kind):
    """Returns (value, absent). kind: int | number | text, with a trailing ? when the cell may say 'not offered'."""
    optional = kind.endswith("?")
    kind = kind.rstrip("?")
    text = text.strip()
    if text in ABSENT:
        if optional:
            return None, True
        raise ValueError_(f"the cell says {text!r} (not offered) but a value was expected")
    if kind == "int":
        if not _INT.match(text):
            raise ValueError_(f"{text!r} is not a whole number")
        return int(text.replace(",", "")), False
    if kind == "number":
        try:
            if not re.match(r"^[\d,]*\.?\d+$", text):
                raise InvalidOperation
            return float(Decimal(text.replace(",", ""))), False
        except InvalidOperation:
            raise ValueError_(f"{text!r} is not a number") from None
    if kind == "text":
        if not text:
            raise ValueError_("the cell is empty")
        return text, False
    raise ValueError_(f"unknown value type {kind!r}")
