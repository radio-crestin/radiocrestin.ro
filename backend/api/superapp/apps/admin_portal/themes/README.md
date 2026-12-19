# Themes

How the admin's look is chosen and built. Open it to pick a theme for a project, to change one, or to add one.

## Choosing

Set it once in the project's settings, by the theme's import path; nobody switches it at runtime:

```python
SUPERAPP_THEME = "superapp.apps.admin_portal.themes.dashboard.THEME"   # the default, written by extend_superapp_settings
SUPERAPP_THEME = "superapp.apps.admin_portal.themes.unfold.THEME"      # django-unfold's look
SUPERAPP_THEME = "superapp.apps.acme_brand.theme.THEME"                # a theme in your own mini app (below)
SUPERAPP_THEME_ACCENT = "#0072E9"   # optional: your brand colour instead of the theme's
```

A built-in theme can also be named: `"dashboard"`, `"unfold"`; `"stripe"`, the dashboard's former name, is a warning
(`admin_portal.W201`) and means `"dashboard"` until a later version drops it. People still choose light, dark or
system mode, density, motion and page width for themselves (the account menu, Settings > Appearance). A theme that
can't be used is a system check error saying why (`admin_portal.E201`: no such name, the path doesn't import, it
isn't a `Theme`, it extends no built-in theme), as is a malformed colour (`E202`); a stylesheet or script a theme
names that no static files finder has is a warning (`W202`).

| Theme | Look | Rules for writing pages |
|---|---|---|
| `dashboard` | slate greys (zinc in dark mode), a cobalt accent, system font ([design system](dashboard/DESIGN_SYSTEM.md), its colours and contrast in §2) | [dashboard/CLAUDE.md](dashboard/CLAUDE.md) |
| `unfold` | django-unfold's defaults: gray, purple, Inter ([design system](unfold/DESIGN_SYSTEM.md)) | [unfold/CLAUDE.md](unfold/CLAUDE.md) |

## How it works

- A theme is **tokens**: `themes/<name>/tokens.css` sets every colour, font, size, radius, shadow, layout measure
  and duration the components use, for light and dark, under `:root[data-theme="<name>"]`. Every template, stylesheet
  and script is shared (`themes/base/`), so pages look right in every theme without knowing which one is on; a theme
  keeps its own copy of one only for what its tokens can't change ([Folders](#folders)).
- `frontend/entry.css` imports every theme's tokens into the one stylesheet (`static/admin_portal/theme/ui.css`);
  `themes/base/css/tokens.css` gives them their Tailwind names (`bg-bg-sub`, `text-text-3`, `rounded-card`, ...).
- The page skeleton writes `data-theme` from `SUPERAPP_THEME` and preloads only that theme's fonts
  (`Theme.font_preloads`). A brand colour adds `data-accent` and the tokens [colors.py](colors.py) derives from it,
  each checked against WCAG contrast.
- unfold's own markup reads `--color-base-*` / `--color-primary-*`: the dashboard theme sets them through
  `UNFOLD["COLORS"]` (ui/tokens.py), other themes in their tokens.css.

## Folders

```
themes/
  base/                    what every theme draws (not a theme, no Python)
    templates/             our templates: admin_portal/, ui/, components/, notifications/, admin/ (widgets)
    template_overrides/    copies of other apps' templates: admin/, unfold/, simple_history/, django_svelte_jsoneditor/
    css/                   the stylesheet's sources: tokens.css (Tailwind names), base, components/, unfold-skin.css
    js/                    the scripts: index.js (bundled into ui.js), boot.js, csp.js, components/
  dashboard/, unfold/      one folder per theme
    __init__.py            THEME = Theme(...)
    tokens.css             its tokens, light and dark
    DESIGN_SYSTEM.md       its look; CLAUDE.md: the rules for writing pages in it
    templates/, template_overrides/, css/, js/    only what differs from base/ (none yet)
  __init__.py, theme.py, loaders.py, checks.py, colors.py
```

A folder exists only once it holds a file: no theme needs empty `templates/`, `css/`, ... folders.

**Where a template is looked for**, first match wins:

1. the project's own folders (`TEMPLATES`' `DIRS`, `superapp/templates/`): a project's copy beats every theme's;
2. the active theme's `template_overrides/`, then its `templates/`;
3. `themes/base/template_overrides/`, then `themes/base/templates/`;
4. the apps' templates (unfold's, Django admin's, every other app's `templates/`).

Steps 2 and 3 are one template loader ([loaders.py](loaders.py)), which reads `SUPERAPP_THEME` at lookup.
`extend_superapp_settings` puts it in `TEMPLATES`, after Django's filesystem loader (`DIRS`) and before the
app-directories loader, writing out Django's default loaders to do so (`APP_DIRS` becomes that list). A project that
sets `TEMPLATES` after `extend_superapp_settings` runs adds `"superapp.apps.admin_portal.themes.loaders.Loader"`
itself, or system check `admin_portal.E203` reports it. Template names never say where a file lives, so moving one
between these folders changes nothing for a project that overrides it.

