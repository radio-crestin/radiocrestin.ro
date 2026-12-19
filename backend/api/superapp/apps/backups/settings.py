import importlib
import importlib.util

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

# Rows recreated by migrate or not worth restoring. Leaving them out of dump and restore avoids id clashes
# with the rows the target database already has (the fixture refers to them by natural key).
DEFAULT_EXCLUDE_MODELS = [
    "contenttypes.contenttype",
    "auth.permission",
    "sessions.session",
    "admin.logentry",
]

# Never restored, whatever the backup type says: tables that refuse UPDATE and DELETE (admin-portal's append-only audit
# trail, guarded by a PostgreSQL trigger), so clearing or reloading them would make every restore fail. Their rows
# stay in the backups. BACKUPS["RESTORE_SKIP_MODELS"] replaces the list; models of apps that aren't installed are
# ignored.
DEFAULT_RESTORE_SKIP_MODELS = [
    "admin_portal.auditevent",
    "admin_portal.auditoutbox",
]

# Used when the project does not define BACKUPS["BACKUP_TYPES"]. No schedule: automatic backups are opt-in.
DEFAULT_BACKUP_TYPES = {
    "all_models": {
        "name": _("All Models"),
        "description": _("Backup all models"),
        "models": "*",
        "exclude_models_from_import": DEFAULT_EXCLUDE_MODELS,
    },
}


def load_project_backups(main_settings):
    """
    The project's backup configuration: the BACKUPS dict in this app's config/ package (project-owned, never
    shipped or updated by copier), layered over a BACKUPS dict in the project's settings (older setups).
    """
    backups = dict(main_settings.get("BACKUPS") or {})
    if importlib.util.find_spec(f"{__package__}.config") is not None:
        config = importlib.import_module(f"{__package__}.config")
        backups.update(getattr(config, "BACKUPS", None) or {})
    return backups


def extend_superapp_settings(main_settings):
    main_settings["INSTALLED_APPS"] = [
        "superapp.apps.backups",
    ] + main_settings["INSTALLED_APPS"]

    # BACKUP_TYPES replaces the defaults as a whole: merging would append the project's model lists to the defaults.
    project_backups = load_project_backups(main_settings)
    main_settings["BACKUPS"] = {
        **project_backups,
        "BACKUP_TYPES": project_backups.get("BACKUP_TYPES") or DEFAULT_BACKUP_TYPES,
        "RETENTION": {"MAX_BACKUPS": 30, **(project_backups.get("RETENTION") or {})},
    }
    main_settings["BACKUPS"].setdefault("RESTORE_SKIP_MODELS", list(DEFAULT_RESTORE_SKIP_MODELS))

    # setdefault: this app can load before admin-portal (which creates UNFOLD) or without it.
    main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).extend(
        [
            {
                "title": _("Backups"),
                "icon": "database",
                "items": [
                    {
                        "title": _("Backups"),
                        "icon": "backup",
                        "link": reverse_lazy("admin:backups_backup_changelist"),
                        "permission": lambda request: request.user.has_perm("backups.view_backup"),
                    },
                    {
                        "title": _("Restores"),
                        "icon": "restart_alt",
                        "link": reverse_lazy("admin:backups_restore_changelist"),
                        "permission": lambda request: request.user.has_perm("backups.view_restore"),
                    },
                ],
            }
        ]
    )

    # Configure backup schedules
    from .schedule import setup_backup_schedules

    setup_backup_schedules(main_settings)
