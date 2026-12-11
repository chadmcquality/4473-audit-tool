"""FFL open-day calendar helpers for Brady / under-21 NICS delay windows.

ATF counts business days as days State offices are open (exclusive of the
NICS contact day). Store Settings → open_weekdays customize which weekdays
count (default Mon–Sat). Sundays/closed days never increment the counter.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Iterable, Optional, Sequence, Union

DateLike = Union[date, datetime, str]

# Monday=0 … Sunday=6 (datetime.date.weekday)
DEFAULT_OPEN_WEEKDAYS = (0, 1, 2, 3, 4, 5)  # Mon–Sat

WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def normalize_open_weekdays(raw) -> tuple[int, ...]:
    """Accept list/tuple of ints or names; return sorted unique 0–6."""
    if raw is None or raw == "":
        return DEFAULT_OPEN_WEEKDAYS
    out = set()
    if isinstance(raw, (list, tuple, set)):
        items = list(raw)
    else:
        items = str(raw).replace(";", ",").split(",")
    name_map = {n.lower(): i for i, n in enumerate(WEEKDAY_NAMES)}
    name_map.update({
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
        "m": 0, "t": 1, "w": 2, "r": 3, "f": 4, "s": 5, "u": 6,
    })
    for item in items:
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            if 0 <= item <= 6:
                out.add(item)
            continue
        s = str(item).strip()
        if not s:
            continue
        if s.isdigit():
            v = int(s)
            if 0 <= v <= 6:
                out.add(v)
            continue
        low = s.lower()
        if low in name_map:
            out.add(name_map[low])
        elif low[:3] in name_map:
            out.add(name_map[low[:3]])
    if not out:
        return DEFAULT_OPEN_WEEKDAYS
    return tuple(sorted(out))


def open_weekdays_from_settings(settings: dict | None) -> tuple[int, ...]:
    settings = settings or {}
    return normalize_open_weekdays(settings.get("open_weekdays", DEFAULT_OPEN_WEEKDAYS))


def parse_date(value: DateLike) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip().split()[0]
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def is_open_day(d: date, open_weekdays: Sequence[int] = DEFAULT_OPEN_WEEKDAYS) -> bool:
    return d.weekday() in set(open_weekdays)


def next_open_day(d: date, open_weekdays: Sequence[int] = DEFAULT_OPEN_WEEKDAYS) -> date:
    """First open day on or after d."""
    cur = d
    for _ in range(370):
        if is_open_day(cur, open_weekdays):
            return cur
        cur += timedelta(days=1)
    return d


def add_open_days(
    start: date,
    n: int,
    open_weekdays: Sequence[int] = DEFAULT_OPEN_WEEKDAYS,
) -> date:
    """Advance n open days after start (start itself is not counted)."""
    if n <= 0:
        return start
    cur = start
    counted = 0
    for _ in range(370):
        cur += timedelta(days=1)
        if is_open_day(cur, open_weekdays):
            counted += 1
            if counted >= n:
                return cur
    return cur


def transfer_allowed_date(
    contact_date: DateLike,
    required_open_days: int,
    open_weekdays: Sequence[int] = DEFAULT_OPEN_WEEKDAYS,
) -> Optional[date]:
    """
    Earliest calendar date a firearm may be transferred after a delay window.

    Counts `required_open_days` open days after the NICS contact date
    (exclusive of contact day), then allows transfer on the next open day
    after that Nth open day elapses.

    Examples (Mon–Sat open):
      Mon contact, 3 days → Tue1 Wed2 Thu3 → Fri allowed
      Thu contact, 3 days, Sun closed → Fri1 Mon2 Tue3 → Wed allowed
      Mon contact, 10 days → … → day after 10th open day
    """
    start = parse_date(contact_date)
    if not start:
        return None
    nth = add_open_days(start, required_open_days, open_weekdays)
    # Transfer allowed the calendar day after the Nth open day elapses,
    # skipping closed days so the allowed date is itself an open day.
    allowed = nth + timedelta(days=1)
    return next_open_day(allowed, open_weekdays)


def standard_brady_allowed_date(
    contact_date: DateLike,
    open_weekdays: Sequence[int] = DEFAULT_OPEN_WEEKDAYS,
) -> Optional[date]:
    return transfer_allowed_date(contact_date, 3, open_weekdays)


def under21_additional_delay_allowed_date(
    contact_date: DateLike,
    open_weekdays: Sequence[int] = DEFAULT_OPEN_WEEKDAYS,
) -> Optional[date]:
    """10 open days from initial NICS contact (BSCA / 27 CFR 478.102)."""
    return transfer_allowed_date(contact_date, 10, open_weekdays)


def open_days_label(open_weekdays: Iterable[int]) -> str:
    days = normalize_open_weekdays(list(open_weekdays))
    return ", ".join(WEEKDAY_NAMES[i] for i in days)
