"""Admin pages of the authentication app that are not a model's: the roles overview."""

from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.utils.translation import gettext as _

from . import roles, scoping


def _held_by(group) -> set[str]:
    return {f"{app}.{name}" for app, name in group.permissions.values_list("content_type__app_label", "codename")}


def roles_view(admin_site):
    """Users › Roles (``/portal/roles/``): each role with its group, members and permissions, as SUPERAPP_ROLES
    declares them. Read only; needs ``auth.view_group``."""

    def view(request):
        if not request.user.has_perm("auth.view_group"):
            raise PermissionDenied
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Permission

        available = {
            f"{app}.{codename}": name
            for app, codename, name in Permission.objects.values_list("content_type__app_label", "codename", "name")
        }
        held = roles.permissions_by_role(available)
        user_model = get_user_model()
        rows = []
        for role in roles.configured():
            group = roles.group_of(role)
            names = sorted(held.get(role.key, ()))
            by_app: dict[str, list[str]] = {}
            for name in names:
                by_app.setdefault(name.split(".", 1)[0], []).append(name)
            rows.append(
                {
                    "role": role,
                    "group": group,
                    "synced": group is not None and _held_by(group) == set(names),
                    "members": user_model.objects.filter(role=role.key, is_active=True).count(),
                    "count": len(names),
                    "apps": sorted(by_app.items()),
                }
            )
        context = {
            **admin_site.each_context(request),
            "title": _("Roles"),
            "rows": rows,
            "roles_enabled": roles.enabled(),
            "scoping_enabled": scoping.enabled(),
            "scope_model": scoping.scope_model()._meta.verbose_name_plural if scoping.enabled() else "",
        }
        request.current_app = admin_site.name
        return TemplateResponse(request, "authentication/roles.html", context)

    return admin_site.admin_view(view)
