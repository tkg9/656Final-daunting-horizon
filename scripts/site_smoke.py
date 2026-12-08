"""Repeatable HTTP smoke check. Read-only unless --write-local is supplied.

Purpose: check that a StageCraft site answers its public pages and, on a local
server only, that the main workflows work end to end.

Inputs:
  BASE_URL        first argument; an origin with no path, user, query or fragment
  --write-local   also run the write checks; refused for any host but 127.0.0.1
                  or localhost
  --sample PATH   script text for the write checks (default tests/fixtures/qa-play.txt)
  --report PATH   also write the results as JSON
  SITE_TEST_USERNAME, SITE_TEST_PASSWORD             write mode: a director account
  SITE_TEST_ACTOR_USERNAME, SITE_TEST_ACTOR_PASSWORD write mode: an actor account

Read-only mode opens the public pages, the sign-in redirect and the password
reset form. Write mode signs in as the director and creates one new, clearly
named QA production; it never changes an existing production. In it, it imports
and saves the sample script, drafts the breakdown from the script text, adds
the actor to the company, creates a rehearsal, checks what the actor may open,
makes the actor a stage manager for a while to record attendance, add a cue and
add and remove an item, then makes them an actor again. It then casts the actor
as MAYA, schedules a rehearsal for a scene MAYA speaks in, writes the actor a
note, and checks My part, the note route and the Program page by role.

Outputs: one PASS or FAIL line per check; exit status 1 if any check fails.
No credentials, session cookies, or response bodies are written to the report.

Run (write mode, against a disposable local database):
  SITE_TEST_USERNAME=admin@example.com SITE_TEST_PASSWORD=... \\
  SITE_TEST_ACTOR_USERNAME=member@example.com SITE_TEST_ACTOR_PASSWORD=... \\
    python scripts/site_smoke.py http://127.0.0.1:8774 --write-local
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
from datetime import datetime, timedelta, timezone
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
            remove_item(site, actor, base)
        finally:
            site.request(role_path, {'role': 'actor'})
        status, _, _ = actor.request(base + 'cues/new/')
        site.check('actor cannot open cue editing', status == 404, status)
    else:
        site.check('company role control available for QA member', False, status)
    cast_and_my_part(site, actor, base, actor_username)
    print('QA data retained in the disposable local database; existing productions were untouched.')


def remove_item(site, manager, base):
    """As a stage manager, add an item, remove it through its edit page and the confirmation page."""
    name = 'QA lantern'
    status, _, body = manager.post(base + 'items/new/', {'name': name, 'kind': 'prop', 'status': 'needed', 'responsible': ''})
    site.check('stage manager adds an item', status == 200 and f'<h3>{name}</h3>' in body, status)
    edit = re.search(rf'href="([^"]+)" aria-label="Edit {name}"', body)
    remove = None
    if edit:
        status, _, body = manager.request(html.unescape(edit[1]))
        remove = re.search(r'href="([^"]+/remove/)"', body)
    if not remove:
        site.check('item edit page links to its removal', False, status)
        return
    remove_path = html.unescape(remove[1])
    status, _, body = manager.request(remove_path)
    site.check('item removal asks for confirmation', status == 200 and f'{name} (Prop) will be removed' in body, status)
    status, _, body = manager.post(remove_path, {})
    site.check('removed item is gone from the list', status == 200 and f'<h3>{name}</h3>' not in body and f'{name} was removed' in body, status)


def cast_and_my_part(site, actor, base, actor_username):
    """Cast the actor, call them by scene, write them a note, then check My part, the note route and Program."""
    character, scene_heading = 'MAYA', 'SCENE 2. On stage.'
    user = html.escape(actor_username)
    status, _, cast = site.request(base + 'cast/')
    form = next((block for block in re.findall(r'<form\b.*?</form>', cast, re.S) if f'aria-label="Actor for {character}"' in block), '')
    option = re.search(rf'<option value="(\d+)">{re.escape(user)}</option>', form)
    if not option:
        site.check(f'cast form offers the actor for {character}', False, status)
        return
    status, _, cast = site.request(html.unescape(re.search(r'action="([^"]+)"', form)[1]), {'actor': option[1]})
    site.check(f'cast the actor as {character}', status == 200 and re.search(rf'<strong>{character}</strong>\s*<span>{re.escape(user)}</span>', cast) is not None, status)

    status, _, body = site.request(base + 'rehearsals/')
    scene = re.search(rf'name="scenes" value="(\d+)"[^>]*>\s*\d+ · {re.escape(scene_heading)}</label>', body)
    attendance_path = None
    if scene:
        starts = (datetime.now(timezone.utc) + timedelta(days=14)).strftime('%Y-%m-%dT17:00')
        status, url, body = site.post(base + 'rehearsals/', {'title': 'QA scene rehearsal', 'starts_at': starts, 'scenes': scene[1]})
        attendance_path = urllib.parse.urlsplit(url).path
        called = re.search(rf'<strong>{re.escape(user)}</strong> <span class="meta">([^<]*)</span>', body)
        site.check(f'rehearsal for a {character} scene calls the cast actor', status == 200 and '/attendance/' in attendance_path and called is not None and character in called[1].split(', '), status)
    else:
        site.check(f'rehearsal form offers {scene_heading}', False, status)

    note_form = next((block for block in re.findall(r'<form\b.*?</form>', cast, re.S) if f'Note to {user}</label>' in block), '')
    note_action = re.search(r'action="([^"]+/notes/)"', note_form)
    note = 'QA note: hold the lantern higher in scene 2.'
    if note_action:
        note_path = html.unescape(note_action[1])
        status, _, body = site.request(note_path, {'text': note})
        site.check('director writes a note to the actor', status == 200 and note in body, status)
        status, _, _ = actor.request(note_path, {'text': 'QA note the actor must not write.'})
        site.check('actor cannot write a note with direct POST', status == 404, status)
    else:
        site.check('note form for the actor on the Cast page', False, status)

    status, _, body = actor.request(base + 'my-part/')
    marked = [html.unescape(text) for text in re.findall(r'<mark>(.*?)</mark>', body, re.S)]
    site.check('My part opens for the actor', status == 200, status)
    site.check(f'My part names {character}', status == 200 and f'<h3>{character}</h3>' in body, status)
    site.check(f'My part shows {scene_heading}', status == 200 and re.search(rf'<h3 id="scene-\d+">\d+\. {re.escape(scene_heading)}</h3>', body) is not None, status)
    site.check(f'My part marks a {character} line', any(text.startswith(f'{character}:') for text in marked), status)
    site.check('My part does not mark a JOSÉ line', 'JOSÉ: We made it.' in body and not any(text.startswith('JOSÉ:') for text in marked), status)
    site.check('My part lists the scene rehearsal', attendance_path is not None and 'QA scene rehearsal' in body, status)
    site.check('My part shows the note', note in body, status)

    status, _, body = site.request(base + 'program/')
    site.check('director opens Program', status == 200 and re.search(r'\d+ of \d+ complete', body) is not None, status)
    status, _, _ = actor.request(base + 'program/')
    site.check('actor cannot open Program', status == 404, status)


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
