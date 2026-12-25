"""Glosa parsing: normalisation, folio mentions, fuzzy customer name."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_SUFFIX = {"SA", "LTDA", "SPA", "EIRL", "CIA", "Y", "DE", "LIMITADA"}
FOLIO_RE = re.compile(
    r"(?:\b(?:FACTURAS?|FACT|FAC|FOLIOS?|FCT)\b|\bF(?=\d|\s))\.?\s*(?:NRO|NO|N|#)?\s*\.?\s*"
    r"(\d{3,7}(?:(?:\s*(?:,|-|/|Y|E|&)\s*|\s+)\d{3,7})*)")


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9#,/&\-. ]", " ", t)).strip()


def core_name(name: str) -> str:
    toks = re.sub(r"[^A-Z0-9 ]", " ", normalize(name)).split()
    return " ".join(t for t in toks if t not in _SUFFIX)


def extract_folios(text_without_ruts: str) -> list:
    out = []
    for m in FOLIO_RE.finditer(text_without_ruts):
        for n in re.findall(r"\d{3,7}", m.group(1)):
            if int(n) not in out:
                out.append(int(n))
    return out


def name_score(glosa: str, core: str, min_prefix: int) -> float:
    """How much of the customer's name shows up in the glosa.

    Banks truncate names, so the longest *prefix* of the name found verbatim is the main signal;
    a longest-common-substring fallback (discounted) tolerates a typo in the middle.
    """
    n = len(core)
    if n == 0:
        return 0.0
    lo = min(min_prefix, n)
    for k in range(n, lo - 1, -1):
        if core[:k] in glosa:
            return k / n
    m = SequenceMatcher(None, glosa, core, autojunk=False).find_longest_match(0, len(glosa), 0, n)
    return 0.9 * m.size / n if m.size >= lo else 0.0
