"""Readable names for audit action keys.

The audit page names admin saves and actions itself (``<app>.<model>.create`` -> "Added: <model>"). Keys a project
records with ``record()`` get the label an app registered for them, or else a readable form of the key itself:
``"billing.export_ran"`` -> "Billing: export ran", ``"something_custom"`` -> "Something custom".

An app registers labels for its own keys in its ``AppConfig.ready()``:

    from django.utils.translation import gettext_lazy as _

    from superapp.apps.admin_portal.audit import register_action_labels

    register_action_labels({"billing.export_ran": _("Invoices exported")})

The labels are looked up when a page is shown, so the order in which apps start doesn't matter and older entries get
them too. Use lazy translations (``gettext_lazy``): ``ready()`` runs before any request picks a language. A registered
label also replaces a built-in name (``auth.sign_in``); the CSV export and the label's tooltip keep the raw key.
"""

from collections.abc import Mapping
from typing import Any

_labels: dict[str, Any] = {}

SEPARATORS = str.maketrans({"_": " ", "-": " ", ".": " "})


def register_action_labels(labels: Mapping[str, Any]) -> None:
    """Show ``labels[key]`` for entries recorded as ``key``.

    Registering a key again replaces its label."""
    for key, label in labels.items():
        if not isinstance(key, str) or not key:
            raise ValueError(f"An audit action key must be a non-empty string, not {key!r}.")
        _labels[key] = label


def registered_label(action: str) -> str | None:
    """The label an app registered for ``action``, or None."""
    label = _labels.get(action)
    return None if label is None else str(label)


def _words(text: str) -> str:
    return " ".join(text.translate(SEPARATORS).split())


def humanize_action(action: str) -> str:
    """A readable form of a key nobody registered.

    ``"billing.export_ran"`` -> ``"Billing: export ran"``."""
    area, _dot, rest = action.strip().partition(".")
    area, rest = _words(area), _words(rest)
    if area and rest:
        return f"{area[:1].upper()}{area[1:]}: {rest}"
    words = area or rest
    return f"{words[:1].upper()}{words[1:]}" if words else action
