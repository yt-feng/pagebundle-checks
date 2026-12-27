"""Serve a single requested range from an in-memory byte string."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class ByteView:
    status: int
    headers: dict[str, str]
    body: bytes


def byte_view(data, requested=None, *, if_range=None, etag=None, modified=None, head=False):
    """Return a full, partial or unsatisfiable identity-encoded response."""
    if not isinstance(data, bytes):
        raise TypeError("Expected bytes")
    n = len(data)
    fields = {"Accept-Ranges": "bytes", "Content-Length": str(n)}
    if etag:
        fields["ETag"] = etag
    if modified:
        fields["Last-Modified"] = modified
    whole = ByteView(200, fields, b"" if head else data)
    if head or not requested or len(requested) > 128:
        return whole
    if if_range is not None:
        strong_match = bool(etag) and not etag.startswith("W/") and if_range == etag
        date_match = bool(modified) and if_range == modified
        if not (strong_match or date_match):
            return whole
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", requested.strip(), re.I)
    if not match or not any(match.groups()):
        return whole
    left, right = match.groups()
    if left:
        start = int(left)
        stop = min(n, int(right) + 1) if right else n
    else:
        start = max(0, n - int(right))
        stop = n
    if start >= stop:
        fields.update({"Content-Range": f"bytes */{n}", "Content-Length": "0"})
        return ByteView(416, fields, b"")
    fields.update({"Content-Range": f"bytes {start}-{stop - 1}/{n}",
                   "Content-Length": str(stop - start)})
    return ByteView(206, fields, data[start:stop])
