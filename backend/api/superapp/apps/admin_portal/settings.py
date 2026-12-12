from django.templatetags.static import static
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _


def merge_unfold_settings(defaults, earlier):
    """The component's UNFOLD defaults merged with what was set before admin_portal's settings ran.

    Apps are loaded in alphabetical order, so an app sorting before admin_portal (and the project itself) may already
    have added sidebar entries or tabs. Dicts merge key by key, lists keep the defaults and append the earlier entries
    that are not in them, and any other value set earlier wins.
    """
    merged = dict(defaults)
    for key, value in earlier.items():
        default = merged.get(key)
        if isinstance(default, dict) and isinstance(value, dict):
            merged[key] = merge_unfold_settings(default, value)
        elif isinstance(default, list) and isinstance(value, list):
            merged[key] = default + [item for item in value if item not in default]
        else:
            merged[key] = value
    return merged


def audit_tabs():
    """The audit trail list's tabs: each one a filter of the list (audit/admin.py KindFilter)."""
    changelist = reverse_lazy("admin:admin_portal_auditevent_changelist")

    def tab(title, kind):
        return {
            "title": title,
            "link": lambda request: f"{changelist}?kind={kind}" if kind else str(changelist),
            "active": lambda request: request.GET.get("kind", "") == kind,
        }

    return {
        "models": ["admin_portal.auditevent"],
        "items": [
            tab(_("All"), ""),
            tab(_("Changes"), "changes"),
            tab(_("Sign-ins"), "sign_ins"),
            tab(_("Failures"), "failures"),
        ],
    }


