from django.apps import apps
from django.conf import settings
from django.urls import include, path
from django.views.generic import RedirectView


def has_profile() -> bool:
    """admin-portal has Settings › Personal details with sections of other apps and rows added to its User section
    (profile_sections.py: extend_profile_section, admin-portal 0.16 and later)."""
    try:
        from superapp.apps.admin_portal.settings_groups import profile
    except ImportError:
        return False
    return hasattr(profile, "extend_profile_section")


def folded_account_pages():
    """The account pages Personal details shows, each sending whoever may open it there (profile_links.folded), at
    their own paths and names, before allauth's."""
    from allauth.mfa.base.views import index as mfa_index

    from . import views
    from .profile_links import folded

    found = [path("accounts/2fa/", folded(mfa_index, "two-step"), name="mfa_index")]
    if "webauthn" in getattr(settings, "MFA_SUPPORTED_TYPES", ()):
        from allauth.mfa.webauthn.views import list_webauthn

        found.append(path("accounts/2fa/webauthn/", folded(list_webauthn, "two-step"), name="mfa_list_webauthn"))
    if apps.is_installed("allauth.usersessions"):
        from allauth.usersessions.views import list_usersessions as sessions_page
    else:
        sessions_page = views.sessions_not_tracked
    found.append(path("accounts/sessions/", folded(sessions_page, "sessions"), name="usersessions_list"))
    if apps.is_installed("allauth.socialaccount"):
        from allauth.socialaccount.views import connections

        found.append(
            path("accounts/3rdparty/", folded(connections, "connected-accounts"), name="socialaccount_connections")
        )
    return found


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
    if has_profile():
        # Shown on Personal details now; the sessions page explains, under allauth's name, why signed cookie sessions
        # have no list.
        main_urlpatterns += folded_account_pages()
    elif not apps.is_installed("allauth.usersessions"):
        # Signed cookie sessions: allauth has no sessions page then; this one explains why, under the same name.
        main_urlpatterns.append(path("accounts/sessions/", views.sessions_not_tracked, name="usersessions_list"))
    main_urlpatterns.append(path("accounts/", include("allauth.urls")))


def extend_superapp_admin_urlpatterns(main_admin_urlpatterns):
    from superapp.apps.admin_portal.sites import superapp_admin_site

    from .admin_pages import roles_view

    main_admin_urlpatterns += [
        path("roles/", roles_view(superapp_admin_site), name="authentication_roles"),
    ]
    if has_profile():
        main_admin_urlpatterns += profile_urlpatterns(superapp_admin_site)


def profile_urlpatterns(admin_site):
    """The dialogs of this app's sections of Personal details (profile_views.py), behind the admin's sign-in."""
    from . import profile_views as views

    pages = [
        ("settings/personal/passkeys/<int:pk>/remove/", views.remove_passkey, "remove_passkey"),
        ("settings/personal/two-step/app/remove/", views.remove_app, "remove_app"),
        ("settings/personal/two-step/add/", views.add_method, "add_method"),
        ("settings/personal/two-step/default/<slug:kind>/", views.default_method, "default_method"),
        ("settings/personal/accounts/<int:pk>/disconnect/", views.disconnect, "disconnect"),
        ("settings/personal/sessions/sign-out-others/", views.sign_out_others, "sign_out_others"),
        ("settings/personal/sessions/<int:pk>/sign-out/", views.sign_out_session, "sign_out_session"),
    ]
    return [
        path(route, admin_site.admin_view(view), name=f"authentication_profile_{name}") for route, view, name in pages
    ]
