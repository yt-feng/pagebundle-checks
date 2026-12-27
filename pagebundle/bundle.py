"""Compare page snapshots with an expected export and its navigation graph."""

from urllib.parse import urlsplit

from .inventory import origin_key, sitemap_paths
from .markup import inspect_html
from .copycheck import copy_issues


def _path(value):
    if not isinstance(value, str):
        raise ValueError("Expected a path")
    parts = urlsplit(value)
    if (not value.startswith("/") or value.startswith("//") or "#" in value
            or "\\" in value or any(c.isspace() for c in value)
            or parts.scheme or parts.netloc or set(parts.path.split("/")) & {".", ".."}):
        raise ValueError("Expected a root-relative path")
    return value


def check_bundle(bundle):
    """Return issue codes and page ordinals without logging input values."""
    if type(bundle) is not dict or set(bundle) - {"origin", "pages", "sitemap", "copies"}:
        raise ValueError("Invalid bundle")
    origin = bundle["origin"]
    origin_key(origin)
    pages = bundle["pages"]
    if not isinstance(pages, list) or not pages:
        raise ValueError("Expected at least one page")
    seen, references = set(), set()
    issues = []
    for i, page in enumerate(pages):
        if type(page) is not dict or set(page) - {"path", "body", "status", "expected", "links", "robots"}:
            raise ValueError("Invalid page")
        path = _path(page["path"])
        if path in seen:
            raise ValueError("Duplicate page")
        seen.add(path)
        body, status = page["body"], page["status"]
        if type(status) is not int or not isinstance(body, str):
            raise ValueError("Expected status and text")
        if status != 200:
            issues.append(f"page[{i}].status")
        if "expected" in page and body != page["expected"]:
            issues.append(f"page[{i}].content")
        links = page.get("links", [])
        robots = page.get("robots", [])
        if not isinstance(links, list) or not isinstance(robots, list) or not all(isinstance(s, str) for s in robots):
            raise ValueError("Expected lists of links and robots directives")
        references.update(_path(link) for link in links)
        for code in inspect_html(origin.rstrip("/") + path, body, required=links, robots=robots):
            issues.append(f"page[{i}].{code}")
    if references - seen:
        issues.append("unverified-target")
    if "sitemap" in bundle and set(sitemap_paths(bundle["sitemap"], origin)) != seen:
        issues.append("sitemap-inventory")
    copies = bundle.get("copies", [])
    if not isinstance(copies, list):
        raise ValueError("Expected a list of localized pairs")
    for i, pair in enumerate(copies):
        if type(pair) is not dict or set(pair) != {"source", "localized"}:
            raise ValueError("Invalid pair")
        issues.extend(f"copy[{i}].{code}" for code in copy_issues(pair["source"], pair["localized"]))
    return issues
