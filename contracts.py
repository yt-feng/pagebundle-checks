"""Verify pairs of JSON dictionaries with the public copy checker."""
from pagebundle import copy_issues

CHECK_NAME = 'Pagebundle / localized copy'
SCOPE = ('Checks required strings, key coverage and numeric literals. '
         'Extra top-level keys are allowed only in extensible dictionaries.')


def check_contract(docs, samples, parse):
    pairs = samples['pairs']
    if not 1 <= len(pairs) <= 8:
        return False
    for pair in pairs:
        left, right = (parse(docs[pair[key]]) for key in ('source', 'target'))
        for obj in (left, right):
            if (not isinstance(obj, dict) or not obj or
                    any(not (k.strip() and isinstance(v, str) and v.strip())
                        for k, v in obj.items())):
                return False
        if pair.get('extensible') is True:
            if not left.keys() <= right.keys():
                return False
            right = {k: right[k] for k in left}
        if copy_issues(left, right):
            return False
    return True