def extend_superapp_settings(main_settings):
    from .ui import tokens  # noqa: PLC0415

    # static/ is found by AppDirectoriesFinder (the app is in INSTALLED_APPS); listing it in STATICFILES_DIRS as well
    # made collectstatic find every file twice. The templates are in the themes' folders (_theme).
    main_settings["INSTALLED_APPS"] = (
        [
            "unfold",
            "unfold.contrib.filters",
            "unfold.contrib.forms",
            "unfold.contrib.inlines",
            "unfold.contrib.import_export",
            "unfold.contrib.guardian",
            "unfold.contrib.simple_history",
            "django_svelte_jsoneditor",
            "superapp.apps.admin_portal",
        ]
        + main_settings["INSTALLED_APPS"]
        + [
            # Only where the project serves it (DEBUG: its middleware and /__debug__/ URLs).
            *(["debug_toolbar"] if main_settings.get("DEBUG", False) else []),
            "import_export",
            "django_cleanup.apps.CleanupConfig",
        ]
    )
    main_settings.update(
        {
            "LOGIN_URL": "admin:login",
            "LOGIN_REDIRECT_URL": reverse_lazy("admin:index"),
        }
    )

    # Projects set SUPERAPP_SITE_NAME in their own settings, before they call extend_superapp_settings (it is read
    # here), instead of editing this file. A site name set in Settings > General wins (settings_groups/general.py).
    site_name = main_settings.get("SUPERAPP_SITE_NAME", _("SuperApp"))
    # Merged into an UNFOLD dict that may exist already, never replacing it: see merge_unfold_settings. Apps add their
    # sidebar entries with main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {})
    # .setdefault("navigation", []).append(...), which works whether they run before or after admin_portal.
    unfold_defaults = {
        "SITE_HEADER": site_name,
        "SITE_TITLE": site_name,
        "SITE_SYMBOL": "settings",
        "SHOW_HISTORY": False,
        # Unfold's language switch only when there is a language to choose (ui/preferences.py).
        "SHOW_LANGUAGES": "superapp.apps.admin_portal.ui.preferences.languages_to_choose",
        "SHOW_BACK_BUTTON": True,
        "TABS": [audit_tabs()],
        "SITE_LOGO": {
            # "light": lambda request: static("images/logo-light.svg"),  # light mode
            # "dark": lambda request: static("images/logo-dark.svg"),  # dark mode
        },
        # The admin theme's colours, so Unfold's own markup lands on its tokens (ui/tokens.py); a project's own
        # COLORS still win (merge_unfold_settings).
        "COLORS": tokens.UNFOLD_COLORS,
        "BORDER_RADIUS": tokens.BORDER_RADIUS,
        "LOGIN": {
            # "image": lambda request: static("images/login-bg.jpg"),
        },
        "SIDEBAR": {"show_search": False, "show_all_applications": True, "navigation": []},
        # The search palette (Cmd/Ctrl+K) also finds sidebar pages, "New ..." and list actions (ui/search.py), only those
        # the user may open; a search_callback set before this runs wins (merge_unfold_settings).
        "COMMAND": {"search_callback": "superapp.apps.admin_portal.ui.search.search_callback"},
        # The theme draws the page itself (ui.css in the skeleton): Unfold's shipped stylesheet is not needed.
        "STYLES": [],
        # ApexCharts for dashboards that draw charts of their own (window.ApexCharts), loaded with defer so it never
        # holds up the first paint: use it from DOMContentLoaded on (the theme's own charts are SVG: components/charts).
        "SCRIPTS": [lambda request: static("admin_portal/js/apex.min.js")],
    }
    main_settings["UNFOLD"] = merge_unfold_settings(unfold_defaults, main_settings.get("UNFOLD") or {})
    main_settings["MIDDLEWARE"] += [
        "superapp.apps.admin_portal.middleware.RequestCacheMiddleware",
    ]
    # Server-Timing header (superusers only) and slow-request log (middleware/server_timing.py). Right after the security middleware,
    # so it times nearly everything else.
    middleware = main_settings["MIDDLEWARE"]
    security = "django.middleware.security.SecurityMiddleware"
    middleware.insert(
        middleware.index(security) + 1 if security in middleware else 0,
        "superapp.apps.admin_portal.middleware.server_timing.ServerTimingMiddleware",
    )
    # Request body limits (middleware/body_limit.py), by the declared length before anything reads the body: after the
    # session (it tells a signed-in person) and the locale (its words), before the CSRF check reads the form.
    # Always on; SUPERAPP_BODY_LIMITS (a dict) raises or lowers the limits.
    after = [
        middleware.index(name)
        for name in (
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.middleware.locale.LocaleMiddleware",
        )
        if name in middleware
    ]
    csrf = "django.middleware.csrf.CsrfViewMiddleware"
    position = max(after) + 1 if after else len(middleware)
    if csrf in middleware:
        position = min(position, middleware.index(csrf))
    middleware.insert(position, "superapp.apps.admin_portal.middleware.body_limit.BodyLimitMiddleware")
    # Who acts and from where, for audit entries recorded without a request (audit/context.py). After the
    # authentication middleware, which sets request.user.
    authentication = "django.contrib.auth.middleware.AuthenticationMiddleware"
    middleware.insert(
        middleware.index(authentication) + 1 if authentication in middleware else len(middleware),
        "superapp.apps.admin_portal.audit.context.AuditContextMiddleware",
    )
    _theme(main_settings)

    # Settings groups and the Settings page (settings_groups/setup.py): an app of its own, with its own tables.
    from .settings_groups.setup import extend_settings as extend_settings_groups

    extend_settings_groups(main_settings)


# The Content Security Policy admin_portal enforces when the project sets none (SECURE_CSP): scripts only from the site
# or with the request's nonce, no inline handlers, no 'unsafe-eval' (Alpine runs as its CSP build: themes/base/js/csp.js
# and themes/base/template_overrides/ carry what Unfold wrote inline). Inline styles stay allowed: Unfold writes
# style="". A view whose third-party UI needs more (GraphiQL) widens its own response with Django's @csp_override.
# `assets`: where static files are served from besides the site, the only other place scripts, styles and fonts load
# from; `media`: where uploads are served from, for images only, so an uploaded .js or .css never runs
# (storage_sources).
def strict_csp(assets=(), media=()):
    from django.utils.csp import CSP  # noqa: PLC0415

    assets = list(assets)
    images = list(dict.fromkeys([*assets, *media]))
    return {
        "default-src": [CSP.SELF],
        "script-src": [CSP.SELF, CSP.NONCE, *assets],
        "style-src": [CSP.SELF, CSP.UNSAFE_INLINE, *assets],
        "img-src": [CSP.SELF, "data:", *images],
        "font-src": [CSP.SELF, "data:", *assets],
        "connect-src": [CSP.SELF],
        "worker-src": [CSP.SELF],
        "form-action": [CSP.SELF],
        "frame-ancestors": [CSP.SELF],
        "base-uri": [CSP.NONE],
        "object-src": [CSP.NONE],
    }


