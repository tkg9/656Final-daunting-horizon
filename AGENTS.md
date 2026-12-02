# Instructions for coding agents

StageCraft is a Django app (see [README.md](README.md)). Work on a branch, open a
pull request, and run `python manage.py test` before asking for review.

## Pages and UI

- Build every page from [docs/building-pages.md](docs/building-pages.md): extend
  `base.html`, and use `{% page_header %}`, `{% action %}`, `{% tape %}` and `{% icon %}`
  with the plain HTML the site already styles.
- Colours, fonts and logos come only from `visual-brand/` (tokens in
  `visual-brand/tokens.css`). Don't add hex colours, new fonts, CSS frameworks or
  icon libraries.
- New icons go in `visual-brand/icons/` following the rules in that guide.
- Page styles live in `static/stagecraft/site.css`. Add a class there only when the
  existing ones can't express the layout, and use tokens in it.
- The `brand/tests/` rules must pass.
