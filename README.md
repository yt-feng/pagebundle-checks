# Pagebundle Checks

Check a collection of static pages before distribution. The Python package compares expected HTML with saved responses, validates required links and sitemap coverage, and checks localized JSON for missing fields or changed numbers. A separate byte-range helper lets you test seeking in small media assets.

The checks use the Python standard library and run offline. Python 3.10 or later is required.

## Run a check

Run the following from the repository root.

```sh
python3 -B -m pagebundle <<'JSON'
{
  "origin": "https://example.invalid",
  "pages": [
    {
      "path": "/",
      "status": 200,
      "body": "<link rel='canonical' href='/'><a href='/two/'>Next</a>",
      "links": ["/two/"]
    },
    {
      "path": "/two/",
      "status": 200,
      "body": "<link rel='canonical' href='/two/'><a href='/'>Home</a>",
      "links": ["/"]
    }
  ],
  "copies": [{"source": ["2.5%"], "localized": ["٢٫٥ ٪"]}]
}
JSON
```

This example returns `{"ok": true, "issues": []}`. Change the second page's link to see `page[1].missing-link`. Issue codes use zero-based positions. The command prints no page text and makes no network requests.

| Exit | Meaning |
| --- | --- |
| 0 | All checks passed |
| 1 | One or more checks failed |
| 2 | Invalid input or a limit exceeded |

The command accepts one UTF-8 JSON object on standard input, up to 16 MiB. Each page requires a distinct root-relative path, integer response status and HTML body. Supply the status observed before redirects. A page must return 200 and contain exactly one canonical link pointing to its own URL.

- Add `expected` to a page to require an exact string match with the rendered export.
- Add `links` to require specific root-relative links. Every listed target must also have a page snapshot. Declare both directions to test reciprocal navigation.
- Use the optional `robots` list for response-header directives. The parser also checks robots meta tags. It ignores inert templates, hidden elements and common inline hiding styles when collecting links. It does not execute scripts or evaluate stylesheets.
- Add `sitemap` at the top level to compare an XML URL set against all page paths. The reader allows up to 50,000 distinct entries and 8 MiB, and rejects foreign origins and document type declarations.
- Add `copies` to compare corresponding JSON fields, array lengths, blank values and numeric tokens. Unicode decimal digits and Arabic separators are normalized. Precision, sign, repeated values and percentage markers matter. These checks do not assess translation meaning.

## Use the library

```python
from pagebundle import byte_view, copy_issues, inspect_html

assert copy_issues({"n": "−25%"}, {"n": "-٢٥ ٪"}) == []
assert inspect_html("https://example.invalid/", "<p>Hello</p>") == ["canonical"]

part = byte_view(b"abcde", "bytes=1-3")
assert (part.status, part.body) == (206, b"bcd")
assert part.headers["Content-Range"] == "bytes 1-3/5"
```

`byte_view` handles one contiguous byte range over an uncompressed in-memory value. It supports suffix and open-ended ranges, strong entity tags, exact last-modified validators and HEAD responses. Multiple ranges fall back to the whole value. An unsatisfiable range returns 416.

Use `sitemap_paths(xml, origin, video=True)` to require a video extension on each URL. Call `check_bundle(document)` for the same page checks as the command. Both functions accept values already in memory.

## Run the tests

```sh
python3 -B -m unittest discover -s tests -v
```

The tests use synthetic snapshots and byte strings. The offline job uses read-only repository permissions.

## Compatibility checks

Run `python3 -B -m unittest test_compatibility test_contracts` to test the adapter
offline. The separate Compatibility workflow reads approved examples from a
single-repository GitHub App installation per profile. It checks the default
branch, selected branch heads and same-repository pull requests. It ignores
forks. Input files are data only. No external code runs, and the job keeps no
private files, caches or artifacts.

The owner can preview on the default branch or select `record` to add a check
to each tested revision. Each check covers only the selected library interface.
A changed reference fragment requires review. Identical results are not posted
twice. Scheduled checks require the repository variable `CONTRACT_CHECKS` to
equal `enabled`. Store each profile's client ID, private key, repository name,
numeric ID and JSON specification in repository secrets. Do not commit fixtures.

The adapter checks paired JSON dictionaries. A target dictionary can opt into
extra keys while preserving every source entry.
