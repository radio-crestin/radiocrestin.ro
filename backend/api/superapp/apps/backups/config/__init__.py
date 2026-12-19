"""Radio Crestin's backup types: owned by the project, never shipped or updated by the template (copier.yml)."""

from django.utils.translation import gettext_lazy as _

from ..settings import DEFAULT_EXCLUDE_MODELS

BACKUPS = {
    "BACKUP_TYPES": {
        "all_models": {
            "name": _("All Models"),
            "description": _("Backup all models"),
            "models": "*",
            "exclude_models_from_import": DEFAULT_EXCLUDE_MODELS,
        },
        "essential_data": {
            "name": _("Essential Data"),
            "description": _("Backup essential data only"),
            "models": [
                "radio_crestin.stationsmetadatafetch",
                "radio_crestin.stationtostationgroup",
                "radio_crestin.stationstreams",
                "radio_crestin.posts",
                "radio_crestin.stations",
                "radio_crestin.stationgroups",
                "radio_crestin.stationmetadatafetchcategories",
            ],
            "exclude_models_from_import": [],
            "exclude_fields": {
                "radio_crestin.stations": ["latest_station_uptime", "latest_station_now_playing"],
            },
            "schedule": {
                "enabled": True,
                "hour": 3,
                "minute": 0,
                "day_of_week": 1,  # Monday
            },
        },
    },
    "RETENTION": {
        "MAX_BACKUPS": 30,
    },
}
