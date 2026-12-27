"""Bounded parsing for one origin and one sitemap URL set."""

from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

_MAP = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_VIDEO = "{http://www.google.com/schemas/sitemap-video/1.1}"


def origin_key(url):
    parts = urlsplit(url)
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or parts.username is not None or parts.password is not None
            or parts.port == 0 or parts.path not in ("", "/") or parts.query or parts.fragment
            or any(char.isspace() or char in "\\?#" for char in url)):
        raise ValueError("Invalid origin")
    return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def sitemap_paths(xml, origin, *, max_entries=50000, video=False):
    """Validate UTF-8 XML and return unique same-origin paths in document order."""
    site = origin_key(origin)
    raw = xml.encode() if isinstance(xml, str) else xml
    if len(raw) > 8_388_608 or b"\0" in raw or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise ValueError("Unsupported or oversized XML")
    root = ElementTree.fromstring(raw.decode("utf-8-sig"))
    if root.tag != _MAP + "urlset" or not 1 <= len(root) <= max_entries:
        raise ValueError("Invalid sitemap root or item count")
    result = {}
    for entry in root:
        locs = entry.findall(_MAP + "loc")
        if entry.tag != _MAP + "url" or len(locs) != 1 or len(locs[0]):
            raise ValueError("Expected one location per URL")
        value = (locs[0].text or "").strip()
        url = urlsplit(value)
        if ("#" in value or "\\" in value or any(c.isspace() for c in value)
                or origin_key(urlunsplit((url.scheme, url.netloc, "", "", ""))) != site):
            raise ValueError("Unexpected sitemap location")
        if video and entry.find(_VIDEO + "video") is None:
            raise ValueError("Missing media extension")
        path = urlunsplit(("", "", url.path or "/", url.query, ""))
        if path in result or path.startswith("//") or set(url.path.split("/")) & {".", ".."}:
            raise ValueError("Duplicate or ambiguous path")
        result[path] = None
    return tuple(result)
