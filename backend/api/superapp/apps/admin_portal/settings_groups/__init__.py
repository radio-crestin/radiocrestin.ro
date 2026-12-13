"""Settings groups: an app keeps its settings in one model with exactly one row; the admin's Settings index shows a
card for every group the user may see (after their own personal settings), and each group has a page of its own.

    from superapp.apps.admin_portal.settings_groups.models import SettingsGroup

    class BillingSettings(SettingsGroup):
        settings_label = _("Billing")
        settings_fieldsets = ((_("Numbers"), {"fields": ("invoice_prefix",)}), (_("API"), {"fields": ("api_key",)}))
        secret_fields = ("api_key",)
        invoice_prefix = models.CharField(_("Invoice prefix"), max_length=10, default="INV")
        api_key = models.CharField(_("API key"), max_length=200, blank=True, default="")

        class Meta(SettingsGroup.Meta):
            verbose_name = _("billing settings")

    BillingSettings.load().invoice_prefix

    models/settings_group.py   the base class: its rules, the attributes that shape its page, its hooks
    checks.py                  what ``manage.py check`` reports (superapp_settings.E001-E005)
    versions.py                how ``load()`` keeps a group per process without a cache service
    changes.py                 how a change is saved and audited, and how to make changes wait for approval
    views.py                   the Settings index and a group's page; personal_pages.py: the person's own pages
    profile.py                 Personal details' sections: the portal's (profile_sections.py) and other apps' own
    general.py, mail.py        what the built-in groups General and Mail change

The project's settings, all optional (the defaults shown):

    SUPERAPP_SETTINGS_CHANGES = "superapp.apps.admin_portal.settings_groups.changes.DirectChanges"  # changes.py
    SUPERAPP_SETTINGS_SIDEBAR_GROUP = "administration"   # the sidebar group of the Settings item; None: no item
    SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND = ...         # while Mail is off (mail.py): SMTP with EMAIL_HOST, else
                                                          # the console backend (printed to the log, nothing sent)

This package is a Django app of its own (label ``superapp_settings``), added by admin-portal's settings, so its tables
and migrations stay apart from admin-portal's.
"""
