"""Check read-only fixture documents and publish narrowly scoped commit checks.

Only this checkout supplies code. An installation is bound to one private
repository. Its files are interpreted as data and never saved to the checkout.
"""
import base64
import hashlib
import http.client
import json
import os
import re
import sys
import time
from urllib.parse import quote, urlencode

from contracts import CHECK_NAME, SCOPE, check_contract

MAX_FILE = 950_000
MAX_REPLY = 2_000_000


class Mismatch(ValueError):
    """The document failed a contract requirement."""


class ServiceError(RuntimeError):
    """Configuration, transport or GitHub response failed validation."""


def require(condition):
    if not condition:
        raise ServiceError()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def revision(value):
    require(re.fullmatch('[0-9a-f]{40}', value))
    return value


def fields(obj):
    out = {}
    for key, value in obj:
        if key in out:
            raise ValueError()
        out[key] = value
    return out


def parse(raw):
    def invalid(_):
        raise ValueError()
    return json.loads(raw, object_pairs_hook=fields, parse_constant=invalid)


def request(token, path, body=None):
    headers = {'Accept': 'application/vnd.github+json',
               'User-Agent': 'fixture-compatibility',
               'Authorization': 'Bearer ' + token}
    require(path.startswith('/') and not path.startswith('//'))
    payload = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        payload = json.dumps(body).encode()
    for backoff in ([0, 2, 5] if body is None else [0]):
        if backoff:
            time.sleep(backoff)
        conn = http.client.HTTPSConnection('api.github.com', timeout=20)
        try:
            conn.request('GET' if body is None else 'POST', path, payload, headers)
            response = conn.getresponse()
            raw = response.read(MAX_REPLY + 1)
            require(len(raw) <= MAX_REPLY)
            if response.status in (502, 503, 504):
                continue
            if response.status == 404 and body is None and '/git/ref/heads/' in path:
                return None
            if response.status == 404 and body is None and '/contents/' in path:
                raise Mismatch()
            require(response.status == (200 if body is None else 201))
            return parse(raw)
        except (http.client.HTTPException, OSError):
            continue
        finally:
            conn.close()
    raise ServiceError()


def snapshot(get, prefix, sha, docs):
    require(1 <= len(docs) <= 18)
    result = {}
    for key, spec in docs.items():
        path = spec['path']
        require(0 < len(path) <= 320 and all(
            part not in ('', '.', '..') for part in path.split('/')))
        url = prefix + '/contents/' + quote(path, safe='/') + '?ref=' + revision(sha)
        obj = get(url)
        if (not isinstance(obj, dict) or obj.get('type') != 'file' or
                obj.get('path') != path or obj.get('encoding') != 'base64' or
                obj.get('size', 0) not in range(1, MAX_FILE + 1) or
                obj.get('submodule_git_url') or obj.get('target')):
            raise Mismatch()
        raw = base64.b64decode(''.join(obj['content'].split()), validate=True)
        require(len(raw) == obj['size'])
        text = raw.decode('utf-8-sig')
        for anchor in spec.get('anchors', []):
            start, end = anchor['from'], anchor['until']
            if start and text.count(start) != 1:
                raise Mismatch()
            sample = text[text.index(start):] if start else text
            if end:
                if end not in sample:
                    raise Mismatch()
                sample = sample.split(end, 1)[0]
            if not sample or digest(sample.encode()) != anchor['digest']:
                raise Mismatch()
        result[key] = text
    return result


def targets(get, prefix, repo_id, cfg):
    repo = get(prefix)
    require(repo['private'] and repo['id'] == repo_id and
            repo['full_name'] == prefix.removeprefix('/repos/') and
            repo['default_branch'] == cfg['default'])
    branches = [cfg['default'], *cfg.get('branches', {})]
    require(len(branches) <= 5)
    targets = {}
    for branch in branches:
        require(all(p not in ('', '.', '..') for p in branch.split('/')))
        ref = get(prefix + '/git/ref/heads/' + quote(branch, safe='/'))
        if ref is None and branch != cfg['default']:
            continue
        require(ref and ref['ref'] == 'refs/heads/' + branch and ref['object']['type'] == 'commit')
        sha = revision(ref['object']['sha'])
        targets.setdefault(sha, cfg.get('branches', {}).get(branch, cfg['contract']))
    pulls = get(prefix + '/pulls?state=open&per_page=31')
    require(isinstance(pulls, list) and len(pulls) <= 30)
    for pr in pulls:
        if (pr['base']['repo']['id'] == repo_id and
                (pr['head'].get('repo') or {}).get('id') == repo_id):
            targets.setdefault(revision(pr['head']['sha']), cfg['contract'])
    return targets


