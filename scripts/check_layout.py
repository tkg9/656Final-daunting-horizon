"""Measure every StageCraft page at phone and desktop width (US-10, issue #23).

Purpose: check the layout rules on #23 in a real browser, print a table of
measurements and save screenshots as evidence. A developer tool: Playwright is
not in requirements.txt and CI does not run this.

Inputs:
  BASE_URL            first argument; only http://127.0.0.1[:port] or
                      http://localhost[:port], with no path, user, query or fragment
  LAYOUT_USERNAME     an account that is a member of the productions checked
  LAYOUT_PASSWORD     its password (read from the environment, never stored)
  LAYOUT_ACTOR_USERNAME, LAYOUT_ACTOR_PASSWORD
                      optional: an account with the actor role in the productions
                      checked, for My part. Set both or neither. Without them My
                      part is not measured, which fails unless --allow-skip my-part.
                      The actor signs in once before anything is measured; a
                      wrong password stops the run with exit status 2.
  --production ID     production to check; repeat to check several. Default:
                      the first card on My productions. Screenshots come from
                      the first production.
  --allow-skip PAGE   let PAGE (e.g. attendance) be skipped without failing;
                      repeatable. Any other page that cannot be measured fails.
  --no-screenshots    measure only; otherwise the screenshots are rewritten

Pages: home, login, login error, My productions, and per production the
overview, Info, Script, Breakdown, Cast, Rehearsals, Attendance (first
rehearsal), Cue sheet, Items & tasks, Program, Company and, as the actor, My
part. Once at each width: the rehearsal form with its scene checklist and an
error (rehearsal-form) and the first item's removal confirmation (item-remove,
stage managers only). Once on the phone: a Script import message and a Company
invite error. The app has no sign-up page, so none is opened.

Outputs: a table on stdout; exit status 1 if any rule fails or a page is not
measured, 2 on bad input. Screenshots go to docs/mgt656/sprints/img/ as
<page>-phone.png, plus <page>-desktop.png for the overview, Script and Cue sheet.
Side effects: logs in, and on the phone submits a wrong password and an unknown
company email to show the error summaries, and imports a two-line text file into
the Script page to show its status message, and at each width opens an item's
removal page without pressing Remove. Nothing is saved by any of them.
At each width it also submits the rehearsal form with a start time but no
title, no scene and no actor. The server's validation refuses that for two
separate reasons, so nothing is saved. If the server accepts it anyway (the page
moves to an attendance page, or the form and its error summary are gone), a
rehearsal may have been saved: the run records that as a failure saying so,
does not measure the page, and the rehearsal must be deleted by hand.

Run (needs Google Chrome; if it will not launch, run
`uv run --with playwright playwright install chromium` and pass --bundled):
  LAYOUT_USERNAME=admin@example.com LAYOUT_PASSWORD=... \\
  LAYOUT_ACTOR_USERNAME=member@example.com LAYOUT_ACTOR_PASSWORD=... \\
    uv run --with playwright python scripts/check_layout.py http://127.0.0.1:8765
"""
import argparse
import os
import re
import secrets
import sys
from collections import namedtuple
from pathlib import Path
from urllib.parse import urlparse

LOCAL_HOSTS = ('127.0.0.1', 'localhost')
PHONE = {'width': 390, 'height': 844}
DESKTOP = {'width': 1280, 'height': 800}
IMG_DIR = Path(__file__).resolve().parent.parent / 'docs/mgt656/sprints/img'
DESKTOP_SHOTS = {'overview', 'script', 'cue-sheet'}
SHOT_MAX_HEIGHT = {'phone': 2400, 'desktop': 1400}
MIN_TEXT = 16
MIN_CONTROL = 44
PRODUCTION_PAGES = [
    ('overview', ''), ('info', 'info/'), ('script', 'script/'), ('breakdown', 'breakdown/'), ('cast', 'cast/'),
    ('rehearsals', 'rehearsals/'), ('attendance', None), ('cue-sheet', 'cues/'), ('items', 'items/'),
    ('program', 'program/'), ('company', 'company/'),
]
ACTOR_ENV = ('LAYOUT_ACTOR_USERNAME', 'LAYOUT_ACTOR_PASSWORD')
ACTOR_LOGIN_FAILED = f'Actor login failed: check {ACTOR_ENV[0]} and {ACTOR_ENV[1]}.'