- **A theme's own template**: the same relative path in the theme's folder replaces base's copy in that theme only
  (`themes/unfold/templates/ui/list/filter.html` for `themes/base/templates/ui/list/filter.html`). Its
  `{% extends "ui/list/filter.html" %}` reaches base's copy, so it can change one block and keep the rest.
- **`templates/` or `template_overrides/`**: a name only we define goes in `templates/`; a copy of another app's
  template (unfold's, under the same name) in `template_overrides/`, pinned to the file it was copied from
  (`ui/lint/unfold_pins.py`, which reads every theme's).
- **A theme's own stylesheet**: `themes/<name>/css/index.css` (it may `@import` files beside it). `frontend/build.sh`
  imports it after the shared stylesheet into the same `ui.css`, which every theme loads: scope each rule to
  `:root[data-theme="<name>"]`.
- **A theme's own script**: `themes/<name>/js/index.js`, bundled into `ui.js` after base's `index.js`. Every theme
  loads it, so it acts only when `document.documentElement.dataset.theme` is `"<name>"`, or registers Alpine
  components only that theme's templates use.
- After changing any of them, run `frontend/dist.sh` and commit `static/admin_portal/theme/`
  (`tests/test_ui_assets.py` fails on a stale build).

## A theme in your own mini app

A project changes the look without copying the component: one of its mini apps holds a theme that builds on a
built-in one and changes only what it needs, and `SUPERAPP_THEME` names it by its path.

```
superapp/apps/acme_brand/
  theme.py                        THEME = Theme(...)
  theme/templates/                our templates it changes (optional)
  theme/template_overrides/       other apps' templates it changes (optional)
  static/acme_brand/tokens.css    its tokens
```

```python
# superapp/apps/acme_brand/theme.py
from pathlib import Path

from superapp.apps.admin_portal.themes import Theme

THEME = Theme(
    name="acme",
    label="Acme",                                       # shown in Settings > Appearance
    description="Acme's colours on the dashboard theme.",
    accent="#0B7A75",                                   # its brand colour (SUPERAPP_THEME_ACCENT still wins)
    extends="dashboard",                                # the built-in theme it builds on: "dashboard" or "unfold"
    folder=Path(__file__).resolve().parent / "theme",   # its templates/ and template_overrides/
    stylesheets=("acme_brand/tokens.css",),             # static files, after ui.css
    scripts=(),                                         # static files, deferred, after ui.js and before Alpine
)
```

```python
# the project's settings, or the mini app's own settings.py (extend_superapp_settings)
SUPERAPP_THEME = "superapp.apps.acme_brand.theme.THEME"
```

```css
/* static/acme_brand/tokens.css: only the tokens it changes, the names of dashboard/tokens.css */
:root[data-theme] { --primary: #0B7A75; --primary-hover: #096862; --bg-sub: #F4F7F6; }
:root[data-theme].dark { --primary: #3BB3AC; }
```

- `<html data-theme>` stays the built-in theme's name, so its compiled tokens and rules apply; the theme's
  stylesheet comes later and, scoped to `:root[data-theme]` and `:root[data-theme].dark`, wins over them.
- **Templates**: the project's own folders, then this theme's `folder`, then the built-in theme's, then
  `themes/base/`, then the apps' ([Folders](#folders)). Its copy of a template may `{% extends %}` the same name to
  change one block.
- **Scripts** load on every page while it is the theme; register Alpine components there for its own templates
  (the CSP build: themes/base/js/csp.js).
- **Tailwind classes** in its templates are built by the project's own stylesheet build (default-project's
  `make ui-css`, which scans `superapp/`), like every other template of the project.
- A mini app that sorts after `admin_portal` and sets `SUPERAPP_THEME` in its `settings.py` overrides the default;
  one that sorts before it keeps its value (`extend_superapp_settings` only sets it when nothing did).

## Adding a built-in theme

1. `themes/<name>/__init__.py` with `THEME = Theme(name=..., label=..., description=..., accent=...,
   folder=Path(__file__).resolve().parent)`, and register it in `THEMES` (`themes/__init__.py`).
2. `themes/<name>/tokens.css`: copy `dashboard/tokens.css`, keep every name, set every value in the light block and
   again in the `.dark` block. A token left out falls back to the dashboard theme's value.
3. Import it in `frontend/entry.css` after the others; run `frontend/dist.sh` and commit the build.
4. `DESIGN_SYSTEM.md` (what differs) and `CLAUDE.md` (the rules for writing pages) next to it.
5. Its own templates, stylesheet or script only for what the tokens can't change ([Folders](#folders)).