def existing(get, prefix, sha, app_id, key):
    params = urlencode(dict(check_name=CHECK_NAME, app_id=app_id, per_page=100))
    path = prefix + '/commits/' + revision(sha) + '/check-runs?' + params
    runs = get(path)['check_runs']
    for check in runs:
        if (check['head_sha'] == sha and check['app']['id'] == app_id and
                check['name'] == CHECK_NAME and check['external_id'] == key and
                check['status'] == 'completed'):
            return check['conclusion']
    return None


def verify(get, post, prefix, repo_id, cfg, version, publish):
    installation = get('/installation/repositories?per_page=2')
    require(installation['total_count'] == 1 and len(installation['repositories']) == 1)
    target = installation['repositories'][0]
    require(target['id'] == repo_id and target['private'] is True and
            '/repos/' + target['full_name'] == prefix)
    failed = False
    app_id = cfg['app_id']
    for sha, spec in targets(get, prefix, repo_id, cfg).items():
        key = digest(json.dumps([version, sha, spec], sort_keys=True).encode())
        if publish:
            prior = existing(get, prefix, sha, app_id, key)
            if prior:
                failed |= prior != 'success'
                continue
        try:
            docs = snapshot(get, prefix, sha, spec['documents'])
            valid = check_contract(docs, spec['samples'], parse) is True
        except (ValueError, UnicodeError, RecursionError):
            valid = False
        failed |= not valid
        if not publish:
            continue
        result = 'success' if valid else 'failure'
        output = dict(title='Contract verified' if valid else 'Review the contract',
                      summary=SCOPE + ' No deployment was requested.')
        body = dict(name=CHECK_NAME, head_sha=sha, external_id=key, status='completed',
                    conclusion=result, output=output)
        try:
            post(prefix + '/check-runs', body)
        except ServiceError:
            # A lost reply does not imply a failed write. Never blindly retry a POST.
            pass
        for delay in (0, 2, 5):
            if delay:
                time.sleep(delay)
            if existing(get, prefix, sha, app_id, key) == result:
                break
        else:
            raise ServiceError()
    return not failed


def main():
    env = os.environ
    owner, name = env['GITHUB_REPOSITORY_OWNER'], env.pop('SAMPLE_REPO')
    require(re.fullmatch('[a-zA-Z0-9-]+', owner) and
            re.fullmatch('[a-zA-Z0-9_.-]+', name) and name not in ('.', '..'))
    cfg = parse(env.pop('SAMPLE_PROFILE'))
    require(env['GITHUB_EVENT_NAME'] in ('schedule', 'workflow_dispatch') and
            env['GITHUB_REF'] == 'refs/heads/main' and
            env['GITHUB_REPOSITORY_ID'] == str(cfg['host']) and
            env['GITHUB_ACTOR'] == env['GITHUB_TRIGGERING_ACTOR'] == owner and
            env['GITHUB_RUN_ATTEMPT'] == '1' and
            env['INSTALLATION'] == str(cfg['installation']))
    token = env.pop('SAMPLE_TOKEN')
    require(token and not any(c.isspace() for c in token))
    repo_id = int(env.pop('SAMPLE_ID'))
    require(repo_id == cfg['target'] and env['MODE'] in ('preview', 'record'))
    prefix = '/repos/' + owner + '/' + name
    return verify(lambda path: request(token, path),
                  lambda path, body: request(token, path, body), prefix,
                  repo_id, cfg, revision(env['GITHUB_SHA']), env['MODE'] == 'record')


if __name__ == '__main__':
    try:
        ok = main()
    except Exception:
        print('Could not complete the scoped check. Verify access and profile settings.')
        sys.exit(2)
    if not ok:
        print('A compatibility assertion needs review.')
        sys.exit(1)
    print('Finished checking eligible revisions.')
