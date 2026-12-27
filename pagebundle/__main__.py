"""Read one UTF-8 JSON bundle on standard input."""

import json
import sys
from xml.etree.ElementTree import ParseError

from .bundle import check_bundle


def main():
    limit = 16 * 1024 * 1024
    try:
        raw = sys.stdin.buffer.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Input too large")
        errors = check_bundle(json.loads(raw.decode("utf-8-sig")))
    except (TypeError, KeyError, ValueError, ParseError, AttributeError, RecursionError, OverflowError):
        print('{"ok":false,"issues":["invalid-input"]}')
        return 2
    print(json.dumps({"ok": not errors, "issues": errors}))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
