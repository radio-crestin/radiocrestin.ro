from django.apps import apps
from django.urls import include, path
from django.views.generic import RedirectView


def extend_superapp_urlpatterns(main_urlpatterns):
    from . import views

    main_urlpatterns += [
        # /accounts/ ("homepage_login") was the login page of the old allauth fork. It redirects to allauth's login
        # page, keeping the query string (?next=...), so old links and LOGIN_URL = "homepage_login" keep working.
        path(
            "accounts/",
            RedirectView.as_view(pattern_name="account_login", query_string=True),
            name="homepage_login",
        ),
        # Before allauth's own pattern for the same path: the password change also answers inside admin_portal's
        # dialog (views.PasswordChangeInDialog).
        path("accounts/password/change/", views.password_change, name="account_change_password"),
        # Before allauth's own pattern for the same path: removing a passkey asks the MFA adapter first.
        path("accounts/2fa/webauthn/keys/<int:pk>/remove/", views.remove_passkey, name="mfa_remove_webauthn"),
        # "Continue" on the second-factor pages: where the sign-in was headed (second_factor.continue_url).
        path("accounts/2fa/continue/", views.second_factor_continue, name="superapp_mfa_continue"),
        # Invites: the mailed link swaps its token for a session value and redirects to the page without it.
        path("accounts/invite/<str:token>/", views.invite_accept, name="superapp_invite_accept"),
        path("accounts/invite/", views.invite_set_password, name="superapp_invite"),
    ]
    if not apps.is_installed("allauth.usersessions"):
        # Signed cookie sessions: allauth has no sessions page then; this one explains why, under the same name.
        main_urlpatterns.append(path("accounts/sessions/", views.sessions_not_tracked, name="usersessions_list"))
    main_urlpatterns.append(path("accounts/", include("allauth.urls")))


def extend_superapp_admin_urlpatterns(main_admin_urlpatterns):
    from superapp.apps.admin_portal.sites import superapp_admin_site

    from .admin_pages import roles_view

    main_admin_urlpatterns += [
        path("roles/", roles_view(superapp_admin_site), name="authentication_roles"),
    ]
