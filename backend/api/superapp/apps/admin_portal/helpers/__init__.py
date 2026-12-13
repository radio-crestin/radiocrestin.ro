"""Older import paths, kept for projects that use them: import ``SuperAppModelAdmin`` from ``admin`` and
``SuperAppBaseModel`` (here ``BaseModel``) from ``models`` instead. Importing this package also installs the read-only
field that renders custom_html_field values (readonly_field.py)."""

from ..admin import SuperAppModelAdmin
from ..models import SuperAppBaseModel as BaseModel
from .readonly_field import SuperAppAdminReadonlyField

__all__ = ["BaseModel", "SuperAppAdminReadonlyField", "SuperAppModelAdmin"]
