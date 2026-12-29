"""Network-free protocol tests with made-up installations and documents."""
import base64
import json
import unittest
from unittest.mock import patch
import compatibility as c


class Protocol(unittest.TestCase):
    def setUp(self):
        self.prefix = '/repos/sample/fixture'
        self.repo = dict(id=99, private=True, full_name='sample/fixture', default_branch='stable')
        self.install = dict(total_count=1, repositories=[self.repo])
        self.sha = 'c' * 40
        self.version = '1' * 40
        self.pulls = []
        self.runs = {}
        self.writes = []
        self.reads = []
        self.spec = dict(documents=dict(a=dict(path='section/value')),
                         samples=dict(test=True))
        self.config = dict(default='stable', app_id=17, contract=self.spec)
        self.text = b'fixture'
        self.lost_reply = False

    def get(self, path):
        if path == '/installation/repositories?per_page=2':
            return self.install
        self.assertTrue(path.startswith(self.prefix))
        suffix = path[len(self.prefix):]
        if not suffix:
            return self.repo
        if suffix == '/git/ref/heads/stable':
            return dict(ref='refs/heads/stable', object=dict(sha=self.sha, type='commit'))
        if suffix == '/git/ref/heads/archived':
            return None
        if suffix.startswith('/pulls?'):
            return self.pulls
        if suffix.startswith('/commits/'):
            return dict(check_runs=self.runs.get(suffix.split('/')[2], []))
        if suffix.startswith('/contents/section/value?ref='):
            self.reads.append(suffix.split('=')[-1])
            return dict(type='file', encoding='base64', path='section/value',
                        size=len(self.text), content=base64.b64encode(self.text).decode())
        self.fail('Unexpected endpoint')

    def post(self, path, body):
        self.assertEqual(path, self.prefix + '/check-runs')
        self.assertNotIn('fixture', json.dumps(body).lower())
        self.writes.append(body)
        self.runs[body['head_sha']] = [{**body, 'app': {'id': 17}}]
        if self.lost_reply:
            raise c.ServiceError()
        return body

    def check(self, publish=True, valid=True):
        with patch.object(c, 'check_contract', return_value=valid):
            return c.verify(self.get, self.post, self.prefix, 99, self.config,
                            self.version, publish)

    def test_preview_reads_only_main_and_local_pull_once(self):
        def pull(repo, sha):
            return dict(head=dict(repo=repo, sha=sha), base=dict(repo=self.repo))
        self.pulls = [pull(None, 'e'*40), pull({'id': 1}, 'f'*40),
                      pull(self.repo, 'b'*40), pull(self.repo, self.sha)]
        self.assertTrue(self.check(publish=False))
        self.assertEqual(self.reads, [self.sha, 'b'*40])
        self.assertFalse(self.writes)

    def test_fail_closed_on_wrong_or_broad_access(self):
        self.install['total_count'] = 2
        with self.assertRaises(c.ServiceError):
            self.check()
        self.install['total_count'] = 1
        for key, v in [('private', False), ('id', 10), ('full_name', 'sample/other')]:
            self.install['repositories'] = [{**self.repo, key: v}]
            with self.assertRaises(c.ServiceError):
                self.check()
        self.assertFalse(self.writes or self.reads)

    def test_lost_reply_and_same_check_are_idempotent(self):
        self.lost_reply = True
        self.assertTrue(self.check())
        self.assertTrue(self.check())
        self.assertEqual(len(self.writes), 1)
        self.version = '2'*40
        self.assertTrue(self.check())
        self.assertEqual(len(self.writes), 2)

    def test_changed_example_invalidates_previous_result(self):
        self.assertTrue(self.check())
        self.spec['samples']['test'] = False
        self.assertFalse(self.check(valid=False))
        self.assertEqual([x['conclusion'] for x in self.writes], ['success', 'failure'])

    def test_changed_source_is_reported_without_execution(self):
        self.spec['documents']['a']['anchors'] = [
            {'from': '', 'until': '', 'digest': c.digest(b'approved')}]
        self.assertFalse(self.check())
        self.assertEqual(self.writes[0]['conclusion'], 'failure')

    def test_reject_traversal_and_malformed_response(self):
        for val in ['/root', 'a/../b', './segment', 'a//b']:
            self.spec['documents']['a']['path'] = val
            with self.assertRaises(c.ServiceError):
                self.check()
        with self.assertRaises(ValueError):
            c.parse('{"k":1,"k":2}')
        with self.assertRaises(ValueError):
            c.parse('[NaN]')
        self.assertFalse(self.writes or self.reads)

    def test_deleted_extra_branch_does_not_hide_default(self):
        self.config['branches'] = {'archived': self.spec}
        self.assertTrue(self.check())
        self.assertEqual(self.reads, [self.sha])

    def test_existing_failure_does_not_turn_green(self):
        self.assertFalse(self.check(valid=False))
        self.assertFalse(self.check())
        self.assertEqual(len(self.writes), 1)

    def test_untrusted_revision_never_becomes_a_url(self):
        self.sha = 'main?x=1'
        with self.assertRaises(c.ServiceError):
            self.check()
        self.assertFalse(self.reads or self.writes)
