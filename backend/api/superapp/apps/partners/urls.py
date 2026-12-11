"""The partners' URLs.

- /parteneri/acces/<code>/ (outside the admin): the mailed link, where a partner sets its password; then the admin.
- /parteneri/… : the old portal's addresses go to the admin (/portal/).
- In the admin (extend_superapp_admin_urlpatterns): the partner pages (views/), under /portal/partener/. "My stations"
  is a partner admin (admin/partner_stations.py) with its own pages.
"""
from django.urls import path, re_path
from django.views.generic import RedirectView

from .views import access

app_name = 'partners'

urlpatterns = [
    path('acces/<str:code>/', access.AccessView.as_view(), name='access'),
    re_path(r'^.*$', RedirectView.as_view(pattern_name='admin:index', permanent=False), name='home'),
]


def extend_superapp_urlpatterns(main_urlpatterns):
    from django.urls import include

    main_urlpatterns.append(path('parteneri/', include('superapp.apps.partners.urls')))


def extend_superapp_admin_urlpatterns(main_admin_urlpatterns):
    from superapp.apps.admin_portal.ui.views import ui_page

    from .views import account, details, steps, terms

    main_admin_urlpatterns += [
        ui_page(steps.TermsStepPage, 'partener/incepe/termeni/', 'partners_start_terms'),
        ui_page(steps.OwnershipStepPage, 'partener/incepe/titular/', 'partners_start_owner'),
        ui_page(terms.TermsPage, 'partener/termeni/', 'partners_terms'),
        ui_page(terms.RejectPage, 'partener/termeni/respinge/', 'partners_terms_reject'),
        ui_page(account.AccountPage, 'partener/cont/', 'partners_account'),
        ui_page(account.OwnerPage, 'partener/cont/titular/', 'partners_account_owner'),
        ui_page(details.ContactsPage, 'partener/contacte/', 'partners_contacts'),
        ui_page(details.NewStationPage, 'partener/statie-noua/', 'partners_new_station'),
        ui_page(details.ProducerPage, 'partener/date/', 'partners_producer'),
        ui_page(details.ProducerPicturePage, 'partener/date/imagine-noua/', 'partners_producer_picture'),
    ]
