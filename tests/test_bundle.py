import json
import subprocess
import sys
import unittest

from pagebundle import (byte_view, check_bundle, copy_issues, inspect_html,
                        number_tokens, sitemap_paths)

ORIGIN = "https://example.invalid"
PAGE = '<link rel="canonical" href="/"><a href="/two/#part">Next</a>'
SECOND = '<link href="/two/" rel="canonical"><a href="/">Back</a>'


def sitemap(*paths):
    items = "".join(f"<url><loc>{ORIGIN}{p}</loc></url>" for p in paths)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>'


def sample():
    return {"origin": ORIGIN, "pages": [
        {"path": "/", "status": 200, "body": PAGE, "expected": PAGE, "links": ["/two/"]},
        {"path": "/two/", "status": 200, "body": SECOND, "links": ["/"]}],
        "sitemap": sitemap("/", "/two/"),
        "copies": [{"source": ["2.5%"], "localized": ["٢٫٥ ٪"]}]}


class CopyTests(unittest.TestCase):
    def test_digits_spacing_and_percent(self):
        self.assertEqual(number_tokens("-16.8% +25 7"), number_tokens("7 +٢٥ −١٦٫٨ ٪"))

    def test_repetition_sign_precision_percent(self):
        for candidate in ("-3.0%", "-3.0% -3%", "3.0% 3.0%", "-3.0 -3.0"):
            with self.subTest(candidate=candidate):
                self.assertIn("numbers", copy_issues("-3.0% -3.0%", candidate))

    def test_structural_loss(self):
        self.assertEqual(copy_issues({"a": [1, "x"]}, {"a": [1]}), ["length"])
        self.assertEqual(copy_issues({"a": True}, {"b": True}), ["keys"])
        self.assertEqual(copy_issues([1, "x"], [True, " "]), ["type", "presence"])
        self.assertEqual(copy_issues([2], [3]), ["value"])


class RangeTests(unittest.TestCase):
    def test_single_ranges(self):
        for request, expected in [("bytes=1-3", b"bcd"), ("bytes=-2", b"de"),
                                  ("bytes=3-", b"de"), ("bytes=4-50", b"e")]:
            response = byte_view(b"abcde", request)
            self.assertEqual((response.status, response.body), (206, expected))
            self.assertEqual(int(response.headers["Content-Length"]), len(expected))
        self.assertEqual(byte_view(b"abc", "bytes=1-").headers["Content-Range"], "bytes 1-2/3")

    def test_empty_and_impossible_ranges(self):
        for data, request in [(b"", "bytes=0-"), (b"a", "bytes=-0"), (b"aa", "bytes=9-")]:
            response = byte_view(data, request)
            self.assertEqual((response.status, response.body), (416, b""))
            self.assertEqual(response.headers["Content-Range"], f"bytes */{len(data)}")

    def test_full_response_fallback(self):
        self.assertEqual(byte_view(b"ab", "bytes=0-0,1-1").status, 200)
        self.assertEqual(byte_view(b"ab", "bytes=0-0", if_range='"b"', etag='"a"').status, 200)
        self.assertEqual(byte_view(b"ab", "bytes=0-0", if_range='W/"a"', etag='W/"a"').status, 200)
        self.assertEqual(byte_view(b"ab", "bytes=0-0", if_range='"a"', etag='"a"').status, 206)
        head = byte_view(b"ab", "bytes=0-0", head=True)
        self.assertEqual((head.status, head.body, head.headers["Content-Length"]), (200, b"", "2"))


class InventoryTests(unittest.TestCase):
    def test_order_and_duplicates(self):
        self.assertEqual(sitemap_paths(sitemap("/b", "/a"), ORIGIN), ("/b", "/a"))
        with self.assertRaises(ValueError):
            sitemap_paths(sitemap("/b", "/b"), ORIGIN)

    def test_origin_and_bounds(self):
        with self.assertRaises(ValueError):
            sitemap_paths(sitemap("/"), "https://other.invalid")
        with self.assertRaises(ValueError):
            sitemap_paths(sitemap("/a", "/b"), ORIGIN, max_entries=1)
        for doc in ('<!DOCTYPE urlset>' + sitemap("/"), sitemap("/#part"), sitemap("/a/../b")):
            with self.assertRaises(ValueError):
                sitemap_paths(doc, ORIGIN)

    def test_optional_media_tag(self):
        with self.assertRaises(ValueError):
            sitemap_paths(sitemap("/"), ORIGIN, video=True)
        media = '<v:video xmlns:v="http://www.google.com/schemas/sitemap-video/1.1"/>'
        self.assertEqual(sitemap_paths(sitemap("/").replace("</url>", media+"</url>"),
                                       ORIGIN, video=True), ("/",))


class HtmlTests(unittest.TestCase):
    def test_ignored_markup(self):
        doc = '<template>'+PAGE+'</template><div hidden><a href="/two/">x</a></div>'
        doc += '<article style="display: none"><a href="/two/">x</a></article>'
        self.assertEqual(inspect_html(ORIGIN+"/", doc, required=["/two/"]), ["canonical", "missing-link"])

    def test_directives_and_duplicate_canonical(self):
        self.assertEqual(inspect_html(ORIGIN+"/", PAGE, robots=["NoIndex,follow"]), ["robots"])
        self.assertEqual(inspect_html(ORIGIN+"/", PAGE+'<meta name=robots content=none>'), ["robots"])
        self.assertEqual(inspect_html(ORIGIN+"/", PAGE + PAGE), ["canonical"])

    def test_base_and_fragment(self):
        self.assertFalse(inspect_html(ORIGIN+"/", PAGE, required=["/two/"]))
        doc = '<base href="https://other.invalid/">' + PAGE
        self.assertEqual(inspect_html(ORIGIN+"/", doc, required=["/two/"]), ["canonical", "missing-link"])


class BundleTests(unittest.TestCase):
    def test_bidirectional_links(self):
        self.assertEqual(check_bundle(sample()), [])
        bundle = sample()
        bundle["pages"][1]["body"] = '<link rel="canonical" href="/two/">'
        self.assertEqual(check_bundle(bundle), ["page[1].missing-link"])

    def test_export_and_coverage(self):
        bundle = sample()
        bundle["pages"][0].update(expected="changed", status=302)
        bundle["pages"].pop()
        self.assertEqual(check_bundle(bundle), [
            "page[0].status", "page[0].content", "unverified-target", "sitemap-inventory"])

    def test_cli_exit_codes_and_redaction(self):
        for document, code in [(sample(), 0), ({"unexpected": "sensitive"}, 2),
                               ({**sample(), "copies": [{"source": "sensitive 9", "localized": "8"}]}, 1)]:
            run = subprocess.run([sys.executable, "-B", "-m", "pagebundle"],
                                 input=json.dumps(document), capture_output=True, text=True)
            self.assertEqual(run.returncode, code)
            self.assertNotIn("sensitive", run.stdout + run.stderr)
            self.assertEqual(json.loads(run.stdout)["ok"], code == 0)
