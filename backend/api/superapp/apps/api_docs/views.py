"""The API docs page (``admin:api_docs``) and the documents this app serves (``admin:api_docs_document``)."""

from __future__ import annotations

import json
import logging
from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.middleware.csp import get_nonce
from django.template.response import TemplateResponse
from django.utils.translation import gettext as _

from .documents import all_documents, named, scalar_config
from .permissions import may_view

logger = logging.getLogger(__name__)

TEMPLATE = "api_docs/page.html"


def api_docs_page_view(admin_site: Any):
    """The page as a view of ``admin_site`` (sign-in and staff check by the site, then the page's permission)."""

    def view(request: HttpRequest) -> HttpResponse:
        if not may_view(request.user):
            raise PermissionDenied
        sources, failed = [], []
        for document in all_documents():
            try:
                sources.append({"url": document.url(), "slug": document.slug, "title": document.title})
            except Exception:  # a url_name that does not reverse: the other documents still show
                logger.exception("API document %r: its URL could not be built", document.slug)
                failed.append(document.title)
        context = {
            **admin_site.each_context(request),
            "title": _("API documentation"),
            "sources": sources,
            "failed": failed,
            "scalar_config": scalar_config(),
            # The CSP middleware's nonce (also what Django's csp context processor offers), None without it.
            "csp_nonce": get_nonce(request),
        }
        request.current_app = admin_site.name
        return TemplateResponse(request, TEMPLATE, context)

    return admin_site.admin_view(view)


def api_docs_document_view(admin_site: Any):
    """A ``callable`` or ``file`` document, as JSON or YAML, for the page's Scalar. Like every admin view it is
    never cached (``Cache-Control: private, no-store``): it is behind sign-in."""

    def view(request: HttpRequest, slug: str) -> HttpResponse:
        if not may_view(request.user):
            raise PermissionDenied
        document = named(slug)
        if document is None or not document.served_here:
            raise Http404
        if document.source == "file":
            try:
                content = document.path().read_bytes()
            except OSError:
                logger.exception("API document %r: its file can't be read", slug)
                raise Http404 from None
            return HttpResponse(content, content_type=f"{document.content_type()}; charset=utf-8")
        built = document.build(request)
        if isinstance(built, str | bytes):
            text = built.decode() if isinstance(built, bytes) else built
            kind = "application/json" if text.lstrip().startswith("{") else "application/yaml"
            return HttpResponse(text, content_type=f"{kind}; charset=utf-8")
        if not isinstance(built, dict):
            raise TypeError(f"API document {slug!r}: its callable returned {type(built).__name__}, not a dict.")
        return JsonResponse(built, json_dumps_params={"ensure_ascii": False}, encoder=_Encoder)

    return admin_site.admin_view(view)


class _Encoder(json.JSONEncoder):
    """Lazy translations and other objects with a text form (titles, descriptions) as their text."""

    def default(self, o: Any) -> Any:
        return str(o)
