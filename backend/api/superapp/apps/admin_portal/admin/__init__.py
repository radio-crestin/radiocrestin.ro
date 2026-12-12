"""The admin classes projects build on: SuperAppModelAdmin (model_admin.py) and the inlines (inlines.py).

Django's admin autodiscovery imports this package, which also registers the audit trail's page."""

from .inlines import SuperAppStackedInline, SuperAppTabularInline
from .model_admin import SuperAppModelAdmin, superapp_model_admin_factory

__all__ = ["SuperAppModelAdmin", "SuperAppStackedInline", "SuperAppTabularInline", "superapp_model_admin_factory"]

# The audit trail's page, registered when Django's admin autodiscovery imports this package (it needs the classes above).
from ..audit import admin as audit_admin  # noqa: E402, F401
