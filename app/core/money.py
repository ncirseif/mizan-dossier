"""Money helpers. All amounts are integer millimes (1 TND = 1000 millimes). Owner: A.

parse_tnd("1 191,000") -> 1191000      format_tnd(1191000) -> "1 191,000"
"""
from __future__ import annotations

import re

_SPACES = re.compile(r"[\s  ']")


class AmountFormatError(ValueError):
    pass


def parse_tnd(text: str | int | None) -> int:
    """Parse a TND amount written the Tunisian/French way into millimes.

    Accepted: "1 191,000", "1191,000", "1191.000", "1.191,000", "596", "596,5", "-12,000", "1 191,000 TND".
    Rejected (AmountFormatError): empty, letters, more than 3 decimals, ambiguous "1,191" with no decimal part
    of 3 digits and no other separator... we treat a single separator followed by exactly 3 digits as DECIMAL
    (Tunisian amounts always show 3 decimals), e.g. "1,191" -> 1.191 TND = 1191 millimes.
    """
    if text is None:
        raise AmountFormatError("montant vide")
    if isinstance(text, int):
        return text * 1000
    s = _SPACES.sub("", str(text)).upper().replace("TND", "").replace("DT", "").strip()
    if not s:
        raise AmountFormatError("montant vide")
    neg = s.startswith("-")
    s = s.lstrip("+-")
    if not re.fullmatch(r"[0-9.,]+", s):
        raise AmountFormatError(f"format monétaire non reconnu: {text!r}")
    seps = [c for c in s if c in ".,"]
    if not seps:
        intpart, dec = s, ""
    elif len(set(seps)) == 2:
        # both separators: the LAST one is the decimal separator, the other is thousands
        dec_sep = s[max(s.rfind("."), s.rfind(","))]
        th_sep = "," if dec_sep == "." else "."
        if s.count(dec_sep) != 1:
            raise AmountFormatError(f"format monétaire ambigu: {text!r}")
        intpart, dec = s.replace(th_sep, "").split(dec_sep)
    else:
        sep = seps[0]
        parts = s.split(sep)
        if len(parts) == 2:
            intpart, dec = parts
        else:
            # "1.191.000" -> thousands separators only
            if all(len(p) == 3 for p in parts[1:]):
                intpart, dec = "".join(parts), ""
            else:
                raise AmountFormatError(f"format monétaire ambigu: {text!r}")
    if not intpart:
        intpart = "0"
    if len(dec) > 3:
        raise AmountFormatError(f"plus de 3 décimales: {text!r}")
    value = int(intpart) * 1000 + int((dec or "0").ljust(3, "0"))
    return -value if neg else value


def format_tnd(millimes: int | None, with_currency: bool = False) -> str:
    """1191000 -> '1 191,000' (narrow no-break space as thousands separator)."""
    if millimes is None:
        return "—"
    sign = "-" if millimes < 0 else ""
    m = abs(int(millimes))
    whole, dec = divmod(m, 1000)
    whole_s = f"{whole:,}".replace(",", " ")
    out = f"{sign}{whole_s},{dec:03d}"
    return f"{out} TND" if with_currency else out
