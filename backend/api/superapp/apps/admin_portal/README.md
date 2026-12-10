# Django SuperApp - Admin Portal
[CHANGELOG.md](CHANGELOG.md) lists the changes of every version and the upgrade steps to do by hand after `copier update`.

Requires Python 3.13, Django 6.0 and django-unfold 0.111 (exact versions in `requirements.txt`).

### What you get

Screenshots from a demo project: the API connections, Inventory and Organizations entries are its own apps, and the
Audit trail sidebar link is added as shown under "Audit trail" below.

![Search palette](docs/screenshots/search-palette.png)
**Search palette** (Cmd/Ctrl+K): finds sidebar pages, "New …" for the models you may add, and list actions.

![Audit trail](docs/screenshots/audit-trail.png)
**Audit trail**: who changed, ran or signed in to what, when and from where; tabs, filters, search and CSV export.

![Secret and markdown widgets](docs/screenshots/secret-and-markdown-widgets.png)
**Widgets**: `secret_fields` stay masked (reveal and copy buttons while editing); `MarkdownEditorWidget` edits text with a preview.

![Settings](docs/screenshots/settings-saved.png)
**Settings**: every app's settings groups on one page, changed by users with the permission and recorded in the audit trail.

![Error page](docs/screenshots/error-page.png)
**Error pages**: 400 to 503 and CSRF failures in the admin's look, with a way back and no technical details.

![Admin home, dark theme](docs/screenshots/admin-home-dark.png)
**Sidebar and themes**: each app adds its own sidebar group; unfold's light, dark and system themes.

### Getting Started
1. Create the project with `django_superapp bootstrap-project` (run `django_superapp docs` to download the latest best practices).
2. Setup `admin_portal` app using the below instructions:
```bash
cd my_superapp;
cd superapp/apps;
django_superapp bootstrap-app \
    --template-repo https://github.com/django-superapp/django-superapp-admin-portal ./admin_portal;
cd ../../;
```
3. `make migrate`: the app ships its migrations (`superapp.yml`: `migrations: shipped`); don't generate any for it in
the project.

### Documentation
Run `django_superapp docs` to download the latest best practices.

### Site name

Set `SUPERAPP_SITE_NAME = _("My Project")` in the project's `superapp/settings.py` (before
`extend_superapp_settings` runs) to name the admin. It defaults to "SuperApp", so the component file stays unedited.
A site name set on the Settings page (Settings > General, below) wins over it.

### Admin theme

Every admin gets a new look on top of unfold: a sidebar and top bar with the search palette, lists
with tabs, a filter sheet and a row menu, record pages as cards that edit in place, adding in a dialog over the
list, toasts, and Roboto with inline SVG icons. It is unfold underneath: the same `ModelAdmin` options, actions,
filters, inlines and widgets work, and nothing has to change in a project's admins.

![Items list](docs/screenshots/theme-list.png)
**Lists**: search, filters in a sheet, sortable columns, a "…" menu per row (Open, the admin's row actions, History).

![Record page](docs/screenshots/theme-record.png)
**Record pages**: each fieldset is a card in read mode; Edit opens it in place, Save stores just that card.

![Editing a card](docs/screenshots/theme-edit-card.png)
**Editing**: unfold's and the component's widgets inside the card (here `secret_fields` and `MarkdownEditorWidget`).

![Add dialog](docs/screenshots/theme-add-dialog.png)
**Add dialog**: "Add …" opens the add form over the list (a form whose widgets bring scripts opens as a page).

![Dark theme](docs/screenshots/theme-list-dark.png)
**Light, dark and system** themes, picked in the account menu at the bottom of the sidebar.

![Component gallery](docs/screenshots/theme-gallery.png)
**Component gallery** (`admin:ui_gallery`, `/<admin>/ui/gallery/`): every component with sample data, for building
pages of your own (also the column chooser, the structured input, the diff view and the date formats below).

**Which page an admin gets.** An admin keeps unfold's own list, record or add page where the theme's could lose
something it set up: a template of its own (`change_list_template`, `change_form_template`, `add_form_template`),
a sortable list or inline (`ordering_field`), horizontal filters, `conditional_fields`, or an `add_view` of its own.
An admin can also say it: `ui_list = False`, `ui_detail = False`, `ui_add_dialog = False` (or `True` to insist).
More per-admin options (tabs with `ui_quick_filters`, `ui_summary`, `ui_add_fields`, `ui_quick_look`, cards with
`ui_card_templates`, ...) are listed in the docstrings of `ui/admin.py`.

**Pages of your own.** Subclass `ui.views.UIPage` (or `UIFormPage`, `UIModelPage`), set `title`, `template_name`
and `permission` (`None`: every user the admin lets in; `"app.codename"` or a list: Django permissions; or a
callable), and add it with `ui_page(MyPage, "my-page/", "my_page")` in `extend_superapp_admin_urlpatterns`. The
templates use the components in `templates/ui/components/` (`{% component "ui/components/callout.html" ... %}`);
the gallery shows each one.

**Settings** (all optional; set them in the project's `superapp/settings.py` or the environment it reads):

| Setting | Default | What it does |
|---|---|---|
| `SUPERAPP_IMPORT_MAX_ROWS` | `5000` | Rows an import file may have. |
| `SUPERAPP_IMPORT_MAX_BYTES` | `5242880` (5 MB) | The largest file an import takes. |
| `SUPERAPP_IMPORT_MAX_UNPACKED_BYTES` | `52428800` (50 MB) | What an Excel file (a zip) may unpack to. |
| `SUPERAPP_IMPORT_UPLOAD_LIFETIME` | `86400` (a day) | Seconds an uploaded import file waits for Confirm before it is removed. |
| `IMPORT_EXPORT_TMP_STORAGE_CLASS` | unset (the database) | django-import-export's setting: where an import file waits for Confirm. |
| `IMPORT_FORMATS` / `EXPORT_FORMATS` / `IMPORT_EXPORT_FORMATS` | unset (CSV, Excel, JSON, YAML) | django-import-export's settings: the formats offered (bounded while read). |
| `IMPORT_EXPORT_IMPORT_PERMISSION_CODE` / `_EXPORT_PERMISSION_CODE` | unset | django-import-export's settings: a model permission import or export needs on top of add and change, or view. |
| `SUPERAPP_UI_CACHE` | `"default"` | The cache the shell keeps sidebar counts in. |
| `SUPERAPP_SITE_URL` | unset | The address people open the project at (`https://admin.example.com`, no path), for `web_url()` (see "Absolute links"). Only needed once code builds such a link. |
| `FORMAT_MODULE_PATH` | `["superapp.apps.admin_portal.ui.formats"]` | Django's own setting, set only when the project hasn't: the date formats below. `None` keeps Django's. |

**How projects get the CSS.** The stylesheet (`static/admin_portal/theme/ui.css`) is compiled from unfold's own
Tailwind source plus the theme (`frontend/`), so every class unfold's templates and Python use exists, as in
unfold's shipped file; the scripts, htmx, Alpine and the fonts are built files too. They ship with the component:
a project needs no Node to run it. Tailwind classes that only a project's own templates use (and unfold doesn't)
need the project's build: default-project's `ui-assets` Docker stage runs `frontend/build.sh --scan superapp
--css-only` and writes `superapp/static/admin_portal/theme/ui.css` (`make ui-css` runs it by hand; `make
start-docker` runs it before collectstatic). A changed file under `frontend/`, `templates/` or
`template_overrides/` of this component needs `frontend/dist.sh` (Docker only) and the rebuilt files committed;
`tests/test_ui_assets.py` fails on a stale build.

**Alpine without eval and the Content Security Policy.** Every admin page runs htmx 2 and Alpine's CSP build,
which evaluates no code: its expressions are parsed (one expression per attribute, no globals). With neither
`SECURE_CSP` nor `SECURE_CSP_REPORT_ONLY` set, admin_portal enforces `strict_csp()` (`SECURE_CSP`): scripts only from
the site or with the request's nonce, no inline handlers, no `'unsafe-eval'`, styles inline allowed (unfold writes
`style=""`). A project's own policy is left as it is (default-project sets the same one itself).

