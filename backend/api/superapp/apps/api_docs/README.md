# Django SuperApp - API docs
[CHANGELOG.md](CHANGELOG.md) lists the changes of every version and the upgrade steps to do by hand after `copier update`.

An OpenAPI reference page in the admin, drawn by [Scalar](https://github.com/scalar/scalar) from the project's own
static files. It works with any API framework: the project points it at its OpenAPI document (a URL, a URL name, a
function that builds it, or a JSON or YAML file).

No migrations: the app has no models (`superapp.yml`: `migrations: shipped`).

Requires Python 3.13, Django 6.0 and the admin-portal component with its sidebar builder (v0.1.0 or later).

### What you get

![The API docs page: the calls listed beside them, the request and answer schemas](docs/screenshots/api-docs-light.png)

- **Administration > API documentation** (`/portal/api-docs/`) in the admin, with the sidebar: every document the
  project declares, one after the other in Scalar's list of calls (several documents: a selector on top).
- **Read only and air-gapped** by default: no "Try it", no client snippets, no download, no telemetry, no AI agent,
  nothing from a CDN or Scalar's services; the admin's fonts and colours.
- **Light and dark** follow the admin's theme switch.

![A call in dark mode: its body, its answers and an example](docs/screenshots/api-docs-dark.png)

With no document configured the page says how to add one:

![The page without a document](docs/screenshots/api-docs-empty.png)

### Getting Started
1. Create the project with `django_superapp bootstrap-project` (run `django_superapp docs` to download the latest best practices).
2. Setup `api_docs` app using the below instructions:
```bash
cd my_superapp;
cd superapp/apps;
django_superapp bootstrap-app \
    --template-repo https://github.com/superapp-labs/django-superapp-api-docs ./api_docs;
cd ../../;
```
3. Run `manage.py migrate` (it creates the `api_docs.view_api_docs` permission; there is no table).
4. Declare the documents in the project's `superapp/settings.py` (below).

### Documents

```python
SUPERAPP_API_DOCS_DOCUMENTS = [
    {"slug": "v1", "title": "API v1", "url": "/api/v1/openapi.json"},
]
```

Each document has a `slug` (letters, digits, `-` and `_`), a `title` (default: the slug) and exactly one source:

| Source | Example | Fetched by |
|---|---|---|
| `url` | `"/api/v1/openapi.json"` (a path or an absolute URL) | Scalar, from the browser |
| `url_name` | `"openapi-schema"` (reversed per request) | Scalar, from the browser |
| `callable` | `"myapp.openapi.build"` or the function itself; returns a dict, or a JSON or YAML string; may take `request` | this app |
| `file` | `BASE_DIR / "docs" / "openapi.yaml"` (`.json`, `.yaml`, `.yml`; relative paths start at `BASE_DIR`) | this app |

`callable` and `file` documents are served at `/portal/api-docs/documents/<slug>/` behind the page's permission, never
cached (`Cache-Control: private, no-store`, like every admin view); YAML is passed to Scalar as it is (Scalar reads
it), so no YAML library is needed.
For `url` and `url_name` documents the project's own view decides who may read the schema, and Scalar fetches it with
the browser's session cookie. Examples:

- drf-spectacular: `{"slug": "rest", "title": "REST API", "url_name": "schema"}` (its `SpectacularAPIView`).
- django-ninja: `{"slug": "ninja", "title": "API", "url": "/api/openapi.json"}`, or
  `{"slug": "ninja", "callable": lambda: api.get_openapi_schema()}`.
- A hand-written document: `{"slug": "partner", "title": "Partner API", "file": BASE_DIR / "docs/partner.yaml"}`.

**From an app.** An app that brings an API adds its documents itself, in its own `api_docs.py`, without project
settings (after the setting's, in `INSTALLED_APPS` order):
```python
# superapp/apps/billing/api_docs.py
def api_docs_documents():
    from .openapi import build_schema

    return [{"slug": "billing", "title": "Billing API", "callable": build_schema}]
```

A slug used twice, a document without exactly one source, an unknown key or a file of another type stops
`manage.py check` and every start (`api_docs.E001`); a missing file is a warning (`api_docs.W001`).

### Who may open it

Superusers, and staff users with the `api_docs.view_api_docs` permission (give it to a group). Signed-out visitors go
to the sign-in page; the documents this app serves follow the same rule.
```python
SUPERAPP_API_DOCS_PERMISSION = "api_docs.view_api_docs"  # default; another "app_label.codename", or None: every staff user
```

### Sidebar

The page adds **API documentation** to the sidebar's `administration` group (titled "Administration", order 900)
with admin-portal's sidebar builder, shown only to users who may open it. The project renames or moves the group in
`SUPERAPP_SIDEBAR_GROUPS`, or puts the item elsewhere:
```python
SUPERAPP_API_DOCS_SIDEBAR_GROUP = "administration"  # default; another group key, or None: no sidebar item
```

### Scalar's options

The page starts Scalar with these options (`documents.SCALAR_DEFAULTS`): `layout: "modern"`,
`hideTestRequestButton`, `hideClientButton`, `hiddenClients`, `documentDownloadType: "none"`, `isEditable: false`,
`persistAuth: false`, `telemetry: false`, `agent` and `mcp` disabled, `showDeveloperTools: "never"`,
`withDefaultFonts: false`, `hideDarkModeToggle`, `orderRequiredPropertiesFirst`. A project merges its own over them,
e.g. to let people send test requests to its API from the page:
```python
SUPERAPP_API_DOCS_SCALAR = {"hideTestRequestButton": False}
```
The page sets `sources` and `forceDarkModeState` itself (setting them, or `url`, `content`, `spec`, is
`api_docs.E002`). Test requests go from the browser straight to the API (same origin, the session cookie): keep
`proxyUrl` unset, or Scalar sends them through its own proxy service.

### Content Security Policy

The page has no inline script and loads nothing from another host: the documents and options are `json_script` data
blocks, and Scalar and `docs.js` are static files that carry the request's CSP nonce when Django's
`ContentSecurityPolicyMiddleware` makes one. It works under a policy like this one (Django 6.0's `SECURE_CSP`):
```python
from django.utils.csp import CSP

SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],  # Scalar adds its styles at run time
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],  # plus the API's host when its schema or "Try it" lives elsewhere
}
```

### Updating Scalar

Scalar is vendored in `static/api_docs/vendor/scalar/` (`standalone.js` and its `LICENSE`, MIT), listed in
`vendor.json`: the npm package and exact version, the file in its tarball, what is changed in it (its source-map link
and Scalar's CDN font URLs are removed: the page uses the admin's fonts), the licence and the file's SHA-256.
`python3 vendor.py check` verifies it (the tests run it). To update, set the new `version` in `vendor.json` (an exact
version at least two weeks old) and run
```bash
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/c" -w /c python:3.13.18-slim-trixie python3 vendor.py refresh
```
which downloads the package from the npm registry, checks the tarball against the registry's integrity hash, applies
the changes and records the new SHA-256; then check the page in light and dark mode.

### Settings

| Setting | Default | |
|---|---|---|
| `SUPERAPP_API_DOCS_DOCUMENTS` | `[]` | The documents (above) |
| `SUPERAPP_API_DOCS_PERMISSION` | `"api_docs.view_api_docs"` | `None`: every staff user |
| `SUPERAPP_API_DOCS_SIDEBAR_GROUP` | `"administration"` | `None`: no sidebar item |
| `SUPERAPP_API_DOCS_SCALAR` | `{}` | Scalar options merged over the page's |
