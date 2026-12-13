from collections.abc import Callable, Iterable
from typing import Any

from django.contrib.admin.options import BaseModelAdmin
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

# unfold.typing was removed in django-unfold 0.91; the alias matches the old type.
ActionFunction = Callable[..., Any]


def custom_html_field(
    function: Callable | None = None,
    *,
    permissions: Iterable[str] | None = None,
    description: str | None = None,
    url_path: str | None = None,
    attrs: dict[str, Any] | None = None,
) -> ActionFunction:
    def decorator(func: Callable) -> ActionFunction:
        def inner(
            model_admin: BaseModelAdmin,
            request: HttpRequest,
            *args: Any,
            **kwargs,
        ) -> HttpResponse | None:
            if permissions:
                permission_checks = (getattr(model_admin, f"has_{permission}_permission") for permission in permissions)
                # TODO add obj parameter into has_permission method call.
                # Permissions methods have following syntax: has_<some>_permission(self, request, obj=None):
                # But obj is not examined by default in django admin and it would also require additional
                # fetch from database, therefore it is not supported yet
                if not any(has_permission(request) for has_permission in permission_checks):
                    raise PermissionDenied
            return func(model_admin, request, *args, **kwargs)

        if permissions is not None:
            inner.allowed_permissions = permissions
        if description is not None:
            inner.short_description = description
        if url_path is not None:
            inner.url_path = url_path
        inner.attrs = attrs or {}
        inner.custom_html_field = True
        return inner

    if function is None:
        return decorator
    else:
        return decorator(function)