What unfold wrote for Alpine's standard build is rewritten for the CSP build, so unfold's own pages work too:

- `frontend/js/csp.js` registers unfold's components as Alpine data (`theme`, `searchCommand`, `unfoldArrayWidget`),
  puts unfold's `sortRecords` / `moveRecords` on the page's root data (sortable lists and inlines,
  `ordering_field`), and adds directives and magics for what templates wrote inline (`x-select-model`,
  `$goKeepingHash`, `$here`, `$do`, ...: the list is at its top);
- `template_overrides/` overrides the unfold templates whose expressions it can't run: the change form's action,
  the horizontal filters (an inline `oninput`), unfold.contrib.forms' `ArrayWidget`, unfold.contrib.simple_history's
  history rows, conditional fields (`unfold/helpers/fieldset_row.html` with `ui_changeform_condition`) and the
  page links (`ui_paginator_number`). Each says what it changes; keep them in step when unfold is upgraded
  (`ui/lint/unfold_pins.py` fails when unfold changes one of them). Form widgets render through the project's
  templates (`FORM_RENDERER = "django.forms.renderers.TemplatesSetting"`, set when the project has none), so the
  widget overrides apply too.

The build checks it (`frontend/lint/alpine_csp.mjs`, run by `build.sh`): every Alpine expression in the scanned
templates, in unfold's templates and in those of the unfold.contrib apps admin_portal installs (the ones overridden
here excepted) is parsed with the CSP build's own parser, and inline handlers, `javascript:` URLs and inline
`<script>` blocks without the nonce are refused. One it finds fails the build: the component's (`frontend/dist.sh`)
and a project's (default-project's `ui-assets` stage scans every app's templates). Write an inline script as a
static file (data through `json_script` or `data-` attributes) or give it `nonce="{{ csp_nonce }}"`; Unfold's
`conditional_fields` expressions must be ones the CSP build can parse (comparisons, `&&`, `||`, no globals).