S3_BACKENDS = ("storages.backends.s3.", "storages.backends.s3boto3.")  # django-storages' S3 storages
# A storage OPTIONS key and the AWS_* setting django-storages reads when the storage's OPTIONS don't name it.
S3_GLOBALS = {
    "bucket_name": "AWS_STORAGE_BUCKET_NAME",
    "custom_domain": "AWS_S3_CUSTOM_DOMAIN",
    "endpoint_url": "AWS_S3_ENDPOINT_URL",
    "addressing_style": "AWS_S3_ADDRESSING_STYLE",
    "region_name": "AWS_S3_REGION_NAME",
    "location": "AWS_LOCATION",
}


def s3_options(main_settings, alias):
    """The S3 options of the storage ``alias`` of STORAGES, each from its OPTIONS, else from the AWS_* setting, as
    django-storages reads them; None unless the storage is django-storages' S3 storage."""
    storage = (main_settings.get("STORAGES") or {}).get(alias) or {}
    if not str(storage.get("BACKEND", "")).startswith(S3_BACKENDS):
        return None
    options = storage.get("OPTIONS") or {}
    return {key: options[key] if key in options else main_settings.get(name) for key, name in S3_GLOBALS.items()}


def storage_sources(main_settings, alias):
    """Where the storage ``alias`` of STORAGES ("staticfiles", "default") serves its files, as CSP sources: its custom
    domain, or just its bucket on its endpoint (AWS's for its region without one; another bucket on the same host is
    no source), then its location as a path (https://objects.example.com/assets/static/). Empty unless it is
    django-storages' S3 storage (storages.backends.s3 or s3boto3; a class of the project's own: set SECURE_CSP)."""
    from urllib.parse import urlsplit  # noqa: PLC0415

    options = s3_options(main_settings, alias)
    if not options or not (options["custom_domain"] or options["bucket_name"]):
        return []
    location = (options["location"] or "").strip("/")
    path = f"{location}/" if location else ""
    if options["custom_domain"]:
        return [f"https://{options['custom_domain']}/{path}"]
    region = options["region_name"]
    aws = f"https://s3.{region}.amazonaws.com" if region not in (None, "", "us-east-1") else "https://s3.amazonaws.com"
    endpoint = urlsplit(options["endpoint_url"] or aws)
    if options["addressing_style"] == "virtual":
        return [f"{endpoint.scheme}://{options['bucket_name']}.{endpoint.netloc}/{path}"]
    return [f"{endpoint.scheme}://{endpoint.netloc}/{options['bucket_name']}/{path}"]


THEME_LOADER = "superapp.apps.admin_portal.themes.loaders.Loader"
CACHED_LOADER = "django.template.loaders.cached.Loader"
FILESYSTEM_LOADER = "django.template.loaders.filesystem.Loader"
APP_DIRECTORIES_LOADER = "django.template.loaders.app_directories.Loader"


def _add_theme_loader(template):
    """The themes' folders (themes/loaders.py): after the project's own (DIRS), before every app's templates (Unfold's
    among them), so a project's copy of a template wins and ours beat Unfold's."""
    options = template.setdefault("OPTIONS", {})
    if "loaders" not in options:
        # Django's own loaders for these settings, written out: a loader can only be added to a written list.
        loaders = [FILESYSTEM_LOADER]
        if template.pop("APP_DIRS", False):
            loaders.append(APP_DIRECTORIES_LOADER)
        options["loaders"] = [(CACHED_LOADER, loaders)]
    options["loaders"] = _with_theme_loader(list(options["loaders"]))


def _with_theme_loader(loaders):
    """The loaders with the theme's before the apps' loader (inside the cached loader, when there is one)."""
    names = [entry[0] if isinstance(entry, list | tuple) else entry for entry in loaders]
    if CACHED_LOADER in names:
        at = names.index(CACHED_LOADER)
        _, inner, *rest = loaders[at]
        loaders[at] = (CACHED_LOADER, _with_theme_loader(list(inner)), *rest)
    elif THEME_LOADER not in names:
        at = names.index(APP_DIRECTORIES_LOADER) if APP_DIRECTORIES_LOADER in names else len(loaders)
        loaders.insert(at, THEME_LOADER)
    return loaders


