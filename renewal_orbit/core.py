"""Pure calendar calculations. No transfers, messages or external services."""
from __future__ import annotations
import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import re
from typing import Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_HORIZON_DAYS = 366 * 5
MAX_OBLIGATIONS = 1000
MAX_NOTICE_DAYS = 366 * 2
ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,80}\Z", re.ASCII)
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)


class OrbitError(ValueError):
    """Invalid obligation or query."""


def parse_date(value: object) -> date:
    if not isinstance(value, str) or not DATE_PATTERN.fullmatch(value):
        raise OrbitError("date must use YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise OrbitError("invalid calendar date") from exc


def zone(value: object) -> ZoneInfo:
    if not isinstance(value, str) or not value or len(value) > 100:
        raise OrbitError("zone must be an IANA time zone name")
    try:
        return ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError, OSError) as exc:
        raise OrbitError("unknown IANA time zone or unavailable system zone data") from exc


@dataclass(frozen=True)
class Obligation:
    obligation_id: str
    first_due: date
    interval_months: int
    anchor: str
    notice_days: int
    timezone: str


def load_obligation(raw: object) -> Obligation:
    fields = {"id", "first_due", "interval_months", "anchor", "notice_days", "timezone"}
    if not isinstance(raw, Mapping) or set(raw) != fields:
        raise OrbitError("obligation must contain exactly id, first_due, interval_months, anchor, notice_days, timezone")
    ident = raw["id"]
    if not isinstance(ident, str) or not ID_PATTERN.fullmatch(ident):
        raise OrbitError("id must contain 1–80 ASCII letters, digits or ._:-")
    first = parse_date(raw["first_due"])
    interval, notice = raw["interval_months"], raw["notice_days"]
    if type(interval) is not int or not 1 <= interval <= 120:
        raise OrbitError("interval_months must be integer 1–120")
    if type(notice) is not int or not 0 <= notice <= MAX_NOTICE_DAYS:
        raise OrbitError("notice_days must be integer 0–732")
    anchor = raw["anchor"]
    if anchor not in ("day", "end_of_month"):
        raise OrbitError("anchor must be day or end_of_month")
    if anchor == "end_of_month" and first.day != calendar.monthrange(first.year, first.month)[1]:
        raise OrbitError("end_of_month anchor requires an end-of-month first_due")
    if first.toordinal() <= notice:
        raise OrbitError("first notice would predate supported calendar")
    zone(raw["timezone"])
    return Obligation(ident, first, interval, anchor, notice, raw["timezone"])


def due_on(obligation: Obligation, occurrence: int) -> date:
    """Return occurrence indexed from zero, always recomputed from the first anchor."""
    if type(occurrence) is not int or occurrence < 0:
        raise OrbitError("occurrence must be a nonnegative integer")
    first = obligation.first_due
    absolute = (first.year - 1) * 12 + first.month - 1 + occurrence * obligation.interval_months
    year, month = divmod(absolute, 12)
    year, month = year + 1, month + 1
    if year > 9999:
        raise OrbitError("occurrence exceeds supported calendar")
    last = calendar.monthrange(year, month)[1]
    day = last if obligation.anchor == "end_of_month" else min(first.day, last)
    return date(year, month, day)


def local_date(instant: datetime, timezone: str) -> date:
    """Translate a timezone-aware instant to the obligation's local calendar date."""
    if not isinstance(instant, datetime) or instant.tzinfo is None or instant.utcoffset() is None:
        raise OrbitError("instant must be timezone-aware")
    try:
        return instant.astimezone(zone(timezone)).date()
    except (OverflowError, ValueError) as exc:
        raise OrbitError("instant conversion exceeds supported calendar") from exc


def forecast(raw: object, start: str, through: str) -> dict:
    """List notice windows intersecting inclusive local-date query [start, through]."""
    begin, end = parse_date(start), parse_date(through)
    if begin > end or (end - begin).days > MAX_HORIZON_DAYS:
        raise OrbitError("query must be ordered and span at most 1830 days")
    if not isinstance(raw, list) or len(raw) > MAX_OBLIGATIONS:
        raise OrbitError("obligations must be an array with at most 1000 records")
    obligations = [load_obligation(item) for item in raw]
    if len({item.obligation_id for item in obligations}) != len(obligations):
        raise OrbitError("duplicate obligation id")
    items = []
    for ob in obligations:
        # Jump directly near the first potentially intersecting due date.
        months = (begin.year - ob.first_due.year) * 12 + begin.month - ob.first_due.month
        occurrence = max(0, months // ob.interval_months - 1)
        # A due date greater than end + notice cannot intersect; clamp at date.max.
        last_due = date.fromordinal(min(date.max.toordinal(), end.toordinal() + ob.notice_days))
        while True:
            absolute = (ob.first_due.year - 1) * 12 + ob.first_due.month - 1 + occurrence * ob.interval_months
            if absolute > (9999 * 12 - 1):
                break
            due = due_on(ob, occurrence)
            if due > last_due:
                break
            opens = due - timedelta(days=ob.notice_days)
            if due >= begin and opens <= end:
                items.append({
                    "id": ob.obligation_id, "occurrence": occurrence,
                    "timezone": ob.timezone, "notice_open": opens.isoformat(),
                    "due": due.isoformat(),
                    "open_at_start": opens <= begin <= due,
                    "opens_in_query": begin <= opens <= end,
                    "due_in_query": begin <= due <= end,
                })
            occurrence += 1
    items.sort(key=lambda item: (item["notice_open"], item["due"], item["id"], item["occurrence"]))
    return {"type": "renewal_forecast", "date_semantics": "inclusive_local_calendar_dates",
            "start": begin.isoformat(), "through": end.isoformat(), "windows": items}
