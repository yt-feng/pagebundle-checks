import unittest
from compatibility import parse
from contracts import check_contract


class DictionaryTests(unittest.TestCase):
    def test_extension_must_preserve_required_keys(self):
        pair = dict(source='a', target='b')
        docs = dict(a='{"v": "5%"}', b='{"v": "٥٪", "alt": "yes"}')
        spec = {'pairs': [pair]}
        self.assertFalse(check_contract(docs, spec, parse))
        pair['extensible'] = True
        self.assertTrue(check_contract(docs, spec, parse))
        for value in ['{}', '{"v":" "}', '{"v": "6%"}', '{"v": true}', '{"w": "5%"}']:
            self.assertFalse(check_contract(dict(docs, b=value), spec, parse))