def _theme(main_settings):
    """The admin theme (ui/model_admin.py): which one (SUPERAPP_THEME, the import path of a Theme: ours or
    another mini app's, themes/README.md), its templates, its middleware and context processors."""
    from .themes import DEFAULT, PATHS  # noqa: PLC0415

    main_settings.setdefault("SUPERAPP_THEME", PATHS[DEFAULT])
    template = main_settings["TEMPLATES"][0]
    _add_theme_loader(template)
    # Form widgets render through the same templates, so the themes' template_overrides/ apply to them too
    # (unfold.contrib.forms' unfold/forms/array.html): Django's default form renderer reads only app folders, where
    # unfold's own copy wins. TemplatesSetting finds Django's built-in widget templates through the django.forms app.
    main_settings.setdefault("FORM_RENDERER", "django.forms.renderers.TemplatesSetting")
    if "django.forms" not in main_settings["INSTALLED_APPS"]:
        main_settings["INSTALLED_APPS"] += ["django.forms"]
    processors = template.setdefault("OPTIONS", {}).setdefault("context_processors", [])
    for processor in (
        "django.template.context_processors.csp",
        "superapp.apps.admin_portal.ui.project.context",
        "superapp.apps.admin_portal.themes.context",
    ):
        if processor not in processors:
            processors.append(processor)

    middleware = main_settings["MIDDLEWARE"]
    # Unfold's Material Symbols as inline SVG (ui/material_icons.py): just inside Server-Timing, so it sees every
    # page and fragment as rendered.
    timing = "superapp.apps.admin_portal.middleware.server_timing.ServerTimingMiddleware"
    middleware.insert(
        middleware.index(timing) + 1 if timing in middleware else 0,
        "superapp.apps.admin_portal.ui.material_icons.MaterialIconsMiddleware",
    )
    # htmx (ui/htmx.py): right after the messages (it reads them for its toasts).
    messages = "django.contrib.messages.middleware.MessageMiddleware"
    middleware.insert(
        middleware.index(messages) + 1 if messages in middleware else len(middleware),
        "superapp.apps.admin_portal.ui.htmx.HtmxMiddleware",
    )
    # Django's Content Security Policy (Django 6.0): right after the security middleware.
    csp = "django.middleware.csp.ContentSecurityPolicyMiddleware"
    if csp not in middleware:
        security = "django.middleware.security.SecurityMiddleware"
        middleware.insert(middleware.index(security) + 1 if security in middleware else 0, csp)
    if not main_settings.get("SECURE_CSP") and not main_settings.get("SECURE_CSP_REPORT_ONLY"):
        main_settings["SECURE_CSP"] = strict_csp(
            storage_sources(main_settings, "staticfiles"), storage_sources(main_settings, "default")
        )
    insert_language_middleware(middleware)
    # Dates and times in the theme's formats for German and English ("15.10.2026, 11:21", "15 Oct 2026, 11:21"):
    # only while the project hasn't set FORMAT_MODULE_PATH itself (FORMAT_MODULE_PATH = None keeps Django's).
    main_settings.setdefault("FORMAT_MODULE_PATH", ["superapp.apps.admin_portal.ui.formats"])


LANGUAGE_PREFERENCE = "superapp.apps.admin_portal.ui.preferences.LanguagePreferenceMiddleware"
LOCALE = "django.middleware.locale.LocaleMiddleware"
AUTHENTICATION = "django.contrib.auth.middleware.AuthenticationMiddleware"


def insert_language_middleware(middleware):
    """The account menu's saved language (ui/preferences.py): right after Django's LocaleMiddleware, and after the
    AuthenticationMiddleware too (it reads request.user; Django's own order puts the locale before it). Without
    LocaleMiddleware nothing activates a language per request, so a saved one isn't applied either: not added.
    Idempotent: a second run (or a project that listed it) leaves one entry, moved to its place."""
    if LANGUAGE_PREFERENCE in middleware:
        middleware.remove(LANGUAGE_PREFERENCE)
    if LOCALE not in middleware:
        return
    after = [middleware.index(name) for name in (LOCALE, AUTHENTICATION) if name in middleware]
    middleware.insert(max(after) + 1, LANGUAGE_PREFERENCE)