def local_base_url(url):
    """Return http://host[:port] rebuilt from url if it names a local server, else None."""
    if any(c in url for c in '\\@#?') or any(c.isspace() or not c.isprintable() for c in url):
        return None
    parts = urlparse(url)
    if parts.scheme != 'http' or parts.path not in ('', '/') or parts.params or parts.hostname not in LOCAL_HOSTS:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    return f'http://{parts.hostname}' + (f':{port}' if port else '')


def require_local(page):
    if urlparse(page.url).hostname not in LOCAL_HOSTS:
        sys.exit(f'Stopped: the browser is on {urlparse(page.url).hostname!r}, not 127.0.0.1 or localhost.')


MEASURE = r"""
(phone) => {
  const root = document.documentElement;
  const main = document.querySelector('main');
  const vw = root.clientWidth;
  const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const scrollable = el => ['auto', 'scroll'].includes(getComputedStyle(el).overflowX);
  const contentWidth = el => { const cs = getComputedStyle(el); return el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight); };
  const describe = el => {
    let s = el.tagName.toLowerCase();
    if (el.tagName === 'INPUT') s += `[${el.type}]`;
    if (typeof el.className === 'string' && el.className.trim()) s += '.' + el.className.trim().split(/\s+/).join('.');
    const text = (el.getAttribute('aria-label') || el.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 24);
    return text ? `${s} "${text}"` : s;
  };
  const out = {vw, sw: root.scrollWidth, body: parseFloat(getComputedStyle(document.body).fontSize), problems: []};

  if (out.sw > vw) {
    const wide = [...document.body.querySelectorAll('*')].filter(el => visible(el) && el.getBoundingClientRect().right > vw + 0.5);
    const deepest = wide.filter(el => !wide.some(other => other !== el && el.contains(other)));
    deepest.slice(0, 3).forEach(el => out.problems.push(`wider than page: ${describe(el)} right=${Math.round(el.getBoundingClientRect().right)}`));
  }

  // Body text: prose in main. Mono labels, metadata, notes and controls follow the brand label sizes,
  // except PHONE_TEXT: messages, help, errors, attendance names and item assignees must be body size on a phone.
  const LABELS = 'h1,h2,h3,th,dt,label,small,.meta,.note,.tape,.helptext,.errorlist,.actions,.action,.back,button,select,option,textarea,summary,nav,[role=status],[role=alert]:not(.error-summary),.error-summary > p,.card-title,.entry-thumb,script,style';
  const PHONE_TEXT = '.helptext,.errorlist,[role=status],[role=alert]:not(.error-summary),label[for^="id_actor_"],.panel-list h3 + .meta,.entry-body small';
  let minText = null;
  const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const el = walker.currentNode.parentElement;
    const label = el.closest(LABELS), mustRead = phone && el.closest(PHONE_TEXT);
    if (!walker.currentNode.textContent.trim() || (label && !(mustRead && label.contains(mustRead))) || !visible(el)) continue;
    const size = parseFloat(getComputedStyle(el).fontSize);
    if (size < MIN_TEXT) out.problems.push(`text ${size}px: ${describe(el)}`);
    if (minText === null || size < minText) minText = size;
  }
  out.minText = minText;

  if (phone) {
    let minControl = null;
    // Links in tables, lists and back links are the only route to a page or action; a card title link stretches over its card.
    const CONTROLS = '.workspace-nav a, .site-nav a, .site-nav button, main button, main input:not([type=hidden]), main select, main textarea, main summary, main .action, main .actions a, main td a, main li a, main dd a, main .back a';
    for (const el of document.querySelectorAll(CONTROLS)) {
      if (el.closest('.card-title')) continue;
      const target = ['checkbox', 'radio'].includes(el.type) ? (el.closest('label') || el) : el;
      if (!visible(target)) continue;
      const h = Math.round(target.getBoundingClientRect().height * 10) / 10;
      if (h < MIN_CONTROL - 0.5) out.problems.push(`control ${h}px tall: ${describe(target)}`);
      if (minControl === null || h < minControl) minControl = h;
    }
    out.minControl = minControl;
  }

  const nav = document.querySelector('.workspace-nav');
  if (nav) {
    const items = [...nav.querySelectorAll('li')].filter(visible);
    const rows = new Set(items.map(li => Math.round(li.getBoundingClientRect().top))).size;
    const current = nav.querySelector('[aria-current]');
    const nr = nav.getBoundingClientRect();
    const cr = current && current.getBoundingClientRect();
    const workspaceMain = document.querySelector('.workspace-main').getBoundingClientRect();
    const lines = a => { const range = document.createRange(); range.selectNodeContents(a); return new Set([...range.getClientRects()].filter(r => r.width).map(r => Math.round(r.top))).size; };
    out.nav = {
      sections: items.length, rows, wrapped: [...nav.querySelectorAll('a')].filter(a => lines(a) > 1).map(a => a.textContent.trim()),
      current: current ? current.textContent.trim() : null,
      currentVisible: !!cr && cr.left >= nr.left - 0.5 && cr.right <= nr.right + 0.5 && cr.left >= -0.5 && cr.right <= vw + 0.5,
      overflows: nav.scrollWidth > nav.clientWidth + 1, scrollable: scrollable(nav),
      beside: nr.right <= workspaceMain.left + 0.5,
    };
  }

  // Desktop: table headers and links in table cells never break inside a word.
  if (!phone) {
    for (const cell of main.querySelectorAll('th, td a')) {
      if (!visible(cell)) continue;
      const texts = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
      let broken = false;
      while (texts.nextNode() && !broken) {
        const node = texts.currentNode;
        for (const word of node.textContent.matchAll(/\S+/g)) {
          const range = document.createRange();
          range.setStart(node, word.index);
          range.setEnd(node, word.index + word[0].length);
          if (new Set([...range.getClientRects()].filter(r => r.width).map(r => Math.round(r.top))).size > 1) broken = true;
        }
      }
      if (broken) out.problems.push(`breaks inside a word: ${describe(cell)}`);
    }
  }

  // Wide content: each table and pre, or the scroll box around it, stays inside the page.
  out.wide = [];
  for (const el of main.querySelectorAll('table, pre')) {
    if (!visible(el)) continue;
    let box = el;
    while (box !== main && !scrollable(box)) box = box.parentElement;
    if (box === main) box = el;
    const r = box.getBoundingClientRect();
    const overflows = box.scrollWidth > box.clientWidth + 1;
    out.wide.push({
      el: describe(box).slice(0, 30), inside: r.left >= -0.5 && r.right <= vw + 0.5,
      contained: !overflows || scrollable(box), scrolls: overflows && scrollable(box),
      inner: box.scrollWidth, outer: box.clientWidth,
    });
  }

  // Forms (phone): labelled fields fill their form or column, with the label above.
  out.fields = 0;
  if (phone) {
    for (const field of main.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]), select, textarea')) {
      const label = field.id && document.querySelector(`label[for="${CSS.escape(field.id)}"]`);
      if (!visible(field) || !label || !visible(label)) continue;
      out.fields += 1;
      const container = field.closest('form') || field.closest('.workspace-main') || main;
      const fr = field.getBoundingClientRect(), lr = label.getBoundingClientRect();
      if (fr.width < contentWidth(container) - 1) out.problems.push(`field not full width (${Math.round(fr.width)} of ${Math.round(contentWidth(container))}px): ${describe(field)}`);
      if (lr.bottom > fr.top + 1) out.problems.push(`label not above field: ${describe(label)}`);
    }
  }
  out.errorBoxes = 0;
  for (const box of main.querySelectorAll('.error-summary, .errorlist')) {
    if (!visible(box)) continue;
    out.errorBoxes += 1;
    const r = box.getBoundingClientRect();
    if (r.left < -0.5 || r.right > vw + 0.5) out.problems.push(`error summary off screen: ${describe(box)}`);
  }
  return out;
}
""".replace('MIN_TEXT', str(MIN_TEXT)).replace('MIN_CONTROL', str(MIN_CONTROL))


