# Renewal Orbit

A deadline engine for developers building subscription managers, small-business renewal trackers, and personal finance tools. Given a set of recurring obligations, it answers a deceptively hard question: which renewal notice windows intersect a calendar period?

January 31 must become February 29 in a leap year, but March should still be March 31. The engine calculates every occurrence directly from the original anchor rather than advancing from the last clamped date.

## Quickstart

Python 3.11+, with an installed operating-system time zone database. No Python runtime dependencies or network access.

```sh
python -m renewal_orbit --obligations examples/obligations.json \
  --from 2024-02-15 --through 2024-03-31
```

The synthetic example returns three windows:

| Obligation | Notice opens | Due |
|---|---|---|
| demo-annual | 2024-01-30 | 2024-02-29 |
| demo-monthly | 2024-02-19 | 2024-02-29 |
| demo-monthly | 2024-03-21 | 2024-03-31 |

The annual window is already open on February 15. No notice is actually sent. Output is deterministic JSON including occurrence number, time zone and whether each boundary falls within the queried period.

Install into a virtual environment with `python -m pip install .` (build tooling requires setuptools 77 or newer) and use the installed `renewal-orbit` command instead.

## Input contract

The JSON input is an array of objects:

```json
[
  {
    "id": "demo-service",
    "first_due": "2024-01-31",
    "interval_months": 1,
    "anchor": "day",
    "notice_days": 10,
    "timezone": "Asia/Kolkata"
  }
]
```

- IDs are unique, 1–80 ASCII letters, digits or `._:-`.
- `first_due` is a valid Gregorian date, formatted YYYY-MM-DD; recurrence begins at this date.
- `interval_months` accepts 1–120 months (12 = annually). Occurrence 0 is the first date.
- `anchor: "day"` clamps the original day number to each target month's length; it never changes the original anchor. `"end_of_month"` always selects the last day of a target month and requires a first due date at month end. For example, February 29 anchored as a day renews March 29; anchored at month end it renews March 31.
- `notice_days` is 0–732 calendar days. A notice window starts that many days before the due date and includes both endpoints. Zero means only the due day. Multiple overlapping windows are retained.
- `timezone` is a name available in the host's IANA time zone database. Missing zone data fails closed.

The same start/through dates are interpreted as **local calendar dates independently for every obligation**. A query never compares UTC instants or assumes midnight is universal. A due date after the query is returned when its notice window intersects the query. The query end and start are inclusive. There is no business-day or holiday adjustment.

## Library use

```python
from datetime import datetime, timezone
from renewal_orbit import due_on, load_obligation, local_date, forecast

raw = {
    "id": "example", "first_due": "2024-01-31",
    "interval_months": 1, "anchor": "day",
    "notice_days": 10, "timezone": "Asia/Kolkata"
}
ob = load_obligation(raw)
assert due_on(ob, 2).isoformat() == "2024-03-31"
assert local_date(datetime(2024, 3, 1, 0, 30, tzinfo=timezone.utc),
                  "America/New_York").isoformat() == "2024-02-29"
assert forecast([raw], "2024-02-19", "2024-02-19")["windows"][0]["due"] == "2024-02-29"
```

Use `local_date` if your application starts from an aware timestamp instead of a local date. It uses the host zone database, including its historical offset rules; those rules may vary with zone data version. It rejects naive datetime inputs.

## Validation and scope

Run `python -m unittest discover -s tests -v`. The CLI rejects duplicate JSON keys, invalid fields and duplicate IDs. Input is limited to two million bytes, 1,000 obligations and a query span of 1,830 days. The engine skips directly near the query rather than iterating from a historical anchor.

Version 0.1 supports monthly multiples only; it does not interpret contracts, changing due dates, holidays, business-day conventions, cancellations, grace periods, offsets at specific local times, currencies, invoices, payment execution, email, notifications or storage. Notice windows are caller-defined previews, not legal cancellation deadlines or financial advice. Always verify an actual contract separately. All examples are synthetic.

MIT licensed. See [CONTRIBUTING](CONTRIBUTING.md) and [SECURITY](SECURITY.md).
