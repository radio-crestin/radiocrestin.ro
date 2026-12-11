import os

from django.utils.translation import gettext_lazy as _
from django.urls import reverse_lazy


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

    # The admin sidebar: the pages editors use in four groups first, the rest folded under "More" (Forms and
    # Form Submissions, never used, among them), and a search box.
    everyday, more = _sidebar_groups()
    main_settings['UNFOLD']['SIDEBAR']['navigation'][0:0] = everyday      # first, before Users and Backups
    main_settings['UNFOLD']['SIDEBAR']['navigation'] += more
    main_settings['UNFOLD']['SIDEBAR']['show_search'] = True     # finds any page by its name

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
                'schedule': crontab(hour=2, minute=0),  # Daily at 2 AM
            },
            'delete-old-now-playing-history': {
                'task': 'superapp.apps.radio_crestin.tasks.delete_old_now_playing_history.delete_old_now_playing_history',
                'schedule': crontab(hour=2, minute=15),  # Daily at 2:15 AM
            },
            'delete-old-announcement-events': {
                'task': 'superapp.apps.radio_crestin.tasks.delete_old_announcement_events.delete_old_announcement_events',
                'schedule': crontab(hour=2, minute=30),  # Daily at 2:30 AM
            },
            'update-announcement-stat-buckets': {
                'task': 'superapp.apps.radio_crestin.tasks.update_announcement_stat_buckets.update_announcement_stat_buckets',
                'schedule': crontab(minute='*/5'),  # Every 5 minutes
            },
            'sync-daily-verses': {
                'task': 'superapp.apps.radio_crestin.tasks.sync_daily_verses.sync_daily_verses',
                # 01:00 in Romania is 23:00 UTC in winter, 22:00 UTC in summer. The beat reads crontabs
                # in UTC (their rows' time zone, CELERY_TIMEZONE), so it calls the
                # task at both and the task fetches only at 01:00 in Romania.
                'schedule': crontab(hour='22,23', minute=0),
                'kwargs': {'nightly': True},
            },
            'fill-in-song-lyrics': {
                'task': 'superapp.apps.radio_crestin.tasks.fill_in_song_lyrics.fill_in_song_lyrics',
                # Reaches lrclib.net, which the egress proxy must allow; until then each run stops at once.
                'schedule': crontab(minute='*/10'),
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
            'send-scheduled-announcement-pushes': {
                'task': 'superapp.apps.radio_crestin.tasks.send_announcement_push.send_scheduled_announcement_pushes',
                'schedule': crontab(minute='*'),  # Every minute
            },
        })


