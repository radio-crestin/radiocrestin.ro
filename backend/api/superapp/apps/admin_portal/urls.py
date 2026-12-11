from django.shortcuts import redirect
from django.urls import include, path

from superapp.apps.admin_portal.autocomplete import SmartSelectAutocompleteJsonView


def extend_superapp_urlpatterns(main_urlpatterns):
    from .sites import superapp_admin_site

    main_urlpatterns += [
        path("", lambda request: redirect("admin:index"), name="homepage"),
        path("i18n/", include("django.conf.urls.i18n")),
        path("portal/", include("massadmin.urls"), kwargs={"admin_site": superapp_admin_site}),
        path(
            "portal/autocomplete/",
            SmartSelectAutocompleteJsonView.as_view(admin_site=superapp_admin_site),
            name="smart-select-autocomplete",
        ),
        path("portal/", superapp_admin_site.urls),
    ]


def extend_superapp_admin_urlpatterns(main_admin_urlpatterns):
    from .notifications.urls import admin_urlpatterns as notifications_urlpatterns
    from .settings_groups.urls import admin_urlpatterns as settings_groups_urlpatterns
    from .sites import superapp_admin_site
    from .ui.dashboard.urls import admin_urlpatterns as dashboard_urlpatterns

    main_admin_urlpatterns += [
        *settings_groups_urlpatterns(superapp_admin_site),
        # The bell, its panel and the Notifications page (notifications/).
        *notifications_urlpatterns(superapp_admin_site),
        # Dashboards' widgets, their catalogue and each person's arrangement (ui/dashboard/).
        *dashboard_urlpatterns(superapp_admin_site),
    ]
    # The admin theme's component gallery (ui/gallery.py) and the account menu's theme and language
    # (ui/preferences.py): a POST, signed in.
    from .ui import preferences
    from .ui.gallery import GalleryPage
    from .ui.views import ui_page

    from .ui.favicon import favicon_view
    from .ui.shortcuts import ShortcutsPage

    main_admin_urlpatterns += [
        ui_page(GalleryPage, "ui/gallery/", "ui_gallery"),
        # The site's mark as the favicon, when the project names none (ui/favicon.py): public, nothing personal.
        path("ui/favicon.svg", favicon_view, name="ui_favicon"),
        ui_page(ShortcutsPage, "ui/shortcuts/", "ui_shortcuts"),  # "?": the keyboard shortcuts drawer
        path("ui/preferences/", superapp_admin_site.admin_view(preferences.save_view), name="ui_preferences"),
    ]
