"""Chilean RUT utilities (modulo-11 check digit). Pure code, never delegated to a model."""
from __future__ import annotations

import re

RUT_RE = re.compile(r"(?<![\d.])(\d{1,2}(?:\.?\d{3}){2})\s?-\s?([\dkK])(?![\w])")


def check_digit(number) -> str:
    total, mult = 0, 2
    for d in reversed(str(number)):
        total += int(d) * mult
        mult = mult + 1 if mult < 7 else 2
    r = 11 - total % 11
    return "K" if r == 10 else "0" if r == 11 else str(r)


def make_rut(number: int) -> str:
    return f"{number}-{check_digit(number)}"


def is_valid_rut(rut: str) -> bool:
    try:
        body, dv = rut.split("-")
        return check_digit(int(body)) == dv.upper()
    except (ValueError, AttributeError):
        return False


def split_ruts(text: str):
    """Return (valid RUTs found, text with every RUT-shaped token blanked out)."""
    found = []
    for m in RUT_RE.finditer(text):
        rut = f"{m.group(1).replace('.', '')}-{m.group(2).upper()}"
        if is_valid_rut(rut):
            found.append(rut)
    return found, RUT_RE.sub(" ", text)
