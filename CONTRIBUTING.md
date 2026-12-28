# Contributing

Please reproduce changes with synthetic dates and include a regression test. Explain date, leap-year, and time-zone semantics explicitly. Preserve the original recurrence anchor; do not add network services or notification side effects to the calendar core.

Run `python -m unittest discover -s tests -v` and the README example before submitting. Only contribute material you have the right to license under MIT. Never include private contracts, provider credentials, or consumer records.
