"""Compare localized JSON trees without retaining or printing their text."""

from collections import Counter
import math
import re
import unicodedata

_DECIMAL = re.compile(r"[+\-]?\d+(?:[.,]\d+)*(?:[ \t]*%)?")
_MARKS = str.maketrans("٫٬٪％−", ".,%%-")


def number_tokens(text):
    """Return a multiset, preserving sign, precision and percent markers."""
    normalized = "".join(
        str(unicodedata.decimal(ch)) if ch.isdecimal() else ch
        for ch in text.translate(_MARKS)
    )
    return Counter("".join(m.group().split()) for m in _DECIMAL.finditer(normalized))


def copy_issues(source, localized):
    """Compare keys, order, scalar types, text presence and numeric literals."""
    problems = []

    def compare(a, b):
        if type(a) is not type(b):
            problems.append("type")
        elif isinstance(a, dict):
            if a.keys() != b.keys():
                problems.append("keys")
            for name in a:
                if name in b:
                    compare(a[name], b[name])
        elif isinstance(a, list):
            if len(a) != len(b):
                problems.append("length")
            for left, right in zip(a, b):
                compare(left, right)
        elif isinstance(a, str):
            if bool(a.strip()) != bool(b.strip()):
                problems.append("presence")
            if number_tokens(a) != number_tokens(b):
                problems.append("numbers")
        elif isinstance(a, float) and not (math.isfinite(a) and math.isfinite(b)):
            problems.append("nonfinite")
        elif a != b:
            problems.append("value")

    compare(source, localized)
    return problems
