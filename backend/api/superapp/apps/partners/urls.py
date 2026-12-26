"""The partners' URLs.

- In the admin (extend_superapp_admin_urlpatterns):
  - /portal/acces/<code>/ (admin:partners_access): the mailed link, where a partner sets its password (no sign-in).
  - /portal/parole-uzuale.txt (admin:partners_common_passwords): the passwords that page's checklist refuses.
  - the partner pages (views/), under /portal/partener/. "My stations" is a partner admin (admin/partner_stations.py)
    with its own pages.
- /parteneri/… : the old portal's addresses: the link goes to /portal/acces/<code>/, the rest to /portal/.
"""
from django.urls import path, re_path
from django.views.generic import RedirectView

from .views import access

app_name = 'partners'

urlpatterns = [
    path('acces/<str:code>/', access.old_link, name='access'),
    re_path(r'^.*$', RedirectView.as_view(pattern_name='admin:index', permanent=False), name='home'),
]


def extend_superapp_urlpatterns(main_urlpatterns):
    from django.urls import include

    main_urlpatterns.append(path('parteneri/', include('superapp.apps.partners.urls')))


def card_page(view_class, route: str, name: str):
    """A first step's page in the sign-in card (views/onboarding.py): signed in (the admin's sign-in otherwise), a
    partner's only, marked for the guard."""
    from superapp.apps.admin_portal.sites import superapp_admin_site

    from .partner_admin import partner_view

    return path(route, superapp_admin_site.admin_view(partner_view(view_class.as_view())), name=name)


def extend_superapp_admin_urlpatterns(main_admin_urlpatterns):
    from superapp.apps.admin_portal.sites import superapp_admin_site
    from superapp.apps.admin_portal.ui.views import ui_page

    from .partner_admin import partner_view
    from .views import access, account, announcements, details, onboarding, terms

    main_admin_urlpatterns += [
        path('acces/<str:code>/', access.AccessView.as_view(), name='partners_access'),
        path('parole-uzuale.txt', access.common_passwords, name='partners_common_passwords'),
        card_page(onboarding.OwnerStep, 'partener/incepe/titular/', 'partners_start_owner'),
        card_page(onboarding.RepresentativeStep, 'partener/incepe/reprezentant/', 'partners_start_representative'),
        card_page(onboarding.TermsStep, 'partener/incepe/termeni/', 'partners_start_terms'),
        # The stations guide's old addresses (gone 2026-12-11): My stations, or the station's page.
        path('partener/incepe/statii/', superapp_admin_site.admin_view(partner_view(onboarding.old_guide)),
             name='partners_start_stations'),
        path('partener/incepe/statii/<int:station_id>/', superapp_admin_site.admin_view(partner_view(onboarding.old_guide)),
             name='partners_start_station'),
        ui_page(terms.TermsPage, 'partener/termeni/', 'partners_terms'),
        ui_page(account.AccountPage, 'partener/cont/', 'partners_account'),
        ui_page(account.DeleteAccountPage, 'partener/cont/sterge/', 'partners_account_delete'),
        path('cont-sters/', account.AccountDeletedPage.as_view(), name='partners_account_deleted'),
        ui_page(account.OwnerPage, 'partener/cont/titular/', 'partners_account_owner'),
        ui_page(account.EmailsPage, 'partener/cont/emailuri/', 'partners_account_emails'),
        ui_page(details.ContactsPage, 'partener/contacte/', 'partners_contacts'),
        ui_page(announcements.AnnouncementsExplainedPage, 'partener/anunturi/unde-apar/',
                'partners_announcements_explained'),
        ui_page(details.NewStationPage, 'partener/statie-noua/', 'partners_new_station'),
        ui_page(details.ProducerPage, 'partener/date/', 'partners_producer'),
        ui_page(details.ProducerPicturePage, 'partener/date/imagine-noua/', 'partners_producer_picture'),
    ]
