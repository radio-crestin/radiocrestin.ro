import os

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _


def extend_superapp_settings(main_settings):
    main_settings["INSTALLED_APPS"] = (
        [
            "django_celery_beat",
            "django_celery_results",
        ]
        + main_settings["INSTALLED_APPS"]
        + [
            "superapp.apps.tasks",
        ]
    )
    main_settings.setdefault("UNFOLD", {}).setdefault("TABS", []).extend(
        [
            {
                "models": [
                    "django_celery_beat.clockedschedule",
                    "django_celery_beat.crontabschedule",
                    "django_celery_beat.intervalschedule",
                    "django_celery_beat.periodictask",
                    "django_celery_beat.solarschedule",
                ],
                "items": [
                    {
                        "title": _("Clocked"),
                        "icon": "hourglass_bottom",
                        "link": reverse_lazy("admin:django_celery_beat_clockedschedule_changelist"),
                    },
                    {
                        "title": _("Crontabs"),
                        "icon": "update",
                        "link": reverse_lazy("admin:django_celery_beat_crontabschedule_changelist"),
                    },
                    {
                        "title": _("Intervals"),
                        "icon": "arrow_range",
                        "link": reverse_lazy("admin:django_celery_beat_intervalschedule_changelist"),
                    },
                    {
                        "title": _("Periodic tasks"),
                        "icon": "task",
                        "link": reverse_lazy("admin:django_celery_beat_periodictask_changelist"),
                    },
                    {
                        "title": _("Solar events"),
                        "icon": "event",
                        "link": reverse_lazy("admin:django_celery_beat_solarschedule_changelist"),
                    },
                ],
            },
        ]
    )
    main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).extend(
        [
            {
                # Sentence case, as every other title of the admin.
                "title": _("Celery management"),
                "icon": "add_task",
                "separator": True,
                "items": [
                    {
                        "title": _("Task results"),
                        "icon": "add_task",
                        "link": reverse_lazy("admin:django_celery_results_taskresult_changelist"),
                        "permission": lambda request: request.user.has_perm("django_celery_results.view_taskresult"),
                    },
                    {
                        "title": _("Group results"),
                        "icon": "atr",
                        "link": reverse_lazy("admin:django_celery_results_groupresult_changelist"),
                        "permission": lambda request: request.user.has_perm("django_celery_results.view_groupresult"),
                    },
                    {
                        "title": _("Scheduled tasks"),
                        "icon": "task_alt",
                        "link": reverse_lazy("admin:django_celery_beat_periodictask_changelist"),
                        "permission": lambda request: request.user.has_perm("django_celery_beat.view_periodictask"),
                    },
                ],
            },
        ]
    )
    ######################################################################
    # Celery
    # Docs: https://docs.celeryq.dev/en/stable/django/first-steps-with-django.html
    ######################################################################
    # CELERY_BROKER_URL names any broker Celery supports (Redis, RabbitMQ, ...). REDIS_BROKER_URL
    # stays the fallback because projects set it for the Redis cache too.
    broker_url = os.environ.get("CELERY_BROKER_URL") or os.environ.get("REDIS_BROKER_URL")
    main_settings.update(
        {
            "CELERY_BROKER_URL": broker_url,
            "CELERY_ACCEPT_CONTENT": ["application/json"],
            "CELERY_TASK_SERIALIZER": "json",
            "CELERY_RESULT_SERIALIZER": "json",
            "CELERY_TASK_TRACK_STARTED": True,
            "CELERY_RESULT_BACKEND": "django-db",
            "CELERY_CACHE_BACKEND": "django-cache",
            "CELERY_RESULT_EXTENDED": True,
            "CELERY_TASK_TIME_LIMIT": 60 * 60,  # 1h
        }
    )

    ######################################################################
    # Celery Beat
    # Docs: https://django-celery-beat.readthedocs.io/en/latest/
    ######################################################################
    main_settings.update(
        {
            "CELERY_BEAT_SCHEDULER": "django_celery_beat.schedulers:DatabaseScheduler",
        }
    )
    # Timezone-aware beat whenever Django stores aware datetimes (USE_TZ). Forced to False
    # up to v0.0.9: beat then saved last_run_at as naive UTC, Django read it as TIME_ZONE,
    # and with a non-UTC TIME_ZONE every crontab entry looked due again on each schedule
    # reload for the length of the offset (a nightly job ran 26 times a night). A project
    # that needs the old value sets DJANGO_CELERY_BEAT_TZ_AWARE before
    # extend_superapp_settings runs.
    main_settings.setdefault("DJANGO_CELERY_BEAT_TZ_AWARE", main_settings.get("USE_TZ", True))

    ######################################################################
    # Cache
    # The project's own CACHES wins. The Redis cache on REDIS_BROKER_URL is only
    # configured when the project defines no CACHES.
    ######################################################################
    redis_url = os.environ.get("REDIS_BROKER_URL")
    if redis_url and "CACHES" not in main_settings:
        main_settings["CACHES"] = {
            "default": {
                "BACKEND": "django.core.cache.backends.redis.RedisCache",
                "LOCATION": redis_url,
            }
        }