**Everything from the project's own static files.** No page loads anything from another host (no CDN, no font
service), so a project runs without internet access and the policy names no other host: `'self'` (plus the
project's own static file bucket) for scripts, styles, fonts and images, on every page, GraphiQL and the API docs
included. Third-party browser files sit in the component's static folder at exact versions, listed in `vendor.json`
(npm package, version, the file in its tarball, licence, SHA-256); `python3 vendor.py check` verifies them (the tests
run it) and `python3 vendor.py refresh` downloads the pinned versions again from the npm registry, checks each
tarball against the registry's integrity hash and records the new SHA-256:

| File | Package | Licence |
|---|---|---|
| `js/apex.min.js` | apexcharts 3.48.0 | MIT |
| `vendor/easymde/easymde.min.{js,css}` | easymde 2.20.0 | MIT |
| `vendor/font-awesome/` (CSS, woff2) | font-awesome 4.7.0 | OFL-1.1 and MIT |
| `theme/vendor/htmx.min.js` | htmx.org 2.0.11 | 0BSD |
| `theme/vendor/alpine.min.js` | @alpinejs/csp 3.17.6 | MIT |
| `theme/fonts/*.woff2` | @fontsource/roboto, roboto-mono 5.3.1 | OFL-1.1 |

`manage.py check` reports a template or static stylesheet of any installed app that loads a script, stylesheet,
font or image from another host (`admin_portal.E003`, `offline_assets.py`; links people click are fine), and
`tests/test_offline_assets.py` fails on it: vendor such a file into the app's static folder instead.

### Your preferences

![Account menu](docs/screenshots/theme-account-menu.png)

The account menu at the bottom of the sidebar saves the person's theme (Light, Dark, System) and language on the
server (`admin_portal.UserPreference`, one row per person; blank means not chosen), so they follow the person to every
browser. The buttons post to `admin:ui_preferences` (`/<admin>/ui/preferences/`, POST, signed in); a value it doesn't
know is refused (400) and nothing is saved.

`LanguagePreferenceMiddleware` makes a signed-in person's saved language win over the browser's. admin_portal's
settings insert it after Django's `LocaleMiddleware` and after `AuthenticationMiddleware` (it reads `request.user`;
Django's own order puts the locale first), whatever order the apps' settings run in; without `LocaleMiddleware` it is
not added (nothing would apply a language per request). A project that sets `MIDDLEWARE` after the apps ran adds
`superapp.apps.admin_portal.ui.preferences.LanguagePreferenceMiddleware` there itself; `manage.py check` warns when it
is missing (`admin_portal.W104`) or before either of them (`admin_portal.W105`). Run `manage.py migrate` after
updating.

### Columns

![Column chooser](docs/screenshots/theme-columns.png)

Every admin list has "Columns" next to its search: a box per column, the choice saved per person and list
(`admin_portal.ColumnChoice`). The first column (it opens the record), the `list_display_links` and `list_editable`
columns and columns without a heading always stay. It is on the theme's list and on unfold's list (including
django-import-export's, which draws its list inside it).

```python
class OrderAdmin(SuperAppModelAdmin):
    list_display = ("number", "customer", "status", "total", "created_by", "updated_at")
    default_hidden_columns = ("created_by", "updated_at")  # hidden until the person chooses
```

An admin with a `change_list_template` of its own keeps that template and shows every column; set `ui_columns = True`
when that template includes `ui/portal/columns.html` (it needs `column_choice` and `columns_field` from the context,
which the admin passes). `ui_columns = False` turns the chooser off for one admin. Saving needs the list's view
permission, and only names of the admin's own columns are stored.

### Structured input

![Structured input](docs/screenshots/theme-structured-input.png)

`StructuredInput` edits a list or a small JSON object row by row. The field stays a textarea (what the form submits,
and what shows without JavaScript); the theme's script builds the editor next to it and writes every change back, so
the server validates exactly what it did before. "Form / JSON" (or "Form / Text") shows the text.

```python
from superapp.apps.admin_portal.ui.structured_input import StructuredInput

class ShippingForm(forms.ModelForm):
    class Meta:
        widgets = {
            "copies_to": StructuredInput(kind="list", value_format="lines"),  # one item per line
            "tags": StructuredInput(kind="list"),                             # a JSON array
            "surcharges": StructuredInput(kind="map"),                        # a JSON object of names and values
            "extra": StructuredInput(kind="json"),                            # any JSON, checked as you type
        }
```

`value_format` is `"json"` (default), `"lines"` or `"comma"` (lists only); `options={"multiline": True}` gives list
items small text areas. The widget brings no script of its own (the editor is in the theme's `ui.js`) and puts its
data in an attribute, so it works inside edit cards and the add dialog, which htmx swaps in, under the strict CSP.

### Diff view

![Diff view](docs/screenshots/theme-diff.png)
![Diff view, dark](docs/screenshots/theme-diff-dark.png)

`ui/diffs.py` and `ui/components/diff.html` show what changed between two versions: a summary, a list that jumps to
each entry, and a card per entry with a unified and a side-by-side diff (remembered in the browser), line numbers,
the changed words marked, unchanged lines folded and large files collapsed.

```python
from superapp.apps.admin_portal.ui import diffs

view = diffs.build([
    diffs.Change("config/billing.toml", old_text, new_text),
    diffs.Change("customer", json.dumps(before), json.dumps(after), kind=diffs.FIELDS, title="Customer C-10992"),
    diffs.Change("payment_api_key", old_key, new_key, secret=True),  # only "changed", never a value
])
```
```django
{% include "ui/components/diff.html" with view=view %}
```

`kind=diffs.FIELDS` compares two JSON objects key by key (a record's fields, a settings object) with the JSON diff one
click away. Entries that didn't change are left out. Every text is escaped in Python, and the work is bounded: a file
over `MAX_FILE_BYTES` (256 KB) or `MAX_FILE_LINES` (4000), or past the page's `PAGE_LINE_BUDGET` (20000 lines), shows
as "too large to compare here". The script (folding, the side-by-side switch) is in the theme's bundle; without it
everything is shown.

### Import and export

![Import dialog](docs/screenshots/theme-import-dialog.png)
**Step 1**: the file (the format is picked from its name), a template file per format and what goes in each column.

![Import preview](docs/screenshots/theme-import-preview.png)
**Step 2**: every row checked before anything is saved: what is new, what changes (old and new value) and the rows
left out with their problem. Confirm saves the rest, all of them or none.

![Refused file, dark](docs/screenshots/theme-import-refused-dark.png)
**A refused file** says why in plain words; nothing is stored.

![Export dialog](docs/screenshots/theme-export-dialog.png)
**Export**: the rows of the list as it is filtered and searched, the list's columns ticked, the other fields folded.

`SuperAppModelAdmin` is django-import-export's `ImportExportModelAdmin`; an admin imports and exports once it names a
resource (`resource_classes = [OrderResource]`). On the theme's list "Import" and "Export" in the list's "…" menu open
as dialogs over it; each step is also a page of its own (`/<admin>/<app>/<model>/import/`, `.../export/`), which is
what opens without JavaScript. An admin on unfold's list (see "Which page an admin gets") or with an
`import_template_name` / `export_template_name` of its own keeps django-import-export's pages, with the formats,
limits, storage, permissions and audit below all the same. `ui_exchange_dialogs = False` keeps them for one admin.

- **Columns and templates.** The import lists its columns (name, label, required or not, an example and what goes in
  it, read from the model's fields) and offers a template file per format with every column and one example row
  (`admin:<app>_<model>_import_template`, `.../import-template/<csv|xlsx|json|yaml>/`); the Excel template has a
  second sheet that describes the columns. Override `get_import_columns(request)` (a list of
  `ui.data_exchange.ImportColumn`) for words of your own.
- **Rows with a problem** are listed in the preview and left out; the others can be confirmed.
  `import_partial = False` on an admin: one bad row refuses the whole file. Confirm saves in one transaction, so a
  problem found only then (the data changed since the preview) saves nothing and says so.
- **Formats** (`ui/exchange_formats.py`): CSV, Excel (XLSX), JSON and YAML, with readable names in the format list.
  Reading is bounded: the upload size is checked before it is stored, each format stops at the row limit while it
  reads, an Excel file (a zip) may unpack to at most `SUPERAPP_IMPORT_MAX_UNPACKED_BYTES` (checked before it is
  opened), JSON and YAML must be a list of rows nested no deeper than a table, and YAML anchors and aliases are
  refused. A CSV file that isn't UTF-8 or can't be read says why. Exports put a `'` before text cells a spreadsheet
  would run as a formula (`=`, `+`, `-`, `@`, ...). The project's own `IMPORT_FORMATS`, `EXPORT_FORMATS` or
  `IMPORT_EXPORT_FORMATS` (django-import-export's settings) and an admin's `import_formats` / `export_formats` win;
  wherever they list django-import-export's plain CSV, XLSX, JSON or YAML class, the bounded one is used.
  admin_portal pins `openpyxl` and `PyYAML` so Excel and YAML are available (run `make lock` after updating).
  A limit that is no positive whole number stops `manage.py check` (`admin_portal.E107`).
- **Upload store** (`ui/upload_store.py`). Between the preview and Confirm the file waits in the database
  (`admin_portal.ExchangeUpload`), so Confirm works when it reaches another container or process, without a shared
  folder. It is removed after Confirm, when the preview has nothing to confirm, and when it is older than
  `SUPERAPP_IMPORT_UPLOAD_LIFETIME` (every new upload removes the expired ones; `manage.py clear_import_uploads` does
  it on a schedule). A project's `IMPORT_EXPORT_TMP_STORAGE_CLASS` or an admin's `tmp_storage_class` wins. Run
  `manage.py migrate` after updating.
- **Permissions** are plain Django: an import needs the admin's add and change permissions, an export its view
  permission, each on top of django-import-export's `IMPORT_EXPORT_IMPORT_PERMISSION_CODE` /
  `IMPORT_EXPORT_EXPORT_PERMISSION_CODE` when the project sets them (`"import"` / `"export"` then need the model's
  `import_<model>` / `export_<model>` permission, which the project creates). Without the permission the menu item
  is gone and the page answers 403. For a rule of your own, return the reason from `get_import_refusal(request)`:
  the import is refused with that text, and recorded.
  ```python
  class GroupAdmin(SuperAppModelAdmin):
      resource_classes = [GroupResource]

      def get_import_refusal(self, request):
          return _("Groups come from the directory sync.") if settings.DIRECTORY_SYNC else None
  ```
- **Audit trail.** Every import ("Imported", `data.import`) and export ("Exported", `data.export`) is an entry with
  the model, the format, the file name and the counts (an export also its fields and filters; never a cell value),
  and so is a refused file, a failed import and a denied one (`audit_admin = False` turns them off with the
  admin's other entries).

The resource decides which rows an import can touch: an `id` column updates the row with that id, also one the
admin's `get_queryset` hides. Scope a resource's `get_queryset` (or leave `id` out of its `import_id_fields`) where
that matters.

### Absolute links

Mails, notifications and chat messages need absolute links; never build them from the request's Host header (the
client sends it). Set `SUPERAPP_SITE_URL = "https://admin.example.com"` and use `web_url(path)`:

```python
from superapp.apps.admin_portal.ui.links import web_url

web_url(reverse("admin:index"))  # "https://admin.example.com/portal/"
```

`web_url()` takes a path on this site only (one leading `/`). Without the setting it raises `ImproperlyConfigured` when
called, so a project that never builds such links needs nothing; `manage.py check` warns (`admin_portal.W106`) only
about a value that is set and malformed.

### Date formats

Dates and times read `15.10.2026, 11:21` in German and `15 Oct 2026, 11:21` in English (day first,
24-hour clock) instead of Django's `Oct. 15, 2026, 11:21 a.m.`: `ui/formats/{de,en}/formats.py` set the display
formats; input formats stay Django's. admin_portal sets `FORMAT_MODULE_PATH` only when the project hasn't; set
`FORMAT_MODULE_PATH = None` to keep Django's formats, or a list of your own modules (put `"superapp.apps.admin_portal.ui.formats"`
after yours to keep these for the languages you don't cover).

### Widgets

**Secret fields.** List credential fields on an admin and they render masked, with buttons to reveal and copy the value:
```python
class LLMProviderAdmin(SuperAppModelAdmin):
    secret_fields = ("api_key", "service_account_json")
```
Text and JSON fields get `SecretTextarea` (blurred while it holds a value), all others `SecretInput`.
Both can also be set explicitly as widgets. `PasswordToggleWidget` still works but is deprecated in favour of `SecretInput`.

**Markdown editor.** `MarkdownEditorWidget` is an EasyMDE editor for prompt or instruction text fields, with preview and
side-by-side toggles. EasyMDE and Font Awesome are vendored under `static/admin_portal/vendor/`, so no CDN is needed:
```python
formfield_overrides = {models.TextField: {"widget": MarkdownEditorWidget}}
```

### Inline CSV copy/paste

A `SuperAppTabularInline` can show "Copy as CSV" and "Import from CSV" buttons in its heading: the first copies the
rows as tab-separated text (pastes into a spreadsheet), the second fills the matching rows from the clipboard.
```python
class StepInline(SuperAppTabularInline):
    model = Step
    display_copy_action = True
    display_paste_action = True
```
The inline's template (`admin_portal/edit_inline/tabular.html`) includes `admin/edit_inline/tabular.html` unchanged
(unfold's, or your own override of it) and adds the buttons; nothing of unfold's markup is copied.

### Sidebar

Apps add their sidebar entries in their own `settings.py` by appending, never by assigning `UNFOLD` or its
`SIDEBAR` / `navigation`:
```python
def extend_superapp_settings(main_settings):
    main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).append(
        {"title": _("Sample App"), "items": [...]}
    )
```
App settings run in alphabetical order. admin-portal merges its `UNFOLD` defaults into whatever an app sorting
before it (or the project) already set, so this works for every app name.

`UNFOLD["SIDEBAR"]["navigation"]` items (also nested ones, unfold's subnavigation) may have a callable `title`
taking the request; items the user has no `permission` for and groups left without items are hidden.

### Sidebar builder

`sidebar.py` adds entries into groups whose order is fixed, whatever order the apps' settings run in:
```python
from superapp.apps.admin_portal.sidebar import add_sidebar_item, allowed, register_sidebar_group

def extend_superapp_settings(main_settings):
    register_sidebar_group(main_settings, "reports", _("Reports"), order=20)
    add_sidebar_item(main_settings, "reports", {
        "title": _("Open invoices"),
        "icon": "receipt",
        "link": reverse_lazy("admin:billing_invoice_changelist"),
        "permission": "billing.view_invoice",        # or a list (all required), or a callable(request)
        "count": "billing.sidebar.open_invoices",   # or a callable(request) -> number or short text
    }, order=10)
    add_sidebar_item(main_settings, "reports", {
        "title": _("Exports"),
        "items": [                                    # sub-items; the parent needs no link
            {"title": _("Daily"), "link": "/portal/exports/daily/", "permission": allowed("billing.export_invoice")},
        ],
    }, order=20)
```
- Groups are sorted by `order`, items by theirs (smaller first); ties are broken by group key and link, so the
  result is the same in every project. A group used before anyone declared it is created after the declared ones.
- The project names, orders or renames groups in its own settings, before the apps run; this wins over what the apps
  declare: `SUPERAPP_SIDEBAR_GROUPS = [{"key": "reports", "title": _("Reports"), "order": 5}]`. Unfold's group options
  (`separator`, `collapsible`) can be given there or to `register_sidebar_group`.
- A permission given as text with one dot (`"app_label.codename"`) is a Django permission; pass a callable for
  anything else (unfold reads other text as an import path).
- `count` is computed per request, only for items the user may see, and shown as the item's badge (0 or None show
  none). If it raises, the error is logged and the item shows no badge: the sidebar still renders. Keep it cheap
  (one indexed count): it runs on every admin page. Unfold shows badges on top-level items only.
- Titles are shown as text (escaped); wrap a title in `format_html` / `mark_safe` yourself to show HTML.
- Groups appended the old way (the pattern under "Sidebar") have no `order`: they count as 500 and keep their order
  among themselves. A project that only appends sees no change.

### Search palette

Unfold's search palette (Cmd/Ctrl+K) finds the models whose name matches. admin-portal sets its
`UNFOLD["COMMAND"]["search_callback"]` to `search.search_callback`, which adds what the user may open:
- the sidebar's pages and sub-items, by title;
- "New …" for the models the user may add;
- the list actions (`actions_list`) of the models the user may view, as unfold's action permissions allow.

The palette never runs an action: a result links to the action only when a GET can't run it (the action has a
dialog, is marked `@shows_own_page`, or POST-only actions are on and the GET asks first); otherwise it links to the
list where the action's button is. Unfold caches each user's results for five minutes.

A `search_callback` set before admin-portal's settings run wins (call `search_callback(request, term)` from your own to keep them). For records, turn on unfold's
own `UNFOLD["COMMAND"]["search_models"]` (it uses each admin's search fields and queryset).

### Custom admin pages

`extend_superapp_admin_urlpatterns` takes `{"path", "view", "name"}` dicts, which are wrapped as admin pages with the
sidebar and app list in their context, or ready-made `URLPattern` objects, which are used as they are.

### POST-only admin actions

Unfold's list, detail and row actions are links, so an action would run on a plain GET: a link anywhere (a chat
message, an intranet page) could make a signed-in admin run it. Every action of a `SuperAppModelAdmin` runs only on
a POST (CSRF-checked). A GET of an action URL shows a
confirmation page whose button POSTs the action (red for `variant=ActionVariant.DANGER`); other methods get 405.
Actions with an Unfold dialog keep their dialog. Actions that only open a page or redirect to one (a preview, a log
view, an external UI) must stay links: mark them with `@shows_own_page` above `@action`:
```python
from superapp.apps.admin_portal.post_actions import shows_own_page

@shows_own_page
@action(description=_("Open Dev UI"), url_path="open-dev-ui")
def open_dev_ui(self, request, object_id): ...
```
An admin can opt out with `post_only_actions = False` and override `action_confirm_template` (default
`admin_portal/action_confirm.html`). An unmarked action that only opens a page asks first (the confirmation page):
mark it with `@shows_own_page`.

The guard finds the action URLs through unfold 0.111 internals. If an unfold version changes them, it fails closed:
the admin refuses to build its URLs (`ImproperlyConfigured`) and `manage.py check` reports `admin_portal.E001`,
instead of serving the actions unguarded. Keep django-unfold at the version in `requirements.txt`.

### Server-Timing

```python
SUPERAPP_SERVER_TIMING_SLOW_MS = 500   # default 500; None turns the slow-request log off
```
Responses get a `Server-Timing` header (query count, database time, total time; the browser's network panel shows it)
for staff users, and for everyone when `DEBUG` is on. Requests slower than the threshold are logged as warnings on
`superapp.apps.admin_portal.server_timing`. The middleware is in `MIDDLEWARE` right after
`SecurityMiddleware`. Subclass `ServerTimingMiddleware` and override
`shows_timing(request)` for other visibility rules.

### Audit trail

Who did what, when and from where, in an append-only table (`AuditEvent`). Run `manage.py migrate` after updating:
the component ships the table and, on PostgreSQL, a trigger that refuses `UPDATE` and `DELETE` of audit rows for every
role, the table's owner included (the model and its queryset refuse it too; `TRUNCATE` stays possible for
`manage.py flush` and test databases). Deleting a user keeps their entries: `actor` has no database constraint and
`actor_label` keeps the name.

**Written automatically:**
- every add, change and delete on a `SuperAppModelAdmin` page (the changed fields' labels and inline rows, never their
  values; a save that changed nothing writes nothing), every Django bulk action (the selected IDs) and every unfold list,
  row, detail, submit-line and hidden action (failed when it raises, denied on `PermissionDenied`; dialog actions when
  submitted; `@shows_own_page` actions are not recorded). `audit_admin = False` turns this off for one admin;
- sign-ins, sign-outs and failed sign-ins, from Django's own authentication signals (the admin login, django-allauth,
  any view that calls `login()` or `authenticate()`).

**Written by your code** for what a generic entry can't say:
```python
from superapp.apps.admin_portal.audit import Result, acting, record

record("invoices.send", request=request, obj=invoice, details={"to": invoice.email})
record("imports.run", result=Result.FAILED, details={"reason": "file too large"})
with acting(label="nightly-sync"):  # a command or background job names itself
    record("sync.done", details={"rows": 120})
```
`record()` called without `request` still names the signed-in user and address of the current request (the
`AuditContextMiddleware`, added after Django's `AuthenticationMiddleware`). When your code records an entry while an
admin page saves, the automatic entry for that save is left out. Values under secret-looking keys (`password`,
`token`, `api_key`, ...) become `[redacted]`, and `details` is bounded: long strings, long lists and deep nesting are
cut, anything still larger than `SUPERAPP_AUDIT_DETAILS_MAX_BYTES` (default 8192) is replaced by a preview.

**Names on the page.** Admin entries are named by the page itself ("Added: invoice", "Ran “Send” on invoice").
Your own keys show as a readable form of the key (`billing.export_ran` becomes "Billing: export ran",
`something_custom` becomes "Something custom"), or as the label your app registers for them in its
`AppConfig.ready()`:
```python
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.audit import register_action_labels

class BillingConfig(AppConfig):
    def ready(self):
        register_action_labels({"billing.export_ran": _("Invoices exported"), "invoices.send": _("Invoice sent")})
```
Labels are looked up when the page is shown, so the order in which apps start doesn't matter, and entries recorded
before the label existed get it too. Use `gettext_lazy`. A registered label also replaces a built-in name (e.g.
`auth.sign_in`). The CSV export and the entry's tooltip keep the raw key.

**The page** (Administration > Audit events, `/portal/admin_portal/auditevent/`) needs `admin_portal.view_auditevent`;
tabs for all entries, changes, sign-ins and failures, filters, search and a read-only entry page. "Export CSV" exports
the filtered list (cells that a spreadsheet would run as a formula are prefixed with `'`), needs
`admin_portal.export_auditevent` and is itself recorded. No sidebar entry is added; to add one with the sidebar
builder (or append the same dict to a group the old way):
```python
add_sidebar_item(main_settings, "administration", {
    "title": _("Audit trail"), "icon": "history", "link": reverse_lazy("admin:admin_portal_auditevent_changelist"),
    "permission": "admin_portal.view_auditevent",
})
```

**Client address.** `REMOTE_ADDR`, unless the connection comes from a proxy in `SUPERAPP_AUDIT_TRUSTED_PROXIES`
(networks, e.g. `["172.16.0.0/12"]`): then the right-most `X-Forwarded-For` entry that isn't a trusted proxy. Without
the setting the header is never believed, so a client can't name any address it likes.

**Forwarding to syslog / a SIEM** (off by default):
```python
SUPERAPP_AUDIT_FORWARDING = {
    "host": "siem.example.com",
    "port": 6514,
    "protocol": "tls",  # "tls" (default), "tcp" or "udp" (old servers only: lost datagrams are lost for good)
    "ca_file": "/etc/ssl/siem-ca.pem",  # tls: the CA of the server's certificate (default: the system CAs)
    "tag": "superapp-audit",
}
```
While it is set, each entry also gets an outbox row in the same transaction. `manage.py forward_audit_events` sends
the outbox in order (RFC 6587 octet counting on tcp/tls) and removes the rows only after the batch went out: run it
with `--loop 5` as a sidecar, or call `superapp.apps.admin_portal.audit.forwarding.forward_all()` from a periodic
Celery task. An entry whose transaction commits late is still sent (there is no cursor to fall behind), and an
unreachable server leaves the entries queued for the next run. Rows queued while forwarding was on stay queued if it
is turned off, and go out when it is turned on again.

### Health check

The health checks, `/healthz`, `/readyz`, the Platform health page and `manage.py health` are the health component
(`superapp.apps.health`, its own repository) since this version; admin-portal works without it. With it installed,
this app's `health.py` adds one check, `storage` ("File storage", not critical).

It only reads: it asks the default storage whether `health-probes/read-probe.txt` exists (one `exists()` call, a HEAD
request on S3 with django-storages) and passes when the storage answers, found or not, so nothing is written on every
check. On S3 a missing object answers 404 only with `s3:ListBucket`; without it S3 answers 403 and the check fails, so
either allow it or point `SUPERAPP_HEALTH_STORAGE_PROBE_KEY` at an object that exists (it must then be found):
```python
SUPERAPP_HEALTH_STORAGE_PROBE_KEY = None       # e.g. "health/probe.txt": an existing object the check asks for
```
A project that doesn't want the check removes it with `unregister("storage")` (from `superapp.apps.health`) in its
own app's `ready()`.

### Settings groups

An app keeps its settings in a **settings group**: one model with exactly one row, in the app that uses it. The
**Settings page** (Administration > Settings, `/portal/settings/`, `admin:settings`) lists every group the user may
see, under its heading, each opened in place; a search finds groups by their name, description and fields' labels.

![The Settings page](docs/screenshots/settings-page.png)

```python
from django.db import models
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.settings_groups.models import SettingsGroup


class BillingSettings(SettingsGroup):
    settings_label = _("Billing")
    settings_description = _("Invoice numbers and payment terms")
    settings_section = _("Billing")       # the heading it is listed under (default "General")
    settings_icon = "receipt"             # a Material Symbols name
    secret_fields = ("api_key",)          # never shown: "set" or "not set", an empty input keeps it
    audit_values = ("invoice_prefix",)    # old and new values in the audit entry (others: only the field's name)

    invoice_prefix = models.CharField(_("Invoice prefix"), max_length=10, default="INV")
    payment_days = models.PositiveIntegerField(_("Payment terms (days)"), default=30)
    api_key = models.CharField(_("Payment provider API key"), max_length=200, blank=True, default="")

    class Meta(SettingsGroup.Meta):
        verbose_name = _("billing settings")


BillingSettings.load().payment_days
```
- **One row.** Its `Meta` must inherit `SettingsGroup.Meta` (a database constraint keeps the primary key at 1), and
  every field needs a default: after `migrate` each group gets its row with its defaults, so `load()` answers the
  same before and after the first save. A group is never deleted. `manage.py check` names a group that breaks a rule
  (`superapp_settings.E001`–`E004`).
- **Reading.** `load()` returns a copy of the row. Each process keeps the groups it read until a save moves the
  group's version (bumped in the same transaction), so every process (web, workers, commands) sees a change at its
  next read; within one web request the versions of all groups cost one query. No cache service is involved.
- **Who may see and change it.** The model's Django permissions: `<app_label>.view_<model>` to see it read only,
  `change_<model>` to change it (groups have no add or delete permission); superusers have both. Set
  `view_permission` / `change_permission` on the group to use other permissions. The sidebar item is shown to staff
  users who may see at least one group.
- **Audited.** Every saved change writes an audit entry `settings.changed` (Audit trail > Changes) with the changed
  fields' labels, and the old and new values of `audit_values`; a secret's value never.
- **The form** is made from `settings_fields` (default: every field) with the admin's widgets and the model's own
  checks (`clean()`, validators). `settings_form` takes a `ModelForm` of your own (subclass
  `settings_groups.forms.SettingsGroupForm` to keep the secret fields' handling). `state()` returns a word shown next
  to the title (e.g. "On"), `is_shown()` hides a group, `applied(request)` runs after a change was saved.

![A saved change](docs/screenshots/settings-saved.png)

**Built-in groups.**
- **General**: the site name (the sidebar and the browser title; empty: `SUPERAPP_SITE_NAME`) and the time zone every
  admin page shows its times in (empty: `TIME_ZONE`), applied by `settings_groups.general.TimeZoneMiddleware`.
- **Mail**: an SMTP relay (server, port, STARTTLS / TLS, user name, password, sender address) and "Send a test mail".
  admin-portal sets `EMAIL_BACKEND = "superapp.apps.admin_portal.settings_groups.mail.EmailBackend"` unless the
  project or an app sets its own (then the page hides Mail). While Mail is off, that backend sends through
  `SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND`: Django's SMTP backend with the `EMAIL_*` settings when the project sets
  `EMAIL_HOST`, else Django's console backend. Without a configured mail provider every email is printed to the log,
  nothing is sent (tests, harness projects and dev never mail real people; tests use Django's in-memory backend). The
  password is stored as typed: protect the database and its backups like the rest of the project's secrets.

![The groups opened, dark mode](docs/screenshots/settings-groups-dark.png)

**Changes that need approval.** The page hands every change to the class named in `SUPERAPP_SETTINGS_CHANGES`
(default `settings_groups.changes.DirectChanges`, which applies it at once). A project that wants a second person to
approve settings subclasses it: `submit(change)` stores the change and returns `Outcome(applied=False, message=...)`;
`state(request, group)` returns the word shown next to the group while a change waits ("Waiting for approval"); when
the change is approved, call `settings_groups.changes.apply_change(change)`, which saves, audits and runs `applied()`
exactly like a direct change.

```python
SUPERAPP_SETTINGS_CHANGES = "superapp.apps.admin_portal.settings_groups.changes.DirectChanges"  # default
SUPERAPP_SETTINGS_SIDEBAR_GROUP = "administration"   # the sidebar group of the Settings item; None: no item
SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND = "django.core.mail.backends.smtp.EmailBackend"  # while Mail is off
# (default: SMTP when EMAIL_HOST is set, else the console backend: printed to the log, nothing sent)
```

![The audit entry of a change](docs/screenshots/settings-audit.png)

The groups are a Django app of their own inside admin-portal (`superapp.apps.admin_portal.settings_groups`, label
`superapp_settings`, added to `INSTALLED_APPS` by admin-portal's settings) with their own migrations: run
`manage.py migrate` after updating.

### Error pages

`errors.py` renders 400, 403, 404, 413, 429, 500, 503 and a refused form (CSRF) in the admin's look (unfold's
sign-in layout and the `UNFOLD` colours), each with a way back: the page the person came from (only when it is
this site), the admin's start page, or the sign-in page with `next` when the session ended. The pages render
without the request's context processors, the session or the database, so the 500 page also shows while the
database is down; when even that fails the answer is the status in plain words. They never show a traceback, the
exception's text or the requested path. Opt-in: the project wires them in its root URLconf (`superapp/urls.py`)
and settings:
```python
# superapp/urls.py
handler400 = "superapp.apps.admin_portal.errors.bad_request"
handler403 = "superapp.apps.admin_portal.errors.permission_denied"
handler404 = "superapp.apps.admin_portal.errors.page_not_found"
handler500 = "superapp.apps.admin_portal.errors.server_error"

# superapp/settings.py
CSRF_FAILURE_VIEW = "superapp.apps.admin_portal.errors.csrf_failure"
```
`bad_request` answers a form over `DATA_UPLOAD_MAX_MEMORY_SIZE` with the 413 page. The CSRF page shows Django's
reason only with `DEBUG` on. `too_many_requests` is a 429 view for rate limiters (a URL of your own, or a
library's handler taking `request, exception`). The templates are `admin_portal/errors/<status>.html` (and
`csrf.html`); a project's own `404.html`, which Django's default handler renders, can be
`{% extends "admin_portal/errors/404.html" %}` alone. allauth renders `429.html` for its rate limits: the same
one line in a project template `429.html` gives it this look.

### Request body limits

`body_limit.py` measures every request body by its declared `Content-Length` before anything reads it (before the
CSRF check and the form parsing), and answers 413 with the page above, the body unread. It is always on, with these
limits; `SUPERAPP_BODY_LIMITS` raises or lowers them (only the keys you name change):
```python
SUPERAPP_BODY_LIMITS = {
    "anonymous": 64 * 1024,           # not signed in (sign-in, second factor): bytes
    "signed_in": 10 * 1024 * 1024,    # signed in: the largest file or form a page takes
    "uploads": [(r"/portal/files/document/import/", 50 * 1024 * 1024)],  # POST paths (whole-path regex) that take more
    "api": [(r"/api/v1/.*", 1024 * 1024)],  # paths without a session (token or key APIs) that take more than "anonymous"
    "anonymous_seconds": 10,          # the whole body of a request without a session within this time (gunicorn)
    "places": {"readers": 4, ...},    # bodies arriving at once per process, see body_limit.py; None: no limit
}
```
The defaults: 64 KB without a session, 10 MB signed in, no upload or API paths, 10 seconds, 4 places. The graphql
app adds `/graphql` to "api" with its own limit (`DATA_UPLOAD_MAX_MEMORY_SIZE`, 10 MB), for clients that send a token.
A body without a length (chunked) or with a length that is no plain number is refused. The signed-in limits get
64 KB more for the form around the file. A value that is no limit stops `manage.py check` (`admin_portal.E002`),
never "no limit" (`False` included: raise a limit instead). The middleware is always in `MIDDLEWARE` (after the
session and locale middleware, before CSRF). List `superapp.apps.admin_portal.body_limit.SpoolingHandler` in
`FILE_UPLOAD_HANDLERS` (in place of Django's `TemporaryFileUploadHandler`) to remove spooled upload files when a
request ends, also a failed one. With "places" on, a process lets only a few bodies arrive at once (sized for
gunicorn's 6 threads; one client address can't take them all) and answers 503 with `Retry-After` when none is
free. Under an ASGI server (uvicorn, the default-project's) the server has received the whole body before Django
runs: the limits still refuse it before the CSRF check, the parsing and the view, but limit the raw body size at
the reverse proxy too.

### Management commands

- `forward_audit_events [--loop SECONDS]`: sends queued audit entries to `SUPERAPP_AUDIT_FORWARDING` (see Audit trail).
- `configure_s3_cors`: allows `GET`/`HEAD` from `CSRF_TRUSTED_ORIGINS` and `SITE_URL` on the `S3_PUBLIC` bucket.
- `clear_import_uploads`: removes import files older than `SUPERAPP_IMPORT_UPLOAD_LIFETIME` (see Import and export).
- `list_all_permissions`, `list_all_urls_patterns`, `truncate_all_models <app>`.

### Deprecated

- `static/admin_portal/js/tabular_inlie_import_export.js` (misspelled) is a copy of
  `tabular_inline_import_export.js`, which `SuperAppTabularInline` now loads. Point your own `Media` at the new name;
  the old copy will be removed in a later version. Load only one of the two: both bind the same import/export handlers.
- `PasswordToggleWidget`: use `SecretInput`.
