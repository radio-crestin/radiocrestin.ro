from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _


def extend_superapp_settings(main_settings):
    """Extend main SuperApp settings with radio_crestin app configuration."""

    # Add this app to INSTALLED_APPS
    main_settings['INSTALLED_APPS'] += ['superapp.apps.radio_crestin']
    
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
    import os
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
            # The outage log keeps a year (services/uptime.py).
            'forget-old-outages': {
                'task': 'superapp.apps.radio_crestin.tasks.forget_old_outages.forget_old_outages',
                'schedule': crontab(minute=50, hour=3),
            },
            'send-scheduled-announcement-pushes': {
                'task': 'superapp.apps.radio_crestin.tasks.send_announcement_push.send_scheduled_announcement_pushes',
                'schedule': crontab(minute='*'),  # Every minute
            },
        })


# The pages of the shared apps that they don't put in the sidebar themselves (show_all_applications is off):
# (title, icon, model, the permission that shows it).
ACCOUNT_PAGES = [
    (_("Invitations"), "key", "authentication.invite", "authentication.view_invite"),
    (_("Email addresses"), "mail", "account.emailaddress", "account.view_emailaddress"),
    (_("Second factors"), "phonelink_lock", "mfa.authenticator", "mfa.view_authenticator"),
    (_("Social accounts"), "usercircle", "socialaccount.socialaccount", "socialaccount.view_socialaccount"),
    (_("Social applications"), "apps", "socialaccount.socialapp", "socialaccount.view_socialapp"),
    (_("Social tokens"), "key", "socialaccount.socialtoken", "socialaccount.view_socialtoken"),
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
