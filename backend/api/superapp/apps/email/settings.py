import os

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _


def extend_superapp_settings(main_settings):
    """The email app: an inbox in the admin, and the platform's EMAIL_BACKEND.

    Environment:
    - TELNYX_API_KEY: sends and reads mailboxes that use Telnyx.
    - TELNYX_API_URL: where those calls go: Telnyx itself unless set, or a proxy that takes the same calls.
    - TELNYX_PUBLIC_KEY: checks the signature of Telnyx's webhooks (Mission Control → Keys & Credentials).
    - SUPERAPP_EMAIL_STORAGE: where attachments go (a STORAGES alias or a callable's dotted path).
    """
    main_settings['INSTALLED_APPS'] += ['superapp.apps.email']
    main_settings['EMAIL_BACKEND'] = 'superapp.apps.email.backend.EmailBackend'
    main_settings['TELNYX_API_KEY'] = os.environ.get('TELNYX_API_KEY', '')
    main_settings['TELNYX_API_URL'] = os.environ.get('TELNYX_API_URL', '')
    main_settings['TELNYX_PUBLIC_KEY'] = os.environ.get('TELNYX_PUBLIC_KEY', '')
    main_settings.setdefault('SUPERAPP_EMAIL_STORAGE', os.environ.get('SUPERAPP_EMAIL_STORAGE', ''))

    main_settings.setdefault('CELERY_BEAT_SCHEDULE', {})
    main_settings['CELERY_BEAT_SCHEDULE'].update({
        # Webhooks bring mail within seconds; this catches any they missed.
        'email-sync-all-mailboxes': {
            'task': 'superapp.apps.email.tasks.sync_all_mailboxes',
            'schedule': 120.0,
        },
        'email-deliver-queued': {
            'task': 'superapp.apps.email.tasks.deliver_queued',
            'schedule': 300.0,
        },
    })

    main_settings['UNFOLD']['SIDEBAR']['navigation'] = main_settings['UNFOLD']['SIDEBAR'].get('navigation', []) + [
        {
            "title": _("Email"),
            "icon": "mail",
            "items": [
                {
                    "title": lambda request: _("Inbox"),
                    "icon": "inbox",
                    "link": reverse_lazy("admin:email_thread_changelist"),
                    "badge": "superapp.apps.email.admin.thread.unread_badge",
                    "permission": lambda request: request.user.has_perm("email.view_thread"),
                },
                {
                    "title": lambda request: _("Mailboxes"),
                    "icon": "alternate_email",
                    "link": reverse_lazy("admin:email_mailbox_changelist"),
                    "permission": lambda request: request.user.has_perm("email.view_mailbox"),
                },
                {
                    "title": lambda request: _("Contacts"),
                    "icon": "contacts",
                    "link": reverse_lazy("admin:email_contact_changelist"),
                    "permission": lambda request: request.user.has_perm("email.view_contact"),
                },
            ],
        },
    ]
