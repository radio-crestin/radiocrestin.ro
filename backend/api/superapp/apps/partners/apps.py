from django.apps import AppConfig
from django.db.models.signals import post_migrate
from django.utils.translation import gettext_lazy as _


class PartnersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'superapp.apps.partners'
    label = 'partners'
    verbose_name = _("Partners")

    def ready(self):
        from . import dashboard_widgets
        from superapp.apps.admin_portal.ui.layers import register_html_class

        from .access import lists_centred, sync_after_migrate
        from .signals import agreements  # noqa: F401  (each agreement's login, made at the invite)
        from .signals import reviews  # noqa: F401  (connects the owner's email about a new review)
        from .signals import stations  # noqa: F401  (the "My stations" count, forgotten when a station changes)

        dashboard_widgets.register()  # a station owner's home in the admin (views/home.py)
        register_html_class(lists_centred)  # a partner's lists are as wide as its other pages

        # After every migrate: the "Parteneri" group as the partner admins declare it (access.py).
        post_migrate.connect(sync_after_migrate, dispatch_uid='superapp_partners_sync_group')
