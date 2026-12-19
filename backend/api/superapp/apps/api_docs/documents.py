"""The OpenAPI documents the page shows: from ``SUPERAPP_API_DOCS_DOCUMENTS`` and from every installed app's
``api_docs.py`` (``api_docs_documents()``), each with exactly one source:

- ``url``: a path or absolute URL that Scalar fetches itself (the project's own schema view, e.g. drf-spectacular's
  or django-ninja's ``/api/openapi.json``);
- ``url_name``: the same, given as a URL name (reversed per request);
- ``callable``: a function (or its import path) that returns the OpenAPI document as a dict, a JSON or YAML string;
  it may take the request;
- ``file``: a ``.json``, ``.yaml`` or ``.yml`` file (relative paths start at ``BASE_DIR``).

``callable`` and ``file`` documents are served by this app at ``admin:api_docs_document``, behind the page's
permission. YAML is passed to Scalar as it is (Scalar reads it), so no YAML library is needed.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any

from django.apps import apps
from django.conf import settings
from django.urls import reverse
from django.utils.module_loading import import_string, module_has_submodule

HOOK_MODULE = "api_docs"
HOOK_FUNCTION = "api_docs_documents"
SOURCES = ("url", "url_name", "callable", "file")
SERVED = ("callable", "file")
FILE_TYPES = {".json": "application/json", ".yaml": "application/yaml", ".yml": "application/yaml"}
SLUG = re.compile(r"^[-a-zA-Z0-9_]+$")


class DocumentError(ValueError):
    """A document declared wrongly: the message names it and what to change."""


@dataclass(frozen=True)
class Document:
    slug: str
    title: str
    source: str  # one of SOURCES
    value: Any  # the source's value
    origin: str  # where it was declared (the setting or the app's module), for error messages

    @property
    def served_here(self) -> bool:
        return self.source in SERVED

    def url(self) -> str:
        """Where Scalar fetches the document."""
        if self.source == "url":
            return str(self.value)
        if self.source == "url_name":
            return reverse(self.value)
        return reverse("admin:api_docs_document", args=[self.slug])

    def path(self) -> Path:
        path = Path(self.value)
        return path if path.is_absolute() else Path(settings.BASE_DIR) / path

    def content_type(self) -> str:
        return FILE_TYPES[self.path().suffix.lower()]

    def build(self, request: Any) -> Any:
        """A callable document's content: a dict, or a JSON or YAML string."""
        function: Callable[..., Any] = import_string(self.value) if isinstance(self.value, str) else self.value
        return function(request) if _takes_an_argument(function) else function()


def _takes_an_argument(function: Callable[..., Any]) -> bool:
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return False
    positional = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    return any(p.kind in positional or p.kind is inspect.Parameter.VAR_POSITIONAL for p in parameters)


def make(entry: Mapping[str, Any], origin: str) -> Document:
    """One declared document, checked: a slug, a title and exactly one source."""
    if not isinstance(entry, Mapping):
        raise DocumentError(f"{origin}: each document is a dict with slug, title and one source, not {entry!r}.")
    slug = str(entry.get("slug") or "")
    if not SLUG.match(slug):
        raise DocumentError(f"{origin}: the slug {slug!r} must be letters, digits, - and _ only (it is in the URL).")
    sources = [name for name in SOURCES if entry.get(name)]
    if len(sources) != 1:
        raise DocumentError(
            f"{origin}: document {slug!r} needs exactly one of {', '.join(SOURCES)}; it has {sources or 'none'}."
        )
    unknown = sorted(set(entry) - {"slug", "title", *SOURCES})
    if unknown:
        raise DocumentError(f"{origin}: document {slug!r} has unknown keys {unknown}.")
    source = sources[0]
    document = Document(slug, str(entry.get("title") or slug), source, entry[source], origin)
    if source == "file" and document.path().suffix.lower() not in FILE_TYPES:
        raise DocumentError(f"{origin}: document {slug!r}: the file must end in .json, .yaml or .yml.")
    return document


def hook_apps() -> Iterable[Any]:
    """The apps whose ``api_docs.py`` is asked (every installed app; tests replace this)."""
    return apps.get_app_configs()


def declared() -> Iterable[tuple[Mapping[str, Any], str]]:
    """Every declared entry and where it was declared: the setting first, then the apps in INSTALLED_APPS order."""
    for entry in getattr(settings, "SUPERAPP_API_DOCS_DOCUMENTS", None) or ():
        yield entry, "SUPERAPP_API_DOCS_DOCUMENTS"
    for config in hook_apps():
        if not module_has_submodule(config.module, HOOK_MODULE):
            continue
        module = import_module(f"{config.name}.{HOOK_MODULE}")
        listed = getattr(module, HOOK_FUNCTION, None)
        if callable(listed):
            origin = f"{config.name}.{HOOK_MODULE}.{HOOK_FUNCTION}()"
            for entry in listed() or ():
                yield entry, origin


def all_documents() -> list[Document]:
    """Every document, checked; a slug used twice is refused."""
    found: dict[str, Document] = {}
    for entry, origin in declared():
        document = make(entry, origin)
        if document.slug in found:
            raise DocumentError(
                f"Two API documents use the slug {document.slug!r}: {found[document.slug].origin} and {origin}."
            )
        found[document.slug] = document
    return list(found.values())


def named(slug: str) -> Document | None:
    return next((document for document in all_documents() if document.slug == slug), None)


# Scalar's options (https://github.com/scalar/scalar, documentation/configuration.md) the page starts from: read only
# (no test requests, no client snippets, no download, not editable) and air-gapped (nothing from Scalar's services,
# the admin's own fonts). SUPERAPP_API_DOCS_SCALAR is merged over these, e.g. {"hideTestRequestButton": False} for
# "Try it". The page sets the keys in SCALAR_RESERVED itself.
SCALAR_DEFAULTS: dict[str, Any] = {
    "layout": "modern",
    "hideDarkModeToggle": True,
    "withDefaultFonts": False,
    "hideTestRequestButton": True,
    "hideClientButton": True,
    "hiddenClients": True,
    "documentDownloadType": "none",
    "isEditable": False,
    "persistAuth": False,
    "showDeveloperTools": "never",
    "telemetry": False,
    "mcp": {"disabled": True},
    "agent": {"disabled": True},
    "orderRequiredPropertiesFirst": True,
}
SCALAR_RESERVED = frozenset({"sources", "url", "content", "spec", "forceDarkModeState"})


def scalar_config() -> dict[str, Any]:
    return {**SCALAR_DEFAULTS, **(getattr(settings, "SUPERAPP_API_DOCS_SCALAR", None) or {})}
