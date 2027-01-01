import os

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _


def extend_superapp_settings(main_settings):
    """Extend main SuperApp settings with radio_crestin app configuration."""

    # Add this app to INSTALLED_APPS
    main_settings['INSTALLED_APPS'] += ['superapp.apps.radio_crestin']

    # Mail goes out from the default mailbox of the email app (contact@radiocrestin.ro, through Telnyx);
    # what people attach to the mail they send us stays in the private bucket.
    main_settings['DEFAULT_FROM_EMAIL'] = os.environ.get('DEFAULT_FROM_EMAIL', 'Echipa Radio Creștin <contact@radiocrestin.ro>')
    main_settings['SUPERAPP_EMAIL_STORAGE'] = 'superapp.apps.storage.config.get_private_storage'
    
    # Add custom subdomain routing middleware (must be early in the middleware stack)
    middleware_class = 'superapp.apps.radio_crestin.middleware.SubdomainRoutingMiddleware'
    if middleware_class not in main_settings['MIDDLEWARE']:
        # Insert after SecurityMiddleware but before other middlewares
        try:
            security_index = main_settings['MIDDLEWARE'].index('django.middleware.security.SecurityMiddleware')
            main_settings['MIDDLEWARE'].insert(security_index + 1, middleware_class)
        except ValueError:
            # If SecurityMiddleware not found, add at the beginning
            main_settings['MIDDLEWARE'].insert(0, middleware_class)

    # The admin's sidebar: our pages by what staff do (sidebar.py).
    from .sidebar import add_pages

    add_pages(main_settings)

    _link_shared_apps_pages(main_settings)

    # Configure Celery Beat schedules for cleanup tasks
    setup_scheduled_tasks = os.getenv('SETUP_SCHEDULED_TASKS', 'true').lower() == 'true'
    
    if setup_scheduled_tasks:
        from celery.schedules import crontab

        # Initialize CELERY_BEAT_SCHEDULE if it doesn't exist
        if 'CELERY_BEAT_SCHEDULE' not in main_settings:
            main_settings['CELERY_BEAT_SCHEDULE'] = {}

        # Add radio_crestin cleanup tasks
        main_settings['CELERY_BEAT_SCHEDULE'].update({
            'delete-stale-listening-sessions': {
                'task': 'superapp.apps.radio_crestin.tasks.delete_stale_listening_sessions.delete_stale_listening_sessions',
                'schedule': crontab(minute='*'),  # Every minute
            },
            'delete-old-anonymous-users': {
                'task': 'superapp.apps.radio_crestin.tasks.delete_old_anonymous_users.delete_old_anonymous_users',
                'schedule': crontab(hour=2, minute=0),  # Daily at 02:00 UTC (04:00 or 05:00 in Romania)
            },
            'delete-old-now-playing-history': {
                'task': 'superapp.apps.radio_crestin.tasks.delete_old_now_playing_history.delete_old_now_playing_history',
                'schedule': crontab(hour=2, minute=15),  # Daily at 02:15 UTC
            },
            'delete-old-announcement-events': {
                'task': 'superapp.apps.radio_crestin.tasks.delete_old_announcement_events.delete_old_announcement_events',
                'schedule': crontab(hour=2, minute=30),  # Daily at 02:30 UTC
            },
            'update-announcement-stat-buckets': {
                'task': 'superapp.apps.radio_crestin.tasks.update_announcement_stat_buckets.update_announcement_stat_buckets',
                'schedule': crontab(minute='*/5'),  # Every 5 minutes
            },
            # The stations' listening days for the partner portal's statistics (services/listening_days.py).
            'update-listening-days': {
                'task': 'superapp.apps.radio_crestin.tasks.update_listening_days.update_listening_days',
                'schedule': crontab(minute=40),  # Hourly: a day is filled once it is over (after 00:30 in Bucharest)
            },
            # Radio Creștin's own listeners (HLS) each minute, for the listener numbers over time
            # (services/hls_listeners.py): one aggregate query and one insert.
            'record-hls-listeners': {
                'task': 'superapp.apps.radio_crestin.tasks.record_hls_listeners.record_hls_listeners',
                'schedule': crontab(minute='*'),
            },
            # The outage log keeps a year (services/uptime.py).
            'forget-old-outages': {
                'task': 'superapp.apps.radio_crestin.tasks.forget_old_outages.forget_old_outages',
                'schedule': crontab(minute=50, hour=3),
            },
            'sync-daily-verses': {
                'task': 'superapp.apps.radio_crestin.tasks.sync_daily_verses.sync_daily_verses',
                # 01:00 in Romania is 23:00 UTC in winter, 22:00 UTC in summer. The beat reads crontabs
                # in UTC (their rows' time zone, CELERY_TIMEZONE), so it calls the
                # task at both and the task fetches only at 01:00 in Romania.
                'schedule': crontab(hour='22,23', minute=0),
                'kwargs': {'nightly': True},
            },
            'queue-song-recordings': {
                'task': 'superapp.apps.radio_crestin.tasks.queue_song_recordings.queue_song_recordings',
                # Feeds the lyrics worker (backend/lyrics_worker/); harmless while none runs.
                'schedule': crontab(minute='5-59/10'),
            },
            'dedupe-songs': {
                'task': 'superapp.apps.radio_crestin.tasks.dedupe_songs.dedupe_songs',
                # Songs made before variants, put right and merged (services/song_variants.py).
                'schedule': crontab(minute='*/5'),
            },
            'count-song-terms': {
                'task': 'superapp.apps.radio_crestin.tasks.count_song_terms.count_song_terms',
                # The words the lyrics worker's AI describes songs with (services/song_terms.py).
                'schedule': crontab(minute=40),
            },
            'index-song-fingerprints': {
                'task': 'superapp.apps.radio_crestin.tasks.index_song_fingerprints.index_song_fingerprints',
                # The index that finds a station's song by its sound (services/fingerprint_index.py).
                'schedule': crontab(minute='*'),
            },
            'restore-station-logos': {
                'task': 'superapp.apps.radio_crestin.tasks.restore_station_logos.restore_station_logos',
                'schedule': crontab(minute=7),  # Every hour
            },
            'update-story-stat-buckets': {
                'task': 'superapp.apps.radio_crestin.tasks.update_story_stat_buckets.update_story_stat_buckets',
                'schedule': crontab(minute='*/5'),  # Every 5 minutes
            },
            'delete-old-story-events': {
                'task': 'superapp.apps.radio_crestin.tasks.delete_old_story_events.delete_old_story_events',
                'schedule': crontab(hour=2, minute=40),  # Daily at 2:40 AM
            },
            'refresh-story-embeds': {
                'task': 'superapp.apps.radio_crestin.tasks.refresh_story_embeds.refresh_story_embeds',
                'schedule': crontab(hour=4, minute=10),  # Daily at 4:10 AM
            },
            'send-scheduled-announcement-pushes': {
                'task': 'superapp.apps.radio_crestin.tasks.send_announcement_push.send_scheduled_announcement_pushes',
                'schedule': crontab(minute='*'),  # Every minute
            },
            'advance-announcement-push-tests': {
                'task': 'superapp.apps.radio_crestin.tasks.send_announcement_push.advance_announcement_push_tests',
                'schedule': crontab(minute='*'),  # Every minute
            },
        })