def _sidebar_groups():
    """The admin sidebar's groups: the pages editors use, and the rest folded under "More"."""
    everyday = [
        {
            "title": _("Stations"),
            "icon": "radio",
            "items": [
                {
                    "title": lambda request: _("Radio Stations"),
                    "icon": "radio",
                    "link": reverse_lazy("admin:radio_crestin_stations_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stations"),
                },
                {
                    "title": lambda request: _("Now Playing History"),
                    "icon": "history",
                    "link": reverse_lazy("admin:radio_crestin_stationsnowplayinghistory_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationsnowplayinghistory"),
                },
                {
                    "title": lambda request: _("Metadata Fetch"),
                    "icon": "sync",
                    "link": reverse_lazy("admin:radio_crestin_stationsmetadatafetch_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationsmetadatafetch"),
                },
                {
                    "title": lambda request: _("Station Uptime"),
                    "icon": "trending_up",
                    "link": reverse_lazy("admin:radio_crestin_stationsuptime_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationsuptime"),
                },
                {
                    "title": lambda request: _("Station Owners"),
                    "icon": "corporate_fare",
                    "link": reverse_lazy("admin:radio_crestin_stationowner_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationowner"),
                },
                {
                    "title": lambda request: _("Agreements"),
                    "icon": "handshake",
                    "link": reverse_lazy("admin:radio_crestin_agreement_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_agreement"),
                },
                {
                    "title": lambda request: _("Station Platforms"),
                    "icon": "devices",
                    "link": reverse_lazy("admin:radio_crestin_stationplatformsettings_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationplatformsettings"),
                },
            ]
        },
        {
            "title": _("Songs and artists"),
            "icon": "music_note",
            "items": [
                {
                    "title": lambda request: _("Songs"),
                    "icon": "music_note",
                    "link": reverse_lazy("admin:radio_crestin_songs_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_songs"),
                },
                {
                    "title": lambda request: _("Artists"),
                    "icon": "person",
                    "link": reverse_lazy("admin:radio_crestin_artists_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_artists"),
                },
                {
                    "title": lambda request: _("Songs without lyrics"),
                    "icon": "lyrics",
                    "link": reverse_lazy("admin:radio_crestin_songwithoutlyrics_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_songs"),
                },
                {
                    "title": lambda request: _("Lyrics Reports"),
                    "icon": "report",
                    "link": reverse_lazy("admin:radio_crestin_lyricsreport_changelist"),
                    "badge": "superapp.apps.radio_crestin.admin.lyrics_reports.open_reports_badge",
                    "badge_variant": "danger",
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_lyricsreport"),
                },
                {
                    "title": lambda request: _("Song variants"),
                    "icon": "difference",
                    "link": reverse_lazy("admin:radio_crestin_songvariant_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_songvariant"),
                },
            ]
        },
        {
            "title": _("App content"),
            "icon": "campaign",
            "items": [
                {
                    "title": lambda request: _("Posts"),
                    "icon": "article",
                    "link": reverse_lazy("admin:radio_crestin_posts_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_posts"),
                },
                {
                    "title": lambda request: _("Announcements"),
                    "icon": "campaign",
                    "link": reverse_lazy("admin:radio_crestin_announcement_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_announcement"),
                },
                {
                    "title": lambda request: _("Daily Verses"),
                    "icon": "menu_book",
                    "link": reverse_lazy("admin:radio_crestin_dailyverse_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_dailyverse"),
                },
                {
                    "title": lambda request: _("TV Background Pictures"),
                    "icon": "wallpaper",
                    "link": reverse_lazy("admin:radio_crestin_backgroundimage_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_backgroundimage"),
                },
                {
                    "title": lambda request: _("TV Background Videos"),
                    "icon": "fireplace",
                    "link": reverse_lazy("admin:radio_crestin_backgroundvideo_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_backgroundvideo"),
                },
            ]
        },
        {
            "title": _("Listeners"),
            "icon": "people",
            "items": [
                {
                    "title": lambda request: _("App Users"),
                    "icon": "people",
                    "link": reverse_lazy("admin:radio_crestin_appusers_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_appusers"),
                },
                {
                    "title": lambda request: _("Reviews"),
                    "icon": "star",
                    "link": reverse_lazy("admin:radio_crestin_reviews_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_reviews"),
                },
                {
                    "title": lambda request: _("Contact Messages"),
                    "icon": "mail",
                    "link": reverse_lazy("admin:radio_crestin_contactmessage_changelist"),
                    "badge": "superapp.apps.radio_crestin.admin.contact_messages.new_messages_badge",
                    "badge_variant": "danger",
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_contactmessage"),
                },
                {
                    "title": lambda request: _("Share Links"),
                    "icon": "share",
                    "link": reverse_lazy("admin:radio_crestin_sharelink_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_sharelink"),
                },
            ]
        },
    ]
    more = [
        {
            "title": _("More"),
            "icon": "more_horiz",
            "collapsible": True,
            "items": [
                {
                    "title": lambda request: _("Now Playing"),
                    "icon": "play_circle",
                    "link": reverse_lazy("admin:radio_crestin_stationsnowplaying_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationsnowplaying"),
                },
                {
                    "title": lambda request: _("Station Streams"),
                    "icon": "stream",
                    "link": reverse_lazy("admin:radio_crestin_stationstreams_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationstreams"),
                },
                {
                    "title": lambda request: _("Playlist Items"),
                    "icon": "playlist_play",
                    "link": reverse_lazy("admin:radio_crestin_stationplaylistitems_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationplaylistitems"),
                },
                {
                    "title": lambda request: _("Station Groups"),
                    "icon": "folder",
                    "link": reverse_lazy("admin:radio_crestin_stationgroups_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationgroups"),
                },
                {
                    "title": lambda request: _("Station to Group"),
                    "icon": "link",
                    "link": reverse_lazy("admin:radio_crestin_stationtostationgroup_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationtostationgroup"),
                },
                {
                    "title": lambda request: _("Metadata Categories"),
                    "icon": "category",
                    "link": reverse_lazy("admin:radio_crestin_stationmetadatafetchcategories_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_stationmetadatafetchcategories"),
                },
                {
                    "title": lambda request: _("Song recordings"),
                    "icon": "graphic_eq",
                    "link": reverse_lazy("admin:radio_crestin_songrecording_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_songrecording"),
                },
                {
                    "title": lambda request: _("Song terms"),
                    "icon": "sell",
                    "link": reverse_lazy("admin:radio_crestin_songterm_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_songterm"),
                },
                {
                    "title": lambda request: _("YouTube channels"),
                    "icon": "smart_display",
                    "link": reverse_lazy("admin:radio_crestin_youtubechannel_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_youtubechannel"),
                },
                {
                    "title": lambda request: _("Song and Picture Categories"),
                    "icon": "sell",
                    "link": reverse_lazy("admin:radio_crestin_contentcategory_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_contentcategory"),
                },
                {
                    "title": lambda request: _("Song Thumbnail Checks"),
                    "icon": "image_search",
                    "link": reverse_lazy("admin:radio_crestin_songthumbnailchecks_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_songthumbnailchecks"),
                },
                {
                    "title": lambda request: _("Announcement Categories"),
                    "icon": "label",
                    "link": reverse_lazy("admin:radio_crestin_announcementcategory_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_announcementcategory"),
                },
                {
                    "title": lambda request: _("Announcement Settings"),
                    "icon": "tune",
                    "link": reverse_lazy("admin:radio_crestin_announcementsettings_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_announcementsettings"),
                },
                {
                    "title": lambda request: _("Listening Sessions"),
                    "icon": "headphones",
                    "link": reverse_lazy("admin:radio_crestin_listeningsessions_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_listeningsessions"),
                },
                {
                    "title": lambda request: _("Session Recording"),
                    "icon": "videocam",
                    "link": reverse_lazy("admin:radio_crestin_sessionrecordingconfig_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_sessionrecordingconfig"),
                },
                {
                    "title": lambda request: _("Session Recording Overrides"),
                    "icon": "video_settings",
                    "link": reverse_lazy("admin:radio_crestin_sessionrecordingoverride_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_sessionrecordingoverride"),
                },
                {
                    "title": lambda request: _("Forms"),
                    "icon": "description",
                    "link": reverse_lazy("admin:radio_crestin_form_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_form"),
                },
                {
                    "title": lambda request: _("Form Submissions"),
                    "icon": "inbox",
                    "link": reverse_lazy("admin:radio_crestin_formsubmission_changelist"),
                    "permission": lambda request: request.user.has_perm("radio_crestin.view_formsubmission"),
                },
            ]
        },
    ]
    return everyday, more


# The pages of the shared apps that they don't put in the sidebar themselves (show_all_applications is off):
# (title, icon, model, the permission that shows it).
ACCOUNT_PAGES = [
    (_("Invitations"), "forward_to_inbox", "authentication.invite", "authentication.view_invite"),
    (_("Email Addresses"), "alternate_email", "account.emailaddress", "account.view_emailaddress"),
    (_("Second Factors"), "phonelink_lock", "mfa.authenticator", "mfa.view_authenticator"),
    (_("Social Accounts"), "account_circle", "socialaccount.socialaccount", "socialaccount.view_socialaccount"),
    (_("Social Applications"), "apps", "socialaccount.socialapp", "socialaccount.view_socialapp"),
    (_("Social Tokens"), "key", "socialaccount.socialtoken", "socialaccount.view_socialtoken"),
]


def _link_shared_apps_pages(main_settings):
    from superapp.apps.admin_portal.sidebar import add_sidebar_item, register_sidebar_group

    add_sidebar_item(main_settings, "administration", {
        "title": _("Audit Trail"),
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