def check(name, width, m, expect_errors=False):
    """Turn one page's measurements into a row and a list of failures."""
    fails = list(m['problems'])
    if m['sw'] > m['vw']:
        fails.append(f"page scrolls sideways: {m['sw']}px content in {m['vw']}px")
    if m['body'] < MIN_TEXT:
        fails.append(f"body text {m['body']}px")
    nav = m.get('nav')
    nav_cell = '-'
    if nav:
        if width == 'phone':
            ok = nav['rows'] == 1 and not nav['wrapped'] and nav['currentVisible'] and (nav['scrollable'] or not nav['overflows'])
            nav_cell = f"{nav['sections']} in {nav['rows']} row{'s' if nav['rows'] > 1 else ''}, {'scrolls' if nav['overflows'] else 'fits'}"
        else:
            ok = nav['rows'] == nav['sections'] and nav['beside'] and nav['currentVisible']
            nav_cell = f"sidebar, {nav['sections']}" if nav['beside'] else 'not beside'
        if not nav['current']:
            ok = False
        if not ok:
            fails.append(f"section nav: {nav}")
        nav_cell += ', current shown' if nav['currentVisible'] else ', current hidden'
    wide_cells = []
    for box in m['wide']:
        if not (box['inside'] and box['contained']):
            fails.append(f"wide content escapes its box: {box}")
        wide_cells.append(f"scrolls {box['inner']}/{box['outer']}" if box['scrolls'] else 'fits')
    wide_cell = ', '.join(sorted(set(wide_cells))) or '-'
    if expect_errors and not m.get('errorBoxes'):
        fails.append('expected an error summary, none shown')
    controls = f"{m['minControl']:g}" if m.get('minControl') is not None else '-'
    forms = f"{m['errorBoxes']} error box" if m.get('errorBoxes') else '-'
    if width == 'phone' and (m['fields'] or m.get('errorBoxes')):
        forms = f"{m['fields']} fields" + (f", {m['errorBoxes']} error box" if m.get('errorBoxes') else '')
    min_text = f"{m['minText']:g}" if m['minText'] is not None else '-'
    row = [name, width, f"{m['sw']}/{m['vw']}", f"{m['body']:g}/{min_text}", controls, nav_cell, wide_cell, forms,
           'FAIL' if fails else 'ok']
    return row, fails


