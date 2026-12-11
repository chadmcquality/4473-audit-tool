"""
Offline spell-check helper.
Uses pyspellchecker (local dictionary, no network calls) with a whitelist
of real place names (AZ cities/counties) so legitimate words aren't flagged.
For place-of-birth and city checks, a US cities dataset (18,720 entries)
is used so real city names anywhere in the US are recognized, eliminating
the vast majority of false positives.
"""

import re
import json
from pathlib import Path
from spellchecker import SpellChecker

_spell = SpellChecker()

# Load the US cities dataset bundled with the app.
_US_CITIES: set = set()
_cities_path = Path(__file__).parent.parent / "config" / "us_cities.json"
if not _cities_path.exists():
    # PyInstaller frozen path
    import sys
    _cities_path = Path(getattr(sys, "_MEIPASS", "")) / "config" / "us_cities.json"
try:
    with open(_cities_path) as _f:
        _US_CITIES = {c.upper() for c in json.load(_f)}
    # Also add each individual word from multi-word city names so that
    # "LAS VEGAS" being in the set also protects "LAS" and "VEGAS" from
    # being flagged when they appear as part of a city name in a text field.
    # Without this, re.findall splits "LAS VEGAS, NV" into ["LAS","VEGAS","NV"]
    # and "LAS" alone fails the English dictionary check.
    _CITY_WORDS: set = set()
    for _c in _US_CITIES:
        if " " in _c:
            for _w in _c.split():
                _CITY_WORDS.add(_w)
    _US_CITIES |= _CITY_WORDS
except Exception:
    _US_CITIES = set()

# Load US counties (3,000+ entries) for county field spell checking.
_US_COUNTIES: set = set()
_counties_path = Path(__file__).parent.parent / "config" / "us_counties.json"
if not _counties_path.exists():
    import sys as _sys2
    _counties_path = Path(getattr(_sys2, "_MEIPASS", "")) / "config" / "us_counties.json"
try:
    with open(_counties_path) as _f2:
        _US_COUNTIES = {c.upper() for c in json.load(_f2)}
    _COUNTY_WORDS: set = set()
    for _c in _US_COUNTIES:
        if " " in _c:
            for _w in _c.split():
                _COUNTY_WORDS.add(_w)
    _US_COUNTIES |= _COUNTY_WORDS
except Exception:
    _US_COUNTIES = set()

# Every valid USPS state code -- never a misspelling.
_US_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC",
}


def find_misspellings(text: str, whitelist: list[str]) -> list[str]:
    """
    Return a list of words in `text` that appear misspelled.
    Excludes: whitelist words, valid USPS state codes, US city names,
    and pure non-alphabetic tokens.
    """
    if not text:
        return []

    whitelist_set = {w.upper() for w in whitelist}
    for w in whitelist:
        for part in w.upper().split():
            whitelist_set.add(part)
    whitelist_set |= _US_STATE_CODES
    whitelist_set |= _US_CITIES
    whitelist_set |= _US_COUNTIES

    words = re.findall(r"[A-Za-z]+", text)
    candidates = [
        w for w in words
        if len(w) > 1 and w.upper() not in whitelist_set
    ]
    if not candidates:
        return []

    unknown = _spell.unknown([w.lower() for w in candidates])
    return [w for w in candidates if w.lower() in unknown]
