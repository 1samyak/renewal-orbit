from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from .core import OrbitError, forecast

MAX_INPUT_BYTES = 2_000_000


def strict_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise OrbitError("duplicate JSON key")
        obj[key] = value
    return obj


def main(argv=None):
    parser = argparse.ArgumentParser(description="Forecast local renewal notice windows")
    parser.add_argument("--obligations", type=Path, required=True)
    parser.add_argument("--from", dest="start", required=True)
    parser.add_argument("--through", required=True)
    args = parser.parse_args(argv)
    try:
        with args.obligations.open("rb") as stream:
            source = stream.read(MAX_INPUT_BYTES + 1)
        if len(source) > MAX_INPUT_BYTES:
            raise OrbitError("input exceeds 2,000,000 bytes")
        raw = json.loads(source.decode("utf-8"), object_pairs_hook=strict_object)
        output = forecast(raw, args.start, args.through)
    except (OrbitError, OSError, UnicodeError, ValueError, RecursionError) as exc:
        detail = str(exc) if isinstance(exc, OrbitError) else "unable to read valid JSON"
        print(f"renewal-orbit: {detail}", file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2))
    return 0
