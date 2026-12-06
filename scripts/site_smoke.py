"""Repeatable HTTP smoke check. Read-only unless --write-local is supplied.

Authenticated local checks require SITE_TEST_USERNAME and SITE_TEST_PASSWORD.
Writes create one clearly named QA production; never overwrite existing shows.
No credentials, session cookies, or response bodies are written to the report.
"""
import argparse
import html
import http.cookiejar
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path


class Site:
    def __init__(self, base):
        self.base = base.rstrip('/')
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))
        self.results = []

    def request(self, path, data=None, content_type=None):
        url = self.base + path
        headers = {'User-Agent': 'StageCraft-QA-smoke/1.0'}
        if data is not None:
            headers['Referer'] = url
            token = next((cookie.value for cookie in self.cookies if cookie.name == 'csrftoken'), '')
            headers['X-CSRFToken'] = token
            if isinstance(data, dict):
                data = urllib.parse.urlencode(data).encode()
            if content_type:
                headers['Content-Type'] = content_type
        try:
            with self.opener.open(urllib.request.Request(url, data=data, headers=headers), timeout=75) as response:
                return response.status, response.geturl(), response.read().decode('utf-8', errors='replace')
        except urllib.error.HTTPError as exc:
            return exc.code, exc.geturl(), exc.read().decode('utf-8', errors='replace')
        except (urllib.error.URLError, TimeoutError):
            return 0, url, ''

    def check(self, name, ok, status=None):
        self.results.append({'check': name, 'passed': bool(ok), 'http_status': status})
        print(('PASS' if ok else 'FAIL') + ' ' + name + (f' (HTTP {status})' if status else ''))

    def post(self, path, fields):
        status, _, body = self.request(path)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', body)
        if not token:
            raise RuntimeError(f'No form token at {path} (HTTP {status})')
        return self.request(path, {'csrfmiddlewaretoken': html.unescape(token[1]), **fields})

    def import_sample(self, path, sample):
        boundary = 'stagecraft-' + uuid.uuid4().hex
        payload = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="action"\r\n\r\nimport\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="qa-play.txt"\r\n'
            f'Content-Type: text/plain; charset=utf-8\r\n\r\n{sample}\r\n--{boundary}--\r\n'
        ).encode()
        return self.request(path, payload, f'multipart/form-data; boundary={boundary}')

    def login(self, username, password):
        status, url, body = self.post('/login/', {'username': username, 'password': password, 'next': '/productions/'})
        self.check('test account sign-in', status == 200 and urllib.parse.urlsplit(url).path == '/productions/', status)
        if urllib.parse.urlsplit(url).path != '/productions/':
            raise RuntimeError('Sign-in failed; stopping write checks')


def read_only(site):
    for path in ['/', '/login/', '/static/brand/tokens.css', '/static/stagecraft/site.css', '/static/productions/cue_sheet.js']:
        status, _, _ = site.request(path)
        site.check(f'public {path}', status == 200, status)
    status, url, body = site.request('/productions/')
    site.check('protected page reaches working sign-in', status == 200 and urllib.parse.urlsplit(url).path == '/login/', status)
    status, _, _ = site.request('/password_reset/')
    site.check('password-reset form renders', status == 200, status)


