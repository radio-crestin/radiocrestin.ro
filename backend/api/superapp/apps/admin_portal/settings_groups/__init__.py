"""Settings groups: an app keeps its settings in one model with exactly one row, and the admin's Settings page lists
every group for the users who may see it. See the README's "Settings groups" section.

    from superapp.apps.admin_portal.settings_groups.models import SettingsGroup

    class BillingSettings(SettingsGroup):
        settings_label = _("Billing")
        invoice_prefix = models.CharField(_("Invoice prefix"), max_length=10, default="INV")

        class Meta(SettingsGroup.Meta):
            verbose_name = _("billing settings")

    BillingSettings.load().invoice_prefix

This package is a Django app of its own (label ``superapp_settings``), added by admin-portal's settings, so its tables
and migrations stay apart from admin-portal's.
"""
