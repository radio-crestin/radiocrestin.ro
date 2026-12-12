# Django SuperApp - Admin Portal

The admin for [Django SuperApp](https://github.com/django-superapp) projects. It runs on django-unfold and adds a clean
dashboard look: fast lists, read-only record pages, add and edit in drawers, settings pages, notifications and an
audit trail. Every admin built on `SuperAppModelAdmin` gets all of it, with no changes to the admin itself.

![Payments list](docs/screenshots/theme-list.png)

Python 3.13, Django 6.0, django-unfold 0.112 (exact pins in [requirements.txt](requirements.txt)).
It needs the [email app](https://github.com/django-superapp/django-superapp-email) too: production mail goes through it.
Settings › Mail is only a fallback: without a relay it prints mail to the log ([mail.py](settings_groups/mail.py)).
What changed in each version: [Changelog](#changelog).

## Quick start

Add it to a SuperApp project (created with `django_superapp bootstrap-project`):

```bash
cd my_superapp/superapp/apps
django_superapp bootstrap-app \
    --template-repo https://github.com/django-superapp/django-superapp-admin-portal ./admin_portal
cd ../.. && make migrate    # the app ships its own migrations: don't generate any for it
```

Register a model in one of your apps:

```python
from django.contrib import admin

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import Product


@admin.register(Product, site=superapp_admin_site)
class ProductAdmin(SuperAppModelAdmin):
    list_display = ["name", "active", "created"]
    search_fields = ["name"]
```

Or try it on its own. [example/](example/README.md) runs the component with a sample business; every screenshot
here comes from it:

```bash
cd example
uv venv --python 3.13 .venv && uv pip install --python .venv -r requirements.txt -r ../requirements.txt
.venv/bin/python manage.py migrate && .venv/bin/python manage.py seed_showcase
.venv/bin/python manage.py runserver 8000    # http://localhost:8000/portal/?dev-login=1
```

## Settings

All optional. Put them in the project's settings before `extend_superapp_settings` runs. Each one is explained where
it is read.

| Setting | Default | What it does |
|---|---|---|
| `SUPERAPP_SITE_NAME` | `"SuperApp"` | The admin's name. Settings › General can change it at runtime. ([settings.py](settings.py)) |
| `SUPERAPP_THEME` | the dashboard theme | The theme's import path: a built-in one or a theme in your own mini app. ([themes/](themes/README.md)) |
| `SUPERAPP_THEME_ACCENT` | the theme's | The brand colour, `#RRGGBB`. Contrast is kept in light and dark. ([themes/colors.py](themes/colors.py)) |
| `SUPERAPP_SITE_URL` | `""` | The public address used for absolute links, such as in emails. ([ui/links.py](ui/links.py)) |
| `SUPERAPP_HELP_URL` | `""` | Where the top bar's help button goes. ([templatetags/ui_shell.py](templatetags/ui_shell.py)) |
| `SUPERAPP_UI_CACHE` | `"default"` | The cache for sidebar counts, notifications and dashboard widgets. ([ui/shell.py](ui/shell.py)) |
| `SUPERAPP_ROLE_LABEL` | none | A callable (or its dotted path), request → str or None: the account's role under its name and under the site's, e.g. "Partner" for outside users who are staff too. ([ui/shell.py](ui/shell.py)) |
| `SUPERAPP_SIDEBAR_GROUPS` | `()` | The project's own sidebar groups and their order. ([sidebar.py](sidebar.py)) |
| `SUPERAPP_MONEY_FORMAT` | `""` | The dotted path of a function that formats amounts on record pages. ([ui/record.py](ui/record.py)) |
| `SUPERAPP_IMPORT_MAX_ROWS` | `5000` | The most rows an import file may have. ([ui/exchange_formats.py](ui/exchange_formats.py)) |
| `SUPERAPP_IMPORT_MAX_COLUMNS` | `500` | The most columns an import file may have. |
| `SUPERAPP_IMPORT_MAX_CHARS` | 10 M | The most characters of text in an import file, all its cells together. |
| `SUPERAPP_IMPORT_MAX_BYTES` | 5 MB | The largest import upload. |
| `SUPERAPP_IMPORT_MAX_UNPACKED_BYTES` | 50 MB | The most an Excel import (a zip) may unpack to. |
| `SUPERAPP_IMPORT_UPLOAD_LIFETIME` | `86400` | How long, in seconds, an import upload waits for its confirmation. ([ui/upload_store.py](ui/upload_store.py)) |
| `SUPERAPP_BODY_LIMITS` | built in | Raises or lowers the request body limits. ([middleware/body_limit.py](middleware/body_limit.py)) |
| `SUPERAPP_SERVER_TIMING_SLOW_MS` | `500` | The slow-request log threshold; `None` turns the log off. The Server-Timing header goes to superusers only. ([middleware/server_timing.py](middleware/server_timing.py)) |
| `SUPERAPP_AUDIT_DETAILS_MAX_BYTES` | `8192` | Audit details larger than this are kept as a preview. ([audit/services.py](audit/services.py)) |
| `SUPERAPP_AUDIT_TRUSTED_PROXIES` | none | Proxies whose forwarded client address the audit trail trusts. |
| `SUPERAPP_AUDIT_FORWARDING` | `None` | Forwards audit events to syslog or a SIEM. ([audit/forwarding.py](audit/forwarding.py)) |
| `SUPERAPP_HEALTH_STORAGE_PROBE_KEY` | `None` | A file in storage that the health check looks for. ([health.py](health.py)) |
| `SUPERAPP_SETTINGS_CHANGES` | apply at once | The class that applies Settings page changes, for example after an approval. ([settings_groups/changes.py](settings_groups/changes.py)) |
| `SUPERAPP_SETTINGS_SIDEBAR_GROUP` | `"administration"` | The sidebar group that holds Settings; `None` adds no item. ([settings_groups/setup.py](settings_groups/setup.py)) |
| `SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND` | the console | The mail backend used while Settings › Mail is off. ([settings_groups/mail.py](settings_groups/mail.py)) |

`extend_superapp_settings` ([settings.py](settings.py)) also wires up the middleware, the template loader and a
strict Content Security Policy, and sets Unfold's defaults. A value you set yourself wins. The error pages are opt-in;
how to switch them on is in [errors/pages.py](errors/pages.py).

## Where things are

Each feature's docstring explains how to use it.

| Feature | Code |
|---|---|
| Lists: views as tabs, filters, search, columns, row actions | [ui/admin.py](ui/admin.py) (`UIChangeListMixin`), [ui/list_views.py](ui/list_views.py), [ui/filters/](ui/filters/), [ui/columns.py](ui/columns.py) |
| Record pages: facts, modules, related tables, ordered lists, actions, timeline, notes | [ui/admin.py](ui/admin.py) (`UIDetailMixin`), [ui/record.py](ui/record.py), [ui/related_lists.py](ui/related_lists.py), [ui/record_actions.py](ui/record_actions.py), [ui/timeline.py](ui/timeline.py) |
| Add and edit in a drawer, a section in a dialog | [ui/containers.py](ui/containers.py) |
| Document editor and step-by-step status changes | [ui/editor.py](ui/editor.py), [ui/wizard.py](ui/wizard.py) |
| Import and export (CSV, Excel, JSON, YAML) with a preview, held to each person's access | [ui/data_exchange.py](ui/data_exchange.py), [ui/exchange_access.py](ui/exchange_access.py), [ui/exchange_formats.py](ui/exchange_formats.py) |
| Dashboards of widgets, per person | [ui/dashboard/](ui/dashboard/) |
| Pages of your own in the admin | [ui/views.py](ui/views.py) (`UIPage`, `ui_page`), [sites.py](sites.py) |
| Sidebar, search palette (Cmd/Ctrl+K), keyboard shortcuts | [sidebar.py](sidebar.py), [ui/search.py](ui/search.py), [ui/shortcuts.py](ui/shortcuts.py) |
| Notifications: `notify()`, the bell and its page | [notifications/](notifications/) |
| Settings pages: per app, personal, audited; sections of other apps on Personal details | [settings_groups/](settings_groups/), [settings_groups/profile.py](settings_groups/profile.py) |
| Inputs, widgets, structured input, diffs | [components/inputs/](components/inputs/), [widgets/](widgets/), [ui/structured_input.py](ui/structured_input.py), [ui/diffs.py](ui/diffs.py) |
| Audit trail | [audit/](audit/) |
| Admin actions only on POST | [utils/post_actions.py](utils/post_actions.py) |
| Error pages, request body limits, Server-Timing, health | [errors/](errors/), [middleware/](middleware/), [health.py](health.py) |
| Themes, design system and the rules for writing pages | [themes/README.md](themes/README.md), [themes/dashboard/DESIGN_SYSTEM.md](themes/dashboard/DESIGN_SYSTEM.md), [themes/dashboard/CLAUDE.md](themes/dashboard/CLAUDE.md) |
| System checks and management commands | [checks/](checks/), [management/commands/](management/commands/) |

Every component, with sample data, is in the gallery at `/<admin>/ui/gallery/`.

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/screenshots/theme-record.png" alt="A payment's record page"><br>A record page</td>
<td width="50%"><img src="docs/screenshots/theme-edit-drawer.png" alt="Editing a customer in a drawer"><br>Editing in a drawer</td>
</tr>
<tr>
<td><img src="docs/screenshots/admin-home-dark.png" alt="The overview in dark mode"><br>The overview, dark mode</td>
<td><img src="docs/screenshots/search-palette.png" alt="The search palette"><br>The search palette</td>
</tr>
<tr>
<td><img src="docs/screenshots/theme-import-preview.png" alt="An import's preview"><br>An import, checked before it saves</td>
<td><img src="docs/screenshots/audit-trail.png" alt="The audit trail"><br>The audit trail</td>
</tr>
<tr>
<td><img src="docs/screenshots/settings-page.png" alt="The settings page"><br>Settings</td>
<td><img src="docs/screenshots/theme-gallery.png" alt="The component gallery"><br>The component gallery</td>
</tr>
</table>

More are in [docs/screenshots/](docs/screenshots/). [take.mjs](docs/screenshots/take.mjs) takes them all again.

## Working on the component

- **Tests:** `cd example && .venv/bin/python manage.py test superapp.apps.admin_portal superapp.apps.showcase`.
- **CSS and JS:** after changing a template, stylesheet or script, run `frontend/dist.sh` (Docker). It rebuilds
  `static/admin_portal/theme/`; commit the result. A test fails while that build is out of date.
- **Own names:** the component never writes its own package's name in code: its imports are relative, and a dotted
  path is `here(".ui.formats")` ([package.py](package.py)), so it works in a folder of another name
  ([tests/test_rename_safe.py](tests/test_rename_safe.py) checks it).
- **Commits:** Conventional Commits. A merge to `main` publishes the release, with notes written from the commits
  ([.github/workflows/on_push.yml](.github/workflows/on_push.yml)).

## Changelog

[CHANGELOG.md](CHANGELOG.md) lists every version's changes, and the steps to do by hand after `copier update`. Names
that were replaced still work for a while, and their docstrings say what replaced them, as in
[helpers/](helpers/__init__.py).