# The pages of the shared apps that they don't put in the sidebar themselves (show_all_applications is off):
# (title, icon, model, the permission that shows it).
# A person's sign-in records (invitations, email addresses, second factors, external accounts) open from their page in
# Users instead (admin/people.py); the sign-in providers go to System (sidebar.py's SYSTEM).
ACCOUNT_PAGES = [
    (_("Social applications"), "apps", "socialaccount.socialapp", "socialaccount.view_socialapp"),
]


def _link_shared_apps_pages(main_settings):
    from superapp.apps.admin_portal.sidebar import add_sidebar_item, register_sidebar_group

    add_sidebar_item(main_settings, "administration", {
        "title": _("Audit trail"),
        "icon": "history",
        "link": reverse_lazy("admin:admin_portal_auditevent_changelist"),
        "permission": "admin_portal.view_auditevent",
    }, order=70)
    # Right after the authentication app's "Users" group (appended without an order, which counts as 500).
    register_sidebar_group(main_settings, "accounts", _("Accounts"), order=510)
    for order, (title, icon, model, permission) in enumerate(ACCOUNT_PAGES):
        app_label, model_name = model.split(".")
        add_sidebar_item(main_settings, "accounts", {
            "title": title,
            "icon": icon,
            "link": reverse_lazy(f"admin:{app_label}_{model_name}_changelist"),
            "permission": permission,
        }, order=order * 10)
