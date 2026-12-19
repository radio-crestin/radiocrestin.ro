"""System checks: a wrongly declared API document stops ``manage.py check`` and every start with what to change."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core import checks

from .documents import SCALAR_RESERVED, DocumentError, all_documents


@checks.register()
def api_documents(app_configs: Any = None, **kwargs: Any) -> list[checks.CheckMessage]:
    try:
        documents = all_documents()
    except DocumentError as error:
        return [checks.Error(str(error), hint="See the api_docs README, Configuration.", id="api_docs.E001")]
    found: list[checks.CheckMessage] = []
    for document in documents:
        if document.source == "file" and not document.path().is_file():
            found.append(
                checks.Warning(
                    f"API document {document.slug!r} ({document.origin}): the file {document.path()} is missing.",
                    hint="The page shows an error for this document until the file is there.",
                    id="api_docs.W001",
                )
            )
    scalar = getattr(settings, "SUPERAPP_API_DOCS_SCALAR", None) or {}
    if not isinstance(scalar, dict):
        found.append(checks.Error("SUPERAPP_API_DOCS_SCALAR must be a dict of Scalar options.", id="api_docs.E002"))
    elif SCALAR_RESERVED & set(scalar):
        found.append(
            checks.Error(
                f"SUPERAPP_API_DOCS_SCALAR can't set {sorted(SCALAR_RESERVED & set(scalar))}: the page sets them.",
                hint="Declare documents in SUPERAPP_API_DOCS_DOCUMENTS instead.",
                id="api_docs.E002",
            )
        )
    return found
