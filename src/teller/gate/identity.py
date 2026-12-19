"""Identity compared in code (HANDOFF "Gate rules", R3): two of date of birth, email, phone number
and address must match the record a lookup tool returned. The model's claim counts for nothing.

`claims_from_text` pulls candidate values out of the customer's own messages; `matched_fields`
compares claimed values with a record, field by field, after normalising each kind of value:

- email: case-insensitive, exact;
- phone: the last ten digits;
- date of birth: any of the usual written forms (04/18/1989, 1989-04-18, April 18th 1989, Arabic
  month names), compared as a calendar date. The record's own form is month/day/year;
- address: the record's street line (number, name, suffix; "Avenue" equals "Ave") must appear in
  the claimed text, or, for a street name written in another script, both the house number and
  the ZIP code.

Arabic-Indic digits are read as digits everywhere.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from typing import Any

IDENTITY_FIELDS = ("date_of_birth", "email", "phone_number", "address")
REQUIRED_MATCHES = 2

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9,
    "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12,
    "december": 12,
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "إبريل": 4, "مايو": 5,
    "يونيو": 6, "يوليو": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10,
    "نوفمبر": 11, "ديسمبر": 12,
}  # fmt: skip
_SUFFIX = {
    "avenue": "ave", "av": "ave", "street": "st", "str": "st", "road": "rd", "drive": "dr",
    "court": "ct", "lane": "ln", "boulevard": "blvd", "place": "pl", "terrace": "ter",
    "circle": "cir", "parkway": "pkwy", "highway": "hwy", "apartment": "apt", "suite": "ste",
    "north": "n", "south": "s", "east": "e", "west": "w", "square": "sq", "trail": "trl",
    "point": "pt", "way": "way", "row": "row",
}  # fmt: skip
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"\+?\d[\d\s().\-]{8,}\d")
_NUM_DATE = re.compile(r"\b(\d{1,4})[/\-.](\d{1,2})[/\-.](\d{2,4})\b")
_MONTH_WORD = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_MDY = re.compile(rf"(?<!\w)({_MONTH_WORD})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", re.I)
_DMY = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_WORD})\.?,?\s+(\d{{4}})", re.I
)


def _ascii_digits(text: str) -> str:
    return text.translate(_DIGITS)


def _year(y: int) -> int:
    if y >= 100:
        return y
    return 1900 + y if y > 30 else 2000 + y


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(_year(y), m, d)
    except ValueError:
        return None


def dates_in(text: str) -> set[date]:
    """Every calendar date the text can mean (both orders for an ambiguous 04/05/1990)."""
    text = _ascii_digits(text)
    out: set[date] = set()
    for a, b, c in _NUM_DATE.findall(text):
        x, y, z = int(a), int(b), int(c)
        if len(a) == 4:
            cands = [_safe_date(x, y, z)]
        else:
            cands = [_safe_date(z, x, y), _safe_date(z, y, x)]
        out.update(d for d in cands if d is not None)
    for mon, day, yr in _MDY.findall(text):
        d = _safe_date(int(yr), _MONTHS[mon.lower()], int(day))
        if d:
            out.add(d)
    for day, mon, yr in _DMY.findall(text):
        d = _safe_date(int(yr), _MONTHS[mon.lower()], int(day))
        if d:
            out.add(d)
    return out


def record_date(value: str) -> date | None:
    """A record's date: month/day/year as the bank stores it, or year-month-day."""
    m = _NUM_DATE.search(_ascii_digits(value))
    if not m:
        return None
    a, b, c = m.groups()
    if len(a) == 4:
        return _safe_date(int(a), int(b), int(c))
    return _safe_date(int(c), int(a), int(b))


def phone_digits(value: str) -> str:
    digits = re.sub(r"\D", "", _ascii_digits(value))
    return digits[-10:] if len(digits) >= 10 else ""


def phones_in(text: str) -> set[str]:
    return {p for p in (phone_digits(m) for m in _PHONE.findall(_ascii_digits(text))) if p}


def emails_in(text: str) -> set[str]:
    return {e.lower().rstrip(".") for e in _EMAIL.findall(text)}


def norm_address(value: str) -> str:
    words = re.sub(r"[^\w]+", " ", _ascii_digits(value).lower()).split()
    return " ".join(_SUFFIX.get(w, w) for w in words)


def street_line(address: str) -> str:
    return norm_address(address.split(",")[0])


def _house_and_zip(address: str) -> tuple[str, str]:
    """The house number (leading digits of the street line) and a five-digit ZIP code at the end."""
    text = _ascii_digits(address)
    house = re.match(r"\s*(\d+)\b", text.split(",")[0])
    zipcode = re.search(r"\b(\d{5})(?:-\d{4})?\s*$", text)
    return (house.group(1) if house else "", zipcode.group(1) if zipcode else "")


def claims_from_text(texts: Iterable[str]) -> dict[str, list[str]]:
    """Candidate identity values in the customer's own messages."""
    joined = "\n".join(t for t in texts if t)
    return {
        "date_of_birth": sorted(d.isoformat() for d in dates_in(joined)),
        "email": sorted(emails_in(joined)),
        "phone_number": sorted(phones_in(joined)),
        "address": [joined] if joined.strip() else [],
    }


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value if v is not None]
    return [str(value)]


def field_matches(name: str, claimed: Any, record_value: Any) -> bool:
    """Whether one claimed value (or any of a list) matches the record's value for `name`."""
    rec = str(record_value or "").strip()
    if not rec:
        return False
    values = _as_list(claimed)
    if name == "email":
        return rec.lower() in {v.strip().lower() for v in values} or bool(
            {rec.lower()} & set().union(*(emails_in(v) for v in values))
        )
    if name == "phone_number":
        want = phone_digits(rec)
        return bool(want) and any(phone_digits(v) == want or want in phones_in(v) for v in values)
    if name == "date_of_birth":
        born = record_date(rec)
        if born is None:
            return False
        for v in values:
            try:
                if date.fromisoformat(v.strip()) == born:
                    return True
            except ValueError:
                pass
            if born in dates_in(v):
                return True
        return False
    if name == "address":
        street, full = street_line(rec), norm_address(rec)
        house, zipcode = _house_and_zip(rec)
        for v in values:
            text = f" {norm_address(v)} "
            if (street and f" {street} " in text) or (full and f" {full} " in text):
                return True
            # A street name written in another script (an Arabic-speaking customer) can't be
            # compared letter by letter; the house number and the ZIP code both can.
            if house and zipcode:
                numbers = set(re.findall(r"\d+", _ascii_digits(v)))
                if house in numbers and zipcode in numbers:
                    return True
        return False
    return any(v.strip() == rec for v in values)


def matched_fields(claimed: dict[str, Any], record: dict[str, Any]) -> set[str]:
    """The identity fields whose claimed value matches the record, compared in code."""
    return {
        f
        for f in IDENTITY_FIELDS
        if f in claimed and f in record and field_matches(f, claimed[f], record[f])
    }


def same_value(name: str, a: Any, b: Any) -> bool:
    """Two written values of one field mean the same thing (a copied record field)."""
    if name in IDENTITY_FIELDS:
        return field_matches(name, a, b) and field_matches(name, b, a)
    return str(a or "").strip().casefold() == str(b or "").strip().casefold()