class Run:
    def __init__(self, base, screenshots, allow_skip):
        self.base = base
        self.screenshots = screenshots
        self.allow_skip = set(allow_skip)
        self.rows = []
        self.failures = []
        self.skipped = []

    def skip(self, name, width, reason):
        allowed = name.split(' ')[0] in self.allow_skip
        self.rows.append([name, width, '-', '-', '-', '-', '-', '-', f"{'skipped (allowed)' if allowed else 'NOT MEASURED'}: {reason}"])
        self.skipped.append(f'{name} {width}')
        if not allowed:
            self.failures.append(f'{name} {width}: not measured ({reason})')

    def fail(self, name, width, reason):
        """Record a failure for a page that must not be measured; --allow-skip does not cover it."""
        self.rows.append([name, width, '-', '-', '-', '-', '-', '-', f'FAIL: {reason}'])
        self.failures.append(f'{name} {width}: {reason}')

    def visit(self, page, name, width, path, shot=None):
        """Open path and measure it; a page that does not return 200 counts as not measured."""
        status = self.goto(page, path)
        if status != 200:
            self.skip(name, width, f'HTTP {status}')
            return False
        self.measure(page, name, width, shot)
        return True

    def measure(self, page, name, width, shot=None, expect_errors=False, expect_status=False):
        page.evaluate('document.fonts.ready.then(() => true)')
        m = page.evaluate(MEASURE, width == 'phone')
        if expect_status and not page.query_selector('main [role=status]:visible'):
            m['problems'].append('expected a status message, none shown')
        row, fails = check(name, width, m, expect_errors)
        self.rows.append(row)
        self.failures += [f'{name} {width}: {f}' for f in fails]
        if shot and self.screenshots:
            self.screenshot(page, shot, width)

    def screenshot(self, page, name, width):
        size = PHONE if width == 'phone' else DESKTOP
        height = min(page.evaluate('document.documentElement.scrollHeight'), SHOT_MAX_HEIGHT[width])
        path = IMG_DIR / f'{name}-{width}.png'
        page.screenshot(path=path, full_page=True, clip={'x': 0, 'y': 0, 'width': size['width'], 'height': height})

    def goto(self, page, path):
        response = page.goto(self.base + path, wait_until='load')
        return response.status if response else 0


def submit_login(page, username, password):
    require_local(page)
    page.fill('#id_username', username)
    require_local(page)
    page.fill('#id_password', password)
    with page.expect_navigation():
        page.click('main form button[type=submit]')
    require_local(page)


def log_in(page, base, username, password):
    page.goto(base + '/login/')
    submit_login(page, username, password)
    return '/login/' not in page.url


def actor_account(environ):
    """The actor account for My part as (username, password), or None when neither variable is set."""
    username, password = (environ.get(name) for name in ACTOR_ENV)
    if bool(username) != bool(password):
        print(f'Set both {ACTOR_ENV[0]} and {ACTOR_ENV[1]}, or neither.', file=sys.stderr)
        sys.exit(2)
    return (username, password) if username else None


