"""The portal's pages, /parteneri/ on the admin's address: its own URLs (not the admin's, which need staff)."""
from django.urls import include, path, re_path

from .views import access, auth, onboarding, portal, reviews

app_name = 'partners'

urlpatterns = [
    path('', portal.HomeView.as_view(), name='home'),
    path('acces/<str:code>/', access.AccessView.as_view(), name='access'),
    path('autentificare/', auth.PartnerLoginView.as_view(), name='login'),
    path('iesire/', auth.PartnerLogoutView.as_view(), name='logout'),
    path('parola-uitata/', auth.PartnerPasswordResetView.as_view(), name='password_reset'),
    path('parola-uitata/trimis/', auth.PartnerPasswordResetDoneView.as_view(), name='password_reset_done'),
    re_path(r'^parola-noua/(?P<uidb36>[0-9A-Za-z]+)-(?P<key>.+)/$', auth.PartnerPasswordResetFromKeyView.as_view(),
            name='password_reset_key'),
    path('incepe/termeni/', onboarding.TermsStepView.as_view(), name='onboarding_terms'),
    path('incepe/titular/', onboarding.OwnershipStepView.as_view(), name='onboarding_ownership'),
    path('statii/adauga/', portal.AddStationView.as_view(), name='add_station'),
    path('statii/<int:pk>/', portal.StationView.as_view(), name='station'),
    path('statii/<int:pk>/eliminare/', portal.StationRemoveView.as_view(), name='station_remove'),
    path('statii/<int:pk>/sigla-noua/', portal.StationLogoView.as_view(), name='station_logo'),
    path('contacte/', portal.ContactsView.as_view(), name='contacts'),
    path('date/', portal.ProducerView.as_view(), name='producer'),
    path('date/imagine-noua/', portal.ProducerPictureView.as_view(), name='producer_picture'),
    path('recenzii/', reviews.ReviewsView.as_view(), name='reviews'),
    path('recenzii/<int:pk>/', reviews.ReviewReplyView.as_view(), name='review'),
    path('recenzii/<int:pk>/stergere/', reviews.ReviewReplyDeleteView.as_view(), name='review_reply_delete'),
    path('cont/', portal.AccountView.as_view(), name='account'),
    path('cont/recenzii/', reviews.ReviewEmailsView.as_view(), name='review_emails'),
    path('cont/parola/', auth.PasswordChangeView.as_view(), name='password_change'),
    path('cont/titular/', onboarding.OwnershipView.as_view(), name='ownership'),
    path('termeni/', portal.TermsView.as_view(), name='terms'),
    path('termeni/respinge/', portal.RejectView.as_view(), name='reject'),
]


def extend_superapp_urlpatterns(main_urlpatterns):
    main_urlpatterns.append(path('parteneri/', include('superapp.apps.partners.urls')))
