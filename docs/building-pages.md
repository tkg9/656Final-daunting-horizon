# Building pages

How to add a screen to StageCraft so it matches the brand without extra styling
work. The brand itself (logo, colours, fonts, icons) is documented in
[`visual-brand/README.md`](../visual-brand/README.md).

## Start from this

```django
{% extends "base.html" %}
{% block title %}Props · {{ production.title }}{% endblock %}
{% block content %}
  {% page_header "Props" lead="Everything the crew sets before places." back_url=back back_label="Back to production" %}

  <p class="actions">{% action create_url "Add prop" "add" %}</p>

  <h2>On stage</h2>
  <ul class="board">
    {% for prop in props %}
      <li><a href="{{ prop.url }}">{{ prop.name }}</a> {% tape prop.get_status_display %}</li>
    {% empty %}
      <li>No props yet.</li>
    {% endfor %}
  </ul>
{% endblock %}
```

That page gets the header, wordmark, favicon, fonts, colours and icons from
`base.html`. Brand tags need no `{% load %}`.

## Tags

| Tag | Gives you |
|---|---|
| `{% icon "cue" %}` | An icon from `visual-brand/icons/`, in the text colour, hidden from screen readers. Put a text label next to it. |
| `{% action url "Label" "icon-name" %}` | A bordered mono action link. The icon is optional. |
| `{% tape "Director" %}` | A yellow tape label. Variants: `"spike"` (pink), `"go"` (green), `"standby"` (red). |
| `{% page_header title lead=... back_url=... back_label=... %}` | Back link, page title and lead line. |

An unknown icon or tape variant raises an error when the page renders, so a typo
shows up in tests.

## Plain HTML that is already styled

You don't need classes for these; `static/stagecraft/site.css` styles them:

- `h1` page title, `h2` mono section label, `h3` condensed subheading
- `form` with `{{ form.as_p }}`: labels, inputs, selects, checkboxes, help text, errors
- `button`: tape-yellow primary. Add `class="ghost"` for secondary, `class="danger"` for destructive
- `<p role="status">` and `<p role="alert">`: tape-style messages
- `table`, `pre`, `small`

## Classes for layout

| Class | Use |
|---|---|
| `.actions` | A row of `{% action %}` links |
| `.board` | A ruled list of things (productions, people, cues) |
| `.spiked` | Pink corner marks around the one block that matters most on the page. One per page. |
| `.lead` | A larger intro line under the title |
| `.meta` | Cyan mono metadata (line references, times) |

## Rules

Tests in `brand/tests/` check these on every pull request:

1. Every page template starts with `{% extends "base.html" %}`. The A/B test page is
   the only exception.
2. No hex colours in templates or in `site.css` (outside `@media print`). Use the
   tokens: `var(--tape)`, `var(--line)` and so on, listed in `visual-brand/tokens.css`.
3. Every `{% icon %}` name must be a file in `visual-brand/icons/`.

Also: keep copy in sentence case and let CSS uppercase it; never rotate body text or
form fields; use `--standby` only for errors and destructive actions.

## Adding a new icon

Draw it on a 24×24 grid with a 2px stroke, square caps and miter joins, using
`stroke="currentColor"` (copy an existing file as a template). Save it as
`visual-brand/icons/<name>.svg` and use `{% icon "<name>" %}`. No CSS change is
needed.

## Using the brand outside Django

Other front ends (the sprint board, a React page, a static microsite) can load the
same files from the live site. Fonts and icons are served with
`Access-Control-Allow-Origin: *`:

```html
<link rel="stylesheet" href="https://stagecraft.stream/static/brand/tokens.css">
<img src="https://stagecraft.stream/static/brand/logo/stagecraft-wordmark.svg" alt="StageCraft" width="185">
```

That gives you the `@font-face` rules and every token (`--deck`, `--tape`,
`--display`, `--mono`, `--clip-tape` …). For JavaScript or design tools, read
`https://stagecraft.stream/static/brand/tokens.json`. To bundle the files instead of
linking them, copy the `visual-brand/` folder.
