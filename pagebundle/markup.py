"""Inspect initial HTML. Script execution and external CSS are outside scope."""

from html.parser import HTMLParser
import re
from urllib.parse import urldefrag, urljoin

_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
_HIDE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*(?:!important\s*)?(?:;|$)", re.I)


class Markup(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.base = url
        self._base_seen = False
        self._open = []
        self.canonicals = []
        self.robots = []
        self.links = set()

    def handle_starttag(self, tag, attrs):
        attr = dict((k, v or "") for k, v in attrs)
        inert = tag in ("template", "noscript") or bool(self._open and self._open[-1][1])
        hidden = (inert or tag in ("head", "style", "script") or "hidden" in attr
                  or bool(self._open and self._open[-1][2]) or bool(_HIDE.search(attr.get("style", ""))))
        if tag not in _VOID:
            self._open.append((tag, inert, hidden))
        if inert:
            return
        href = attr.get("href", "").strip()
        if tag == "base" and href and not self._base_seen:
            self.base = urljoin(self.base, href)
            self._base_seen = True
        if tag == "link" and "canonical" in attr.get("rel", "").lower().split():
            self.canonicals.append(urljoin(self.base, href) if href else "")
        if tag == "meta" and attr.get("name", "").lower() == "robots":
            self.robots.append(attr.get("content", ""))
        if tag == "a" and href and not hidden:
            self.links.add(urldefrag(urljoin(self.base, href)).url)

    def handle_endtag(self, tag):
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i][0] == tag:
                del self._open[i:]
                break


def inspect_html(url, html, *, required=(), robots=()):
    doc = Markup(url)
    doc.feed(html)
    doc.close()
    problems = []
    if doc.canonicals != [url]:
        problems.append("canonical")
    for value in (*doc.robots, *robots):
        if set(re.split(r"[\s,]+", value.lower())) & {"noindex", "none"}:
            problems.append("robots")
            break
    expected = {urldefrag(urljoin(url, ref)).url for ref in required}
    if expected - doc.links:
        problems.append("missing-link")
    return problems