def new_page(browser, width):
    phone = width == 'phone'
    context = browser.new_context(viewport=PHONE if phone else DESKTOP, device_scale_factor=1, is_mobile=phone, has_touch=phone)
    return context, context.new_page()


def suffix(pk, production_ids):
    """The row-name suffix for a production: ' #ID' when several productions are checked."""
    return f' #{pk}' if len(production_ids) > 1 else ''


def import_message(run, page, name, width):
    """Script: import a two-line text file and measure the status message. Nothing is saved."""
    if not page.query_selector('#script-import'):
        return False
    page.set_input_files('#script-import input[type=file]', files=[
        {'name': 'layout-check.txt', 'mimeType': 'text/plain', 'buffer': b'SCENE 1. A test.\nA: Hello.\n'}])
    with page.expect_navigation():
        page.click('#script-import button[type=submit]')
    run.measure(page, name, width, expect_status=True)
    return True


def rehearsal_form_error(run, page, name, width):
    """Rehearsals: submit the form with no title, scene or actor, which the server refuses, and measure its errors."""
    if not page.query_selector('main input[name=scenes]'):
        return False
    page.evaluate("document.querySelector('main form[method=post]').noValidate = true")
    page.fill('#id_title', '')
    page.fill('#id_starts_at', '2030-01-07T18:00')
    with page.expect_navigation():
        page.click('main form[method=post] button[type=submit]')
    path = urlparse(page.url).path
    if '/attendance/' in path or not (page.query_selector('main .error-summary') and page.query_selector('main input[name=scenes]')):
        run.fail(name, width, f'the server did not refuse the rehearsal form (now on {path}); a rehearsal may have been saved')
        return True
    run.measure(page, name, width, expect_errors=True)
    return True


def item_removal(run, page, name, width):
    """Items & tasks: open the first item's removal confirmation through its edit page, without removing it."""
    edit = page.query_selector('main a[aria-label^="Edit "]')
    if not edit or run.goto(page, urlparse(edit.get_attribute('href')).path) != 200:
        return False
    remove = page.query_selector('main a[href$="/remove/"]')
    if not remove:
        return False
    run.visit(page, name, width, urlparse(remove.get_attribute('href')).path)
    return True


def invite_error(run, page, name, width):
    """Company: invite an unknown email and measure the error summary. Nothing is saved."""
    if not page.query_selector('form[action$="/invite/"]'):
        return False
    page.fill('#id_email', 'nobody@example.invalid')
    with page.expect_navigation():
        page.click('form[action$="/invite/"] button[type=submit]')
    run.measure(page, name, width, expect_errors=True)
    return True


Extra = namedtuple('Extra', 'name phone_only measure missing')
# Extra states measured once per width, on the first production whose page (the key) allows them.
# Each measure function returns whether it measured; this order is the order of the skip rows.
EXTRAS = {
    'company': Extra('company-error', True, invite_error, 'no production where the account can invite'),
    'script': Extra('script-import', True, import_message, 'no production where the account can import a script'),
    'rehearsals': Extra('rehearsal-form', False, rehearsal_form_error, 'no rehearsal form with a scene checklist'),
    'items': Extra('item-remove', False, item_removal, 'no item the account can remove (stage managers only)'),
}


def actor_logs_in(browser, base, actor):
    """Sign in once as the actor before anything is measured, so a wrong password stops the run at once."""
    context, page = new_page(browser, 'desktop')
    try:
        return log_in(page, base, *actor)
    finally:
        context.close()


def check_my_part(browser, run, width, production_ids, *, actor):
    """Measure My part in each production, signed in as the actor in a browser context of its own."""
    if actor is None:
        for pk in production_ids:
            run.skip('my-part' + suffix(pk, production_ids), width, f'{ACTOR_ENV[0]} and {ACTOR_ENV[1]} not set')
        return
    context, page = new_page(browser, width)
    try:
        if not log_in(page, run.base, *actor):
            sys.exit(ACTOR_LOGIN_FAILED)
        for index, pk in enumerate(production_ids):
            shot = 'my-part' if index == 0 and width == 'phone' else None
            run.visit(page, 'my-part' + suffix(pk, production_ids), width, f'/productions/{pk}/my-part/', shot)
    finally:
        context.close()