def local_write(site, sample):
    username = os.environ['SITE_TEST_USERNAME']
    password = os.environ['SITE_TEST_PASSWORD']
    actor_username = os.environ['SITE_TEST_ACTOR_USERNAME']
    actor_password = os.environ['SITE_TEST_ACTOR_PASSWORD']
    site.login(username, password)
    title = 'QA script check ' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    status, url, _ = site.post('/productions/new/', {'title': title})
    match = re.search(r'/productions/(\d+)/$', urllib.parse.urlsplit(url).path)
    site.check('create isolated QA production', status == 200 and match is not None, status)
    if not match:
        raise RuntimeError('QA production creation failed')
    pk = match[1]
    base = f'/productions/{pk}/'
    print('QA production:', site.base + base)
    status, _, body = site.import_sample(base + 'script/', sample)
    imported = re.search(r'<textarea[^>]*name="script"[^>]*>(.*?)</textarea>', body, re.S)
    site.check('text file import preserves sample for review', status == 200 and imported is not None and html.unescape(imported[1]).strip() == sample.strip(), status)
    status, _, _ = site.post(base + 'script/', {'script': sample})
    site.check('save sample script', status == 200, status)
    status, _, body = site.request(base + 'script/')
    for heading in ['SCENE 1. The loading dock.', 'SCENE 2. On stage.']:
        site.check('saved scene ' + heading, heading in body, status)
    status, _, body = site.request(base + 'breakdown/')
    site.check('breakdown page does not draft on open', status == 200 and 'Drafted 0 of' in body, status)
    status, _, body = site.post(base + 'breakdown/', {})
    site.check('draft breakdown from the script text', status == 200 and 'from the script text' in body, status)
    site.check('breakdown includes MAYA', status == 200 and 'MAYA' in body, status)
    site.check('breakdown includes accented character JOSÉ', status == 200 and 'JOSÉ' in body, status)
    site.check('breakdown includes typographic apostrophe O’NEILL', status == 200 and 'O’NEILL' in body, status)
    status, _, body = site.post(base + 'invite/', {'email': actor_username, 'role': 'actor'})
    site.check('add grader actor to QA company', status == 200 and actor_username in body, status)
    status, _, body = site.request(base + 'rehearsals/')
    actor_id = re.search(r'name="called_actors" value="(\d+)"', body)
    attendance_path = None
    if actor_id:
        status, attendance_url, body = site.post(base + 'rehearsals/', {'title': 'QA table read', 'starts_at': '2026-12-15T17:00', 'called_actors': actor_id[1]})
        attendance_path = urllib.parse.urlsplit(attendance_url).path
        site.check('create rehearsal and attendance roster', status == 200 and '/attendance/' in attendance_url and actor_username in body, status)
    else:
        site.check('actor appears in rehearsal roster', False, status)
    # Sign in separately as the actor; membership changes affect only the QA show.
    actor = Site(site.base)
    actor.login(actor_username, actor_password)
    site.results.extend(actor.results)
    for suffix in ['', 'script/', 'company/', 'cues/']:
        status, _, _ = actor.request(base + suffix)
        site.check('actor can view ' + (suffix or 'overview'), status == 200, status)
    status, _, _ = actor.request(base + 'script/', {'script': 'MAYA: Unauthorized replacement.'})
    site.check('actor cannot replace script with direct POST', status == 404, status)
    status, _, _ = actor.request(base + 'rehearsals/')
    site.check('actor cannot view attendance administration', status == 404, status)
    status, _, company = site.request(base + 'company/')
    role_path = None
    for block in re.findall(r'<form\b.*?</form>', company, re.S):
        if f'Role for {html.escape(actor_username)}' in block:
            role_path = html.unescape(re.search(r'action="([^"]+)"', block)[1])
    if role_path:
        site.request(role_path, {'role': 'stage_manager'})
        try:
            if attendance_path and '/attendance/' in attendance_path:
                status, _, body = actor.request(attendance_path)
                record = re.search(r'name="actor_(\d+)"', body)
                if record:
                    status, _, body = actor.post(attendance_path, {f'actor_{record[1]}': 'absent'})
                    status, _, director_view = site.request(attendance_path)
                    site.check('stage manager records attendance visible to director', status == 200 and 'Absent' in director_view, status)
                else:
                    site.check('attendance form contains called actor', False, status)
            status, _, body = actor.request(base + 'cues/new/')
            line_id = re.search(r'<option value="(\d+)">Scene ', body)
            if line_id:
                status, _, body = actor.post(base + 'cues/new/', {'line': line_id[1], 'kind': 'sound', 'label': 'QA bell', 'instruction': 'Ring once on the line.'})
                site.check('stage manager creates line-linked cue', status == 200 and 'QA bell' in body, status)
                status, _, body = site.post(base + 'script/', {'script': 'MAYA: Replacement must be blocked.'})
                site.check('cue references prevent script replacement', status == 200 and 'Remove its cues' in body and 'JOSÉ' in body, status)
            else:
                site.check('script lines available for cue selection', False, status)
        finally:
            site.request(role_path, {'role': 'actor'})
        status, _, _ = actor.request(base + 'cues/new/')
        site.check('actor cannot open cue editing', status == 404, status)
    else:
        site.check('company role control available for QA member', False, status)
    print('QA data retained in the disposable local database; existing productions were untouched.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base_url')
    parser.add_argument('--write-local', action='store_true')
    parser.add_argument('--sample', type=Path, default=Path(__file__).parent.parent / 'tests/fixtures/qa-play.txt')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    parts = urllib.parse.urlsplit(args.base_url)
    if parts.scheme not in {'http', 'https'} or parts.username or parts.password or parts.query or parts.fragment or parts.path not in {'', '/'}:
        parser.error('Use an origin URL without credentials, path, query, or fragment')
    if args.write_local and parts.hostname not in {'127.0.0.1', 'localhost'}:
        parser.error('Write checks are restricted to localhost with disposable data')
    site = Site(args.base_url)
    read_only(site)
    if args.write_local:
        local_write(site, args.sample.read_text(encoding='utf-8'))
    if args.report:
        args.report.write_text(json.dumps({'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'base_url': site.base, 'results': site.results}, indent=2) + '\n')
    return 0 if all(result['passed'] for result in site.results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
