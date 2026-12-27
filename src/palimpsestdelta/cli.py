"""Command line interface; output is generated only after both inputs validate."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__, CompareError, compare_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare local JSON record snapshots.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("before", help="earlier JSON file")
    parser.add_argument("after", help="later JSON file")
    parser.add_argument("--id-field", default="id")
    parser.add_argument("--fail-on-change", action="store_true",
                        help="exit 1 on differences; invalid input always exits 2")
    args = parser.parse_args(argv)
    try:
        result = compare_files(args.before, args.after, id_field=args.id_field)
    except CompareError as exc:
        print(f"palimpsestdelta: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return int(args.fail_on_change and bool(result["records"]))


if __name__ == "__main__":
    raise SystemExit(main())