def check_width(browser, run, width, production_ids, *, account, actor):
    phone = width == 'phone'
    username, password = account
    context, page = new_page(browser, width)
    shoot = phone

    run.visit(page, 'home', width, '/', 'home' if shoot else None)
    if not run.visit(page, 'login', width, '/login/', 'login' if shoot else None):
        sys.exit('The login page did not load.')
    if phone:
        submit_login(page, username, secrets.token_urlsafe(12))
        run.measure(page, 'login-error', width, expect_errors=True)

    if not log_in(page, run.base, username, password):
        sys.exit('Login failed: check LAYOUT_USERNAME and LAYOUT_PASSWORD.')
    listed = run.visit(page, 'productions', width, '/productions/', 'productions' if shoot else None)
    if not production_ids:
        link = listed and page.query_selector('.card-title a')
        if not link:
            sys.exit('No production found on My productions; pass --production.')
        production_ids = [int(re.search(r'/productions/(\d+)/', link.get_attribute('href')).group(1))]

    pending = {key: extra for key, extra in EXTRAS.items() if phone or not extra.phone_only}
    for index, pk in enumerate(production_ids):
        attendance = None
        for name, path in PRODUCTION_PAGES:
            if path is None:
                path = attendance
                if path is None:
                    run.skip(name + suffix(pk, production_ids), width, 'no rehearsal to open')
                    continue
            else:
                path = f'/productions/{pk}/{path}'
            shot = name if index == 0 and (phone or name in DESKTOP_SHOTS) else None
            if not run.visit(page, name + suffix(pk, production_ids), width, path, shot):
                continue
            if name == 'rehearsals':
                link = page.query_selector('main a[href*="/attendance/"]')
                attendance = link and urlparse(link.get_attribute('href')).path
            extra = pending.get(name)
            if extra and extra.measure(run, page, extra.name + suffix(pk, production_ids), width):
                del pending[name]
    for extra in pending.values():
        run.skip(extra.name, width, extra.missing)
    context.close()
    check_my_part(browser, run, width, production_ids, actor=actor)
    return production_ids


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('base_url')
    parser.add_argument('--production', type=int, action='append', default=[])
    parser.add_argument('--allow-skip', action='append', default=[], metavar='PAGE')
    parser.add_argument('--no-screenshots', action='store_true')
    parser.add_argument('--bundled', action='store_true', help="use Playwright's Chromium instead of Google Chrome")
    args = parser.parse_args()

    base = local_base_url(args.base_url)
    if base is None:
        print('Refusing to run: the URL must be http://127.0.0.1[:port] or http://localhost[:port] '
              'with no path, user, query or fragment.', file=sys.stderr)
        sys.exit(2)
    username = os.environ.get('LAYOUT_USERNAME')
    password = os.environ.get('LAYOUT_PASSWORD')
    if not username or not password:
        print('Set LAYOUT_USERNAME and LAYOUT_PASSWORD.', file=sys.stderr)
        sys.exit(2)
    actor = actor_account(os.environ)

    from playwright.sync_api import sync_playwright

    run = Run(base, not args.no_screenshots, args.allow_skip)
    if run.screenshots:
        IMG_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch() if args.bundled else p.chromium.launch(channel='chrome')
        try:
            if actor and not actor_logs_in(browser, base, actor):
                print(ACTOR_LOGIN_FAILED, file=sys.stderr)
                sys.exit(2)
            ids = check_width(browser, run, 'phone', args.production, account=(username, password), actor=actor)
            check_width(browser, run, 'desktop', ids, account=(username, password), actor=actor)
        finally:
            browser.close()

    header = ['page', 'width', 'page px', 'text px', 'control px', 'section nav', 'wide content', 'forms', 'result']
    widths = [max(len(str(r[i])) for r in [header, *run.rows]) for i in range(len(header))]
    for r in [header, ['-' * w for w in widths], *run.rows]:
        print('  '.join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip())
    print('\npage px: content width / viewport width. text px: body / smallest prose. '
          'control px: shortest nav link, button or field (phone).')
    print('sign-up: the app has no sign-up page, so none is checked.')
    if run.screenshots:
        for path in sorted(IMG_DIR.glob('*-phone.png')) + sorted(IMG_DIR.glob('*-desktop.png')):
            print(f'screenshot {path.relative_to(IMG_DIR.parent.parent.parent.parent)} {path.stat().st_size // 1024} KB')
    if run.failures:
        print(f'\n{len(run.failures)} failure(s):')
        for failure in run.failures:
            print(' -', failure)
        sys.exit(1)
    if run.skipped:
        print(f"\nEvery measured page passes. Not measured (allowed): {', '.join(run.skipped)}.")
    else:
        print('\nAll rules pass.')


if __name__ == '__main__':
    main()
