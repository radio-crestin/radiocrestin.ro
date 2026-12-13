import os

from django.conf import settings
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _


def reverse_lazy_with_params(viewname, urlconf=None, args=None, kwargs=None, current_app=None, params=None):
    """
    Lazy version of reverse with query parameters.
    Both the URL and the parameters are evaluated lazily.
    """
    lazy_url = reverse_lazy(viewname, urlconf, args, kwargs, current_app)

    if params is None:
        return lazy_url

    def _add_params():
        url = lazy_url.__str__()
        param_string = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{url}?{param_string}" if param_string else url

    # Create a lazy object that will evaluate the URL with parameters when needed
    from django.utils.functional import lazy

    return lazy(_add_params, str)()


CONSOLE_MAIL = "django.core.mail.backends.console.EmailBackend"
SETTINGS_PAGE_MAIL = "superapp.apps.admin_portal.settings_groups.mail.EmailBackend"


def configure_mail(main_settings):
    """Mail goes out only through a configured provider: Resend with RESEND_API_KEY, or the project's own EMAIL_HOST
    or EMAIL_BACKEND. Without one every message is printed to the log (Django's console backend) instead of failing
    against an SMTP server on localhost, so tests, harness projects and dev never send real mail. Tests use Django's
    locmem backend whatever is set here. With admin-portal installed its Settings > Mail backend stays in place and
    only its fallback (SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND, unless the project set it) becomes the console."""
    if os.environ.get("RESEND_API_KEY"):
        main_settings["EMAIL_BACKEND"] = "django.core.mail.backends.smtp.EmailBackend"
        main_settings["DEFAULT_FROM_EMAIL"] = os.environ["RESEND_FROM_EMAIL"]
        main_settings["EMAIL_HOST"] = "smtp.resend.com"
        main_settings["EMAIL_PORT"] = 465
        main_settings["EMAIL_USE_SSL"] = True
        main_settings["EMAIL_HOST_USER"] = "resend"
        main_settings["EMAIL_HOST_PASSWORD"] = os.environ["RESEND_API_KEY"]
        return
    if main_settings.get("EMAIL_HOST", "localhost") != "localhost":
        return  # the project's own SMTP relay
    backend = main_settings.get("EMAIL_BACKEND")
    if backend is None:
        main_settings["EMAIL_BACKEND"] = CONSOLE_MAIL
    elif backend == SETTINGS_PAGE_MAIL:
        main_settings.setdefault("SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND", CONSOLE_MAIL)


SIGNED_COOKIE_SESSIONS = "django.contrib.sessions.backends.signed_cookies"

# Directory sign-in (directory/) is off unless the project turns it on: SUPERAPP_DIRECTORY_SIGN_IN in its settings, or
# the environment variable of that name ("true", "1", "yes" or "on"). Off, its admin, sidebar item and URLs are gone
# (directory/config.py sign_in_on), its backend asks no directory, and its middleware signs out every directory
# account at its next request (directory/live.py); a DirectoryConnection row keeps its data. The backend and the
# middleware stay installed either way: without them, a directory account's session would outlive the switch.
DIRECTORY_SIGN_IN = "SUPERAPP_DIRECTORY_SIGN_IN"
DIRECTORY_BACKEND = "superapp.apps.authentication.directory.backend.DirectoryBackend"
DIRECTORY_MIDDLEWARE = "superapp.apps.authentication.middleware.DirectoryCheckMiddleware"


def environment_flag(name, default=False):
    value = os.environ.get(name, "").strip().lower()
    return value in ("1", "true", "yes", "on") if value else default


# allauth's MFA_FORMS keys of the forms that take a passkey answer, and this app's form for each (forms.py).
PASSKEY_FORMS = {
    "add_webauthn": "AddPasskeyForm",
    "signup_webauthn": "SignupPasskeyForm",
    "authenticate_webauthn": "AuthenticatePasskeyForm",
    "reauthenticate_webauthn": "ReauthenticatePasskeyForm",
    "login_webauthn": "LoginPasskeyForm",
}


def extend_superapp_settings(main_settings):
    # allauth.usersessions stores the session key in a 40-character column. With signed cookie sessions the key is
    # the whole cookie (far longer), so tracking fails on every login; such sessions can't be listed or revoked
    # server-side either. The app is installed only for database/cache sessions.
    usersessions_enabled = (
        main_settings.get("SESSION_ENGINE", "django.contrib.sessions.backends.db") != SIGNED_COOKIE_SESSIONS
    )
    main_settings["INSTALLED_APPS"] = (
        [
            "superapp.apps.authentication",
        ]
        + main_settings["INSTALLED_APPS"]
        + [
            "guardian",
            "phonenumber_field",
            "django.contrib.humanize",
            "allauth",
            "allauth.account",
            "allauth.mfa",
        ]
        + (["allauth.usersessions"] if usersessions_enabled else [])
        + [
            "allauth.socialaccount",
            "allauth.socialaccount.providers.google",
            "widget_tweaks",
            "slippers",
            "turnstile",
        ]
    )
    # User mixes in GuardianUserMixin, so guardian must not patch the model (django-guardian 3 renamed the setting
    # and refuses to start while the old GUARDIAN_MONKEY_PATCH is defined).
    main_settings["GUARDIAN_MONKEY_PATCH_USER"] = False
    main_settings["AUTH_USER_MODEL"] = "authentication.User"
    main_settings.setdefault(DIRECTORY_SIGN_IN, environment_flag(DIRECTORY_SIGN_IN))
    main_settings["AUTHENTICATION_BACKENDS"] = [
        # First, so a failed sign-in's time is measured whole (directory/backend.py). Says nothing for local accounts
        # and while directory sign-in is off (SUPERAPP_DIRECTORY_SIGN_IN, or no DirectoryConnection enabled): no
        # directory is asked then. Installed either way, so the sessions it signed in stay readable to be ended.
        DIRECTORY_BACKEND,
        "superapp.apps.authentication.backend.EmailBackend",
        "django.contrib.auth.backends.ModelBackend",
        "guardian.backends.ObjectPermissionBackend",
        "allauth.account.auth_backends.AuthenticationBackend",
        # Object checks of scoped models (scoping.py); says nothing while SUPERAPP_SCOPE_MODEL is unset.
        "superapp.apps.authentication.scoping.ScopeBackend",
    ]
    main_settings["AUTH_PASSWORD_VALIDATORS"] = [
        {
            "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        },
        {
            "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        },
        {
            "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
        },
        {
            "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
        },
    ]
    main_settings["MIDDLEWARE"] += [
        "superapp.apps.authentication.middleware.TokenAuthenticationMiddleware",
        "allauth.account.middleware.AccountMiddleware",
        # Idle and absolute session timeouts (sessions.py).
        "superapp.apps.authentication.middleware.SessionLimitsMiddleware",
        # After AccountMiddleware and the messages middleware: holds a fresh sign-in on the second-factor setup.
        "superapp.apps.authentication.middleware.SecondFactorSetupMiddleware",
        # Asks the directory again about signed-in directory accounts (directory/live.py); idle for local accounts.
        # Also while directory sign-in is off: then it signs them out.
        DIRECTORY_MIDDLEWARE,
    ]
    # The directory service account's password, when it is kept out of the database (wins over the admin's value).
    main_settings.setdefault("SUPERAPP_DIRECTORY_BIND_PASSWORD", os.environ.get("SUPERAPP_DIRECTORY_BIND_PASSWORD", ""))
    main_settings.setdefault("SUPERAPP_DIRECTORY_ALLOW_PLAIN", False)
    # Define tabs for User model
    main_settings.setdefault("UNFOLD", {}).setdefault("TABS", []).append(
        {
            "models": [
                "authentication.user",
            ],
            # List of tab items
            "items": [
                {
                    # The list without a choice is the authenticated users (UserTypeFilter): no filter shown as applied.
                    "title": _("Authenticated users"),
                    "link": reverse_lazy("admin:authentication_user_changelist"),
                },
                {
                    "title": _("Anonymous users"),
                    "link": reverse_lazy_with_params(
                        "admin:authentication_user_changelist", params={"user_type": "anonymous"}
                    ),
                },
            ],
        }
    )

    # setdefault: this app's settings may run before admin-portal's (apps load alphabetically) or without it.
    main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).extend(
        [
            {
                "title": _("Users"),
                "icon": "person",
                "permission": lambda request: request.user.has_perm("authentication.view_user"),
                "items": [
                    {
                        "title": _("Users"),
                        "icon": "person",  # Icons from https://fonts.google.com/icons
                        # Authenticated users without ?user_type: a filter in the link showed as applied ("Clear").
                        "link": reverse_lazy("admin:authentication_user_changelist"),
                        "permission": lambda request: request.user.has_perm("authentication.view_user"),
                    },
                    {
                        "title": _("Groups"),
                        "icon": "group",  # Icons from https://fonts.google.com/icons
                        "link": reverse_lazy("admin:auth_group_changelist"),  # add url pattern here
                        "permission": lambda request: request.user.has_perm("auth.view_group"),
                    },
                    {
                        "title": _("Roles"),
                        "icon": "badge",
                        "link": reverse_lazy("admin:authentication_roles"),
                        # Only while the project declares roles (SUPERAPP_ROLES).
                        "permission": lambda request: bool(getattr(settings, "SUPERAPP_ROLES", None))
                        and request.user.has_perm("auth.view_group"),
                    },
                    {
                        "title": _("Directory sign-in"),
                        "icon": "lan",
                        "link": reverse_lazy("admin:authentication_directoryconnection_changelist"),
                        # Only while the project turns directory sign-in on (SUPERAPP_DIRECTORY_SIGN_IN).
                        "permission": lambda request: bool(getattr(settings, DIRECTORY_SIGN_IN, False))
                        and request.user.has_perm("authentication.view_directoryconnection"),
                    },
                ],
            }
        ]
    )
    # admin-portal sets LOGIN_URL too and runs first, so the project's choice comes from its own setting.
    main_settings["LOGIN_URL"] = main_settings.get("SUPERAPP_LOGIN_URL", "account_login")
    main_settings["ACCOUNT_USER_MODEL_USERNAME_FIELD"] = None  # the User model has no username field

    # Login and allauth options. Projects override any of them by defining the setting in their own
    # settings.py (before extend_superapp_settings runs) instead of editing this file.
    project_overridable_defaults = {
        # Closed sign-up and no staff status for self-registered users, see adapters.py.
        "ACCOUNT_ADAPTER": "superapp.apps.authentication.adapters.SuperAppAccountAdapter",
        "ALLAUTH_UI_THEME": "dark",
        "ACCOUNT_SIGNUP_FIELDS": ["email*", "password1*", "password2*"],
        "ACCOUNT_LOGIN_METHODS": {"email"},
        "ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION": True,
        "ACCOUNT_LOGIN_ON_PASSWORD_RESET": True,
        "ACCOUNT_EMAIL_VERIFICATION": "optional",
        "ACCOUNT_LOGIN_BY_CODE_ENABLED": True,
        "ACCOUNT_FORMS": {
            "request_login_code": "superapp.apps.authentication.forms.TurnstailRequestLoginCodeForm",
            "confirm_login_code": "superapp.apps.authentication.forms.TurnstailConfirmLoginCodeForm",
            "confirm_email_verification_code": (
                "superapp.apps.authentication.forms.TurnstailConfirmEmailVerificationCodeForm"
            ),
        },
        "ACCOUNT_SESSION_REMEMBER": True,
        # Adding, removing or making primary an email address, and connecting or disconnecting a social account,
        # ask for the password (or the second factor) again unless the session confirmed it in the last 5 minutes.
        "ACCOUNT_REAUTHENTICATION_REQUIRED": True,
        "SOCIALACCOUNT_ENABLED": True,
        "SOCIALACCOUNT_EMAIL_REQUIRED": False,
        "SOCIALACCOUNT_EMAIL_VERIFICATION": "optional",
        "SOCIALACCOUNT_AUTO_SIGNUP": True,
        "USERSESSIONS_TRACK_ACTIVITY": True,
        "PHONENUMBER_DEFAULT_REGION": "RO",
        "PHONENUMBER_DEFAULT_FORMAT": "NATIONAL",
        "PHONENUMBER_DB_FORMAT": "E164",
        # Second factor (allauth.mfa): authenticator app, passkeys and recovery codes. Staff must set one up at their
        # next sign-in (see second_factor.py).
        "MFA_ADAPTER": "superapp.apps.authentication.adapters.SuperAppMFAAdapter",
        "MFA_SUPPORTED_TYPES": ["totp", "webauthn", "recovery_codes"],
        "MFA_PASSKEY_LOGIN_ENABLED": False,
        # The second-factor step is refused while the account is locked (lockout.py).
        "MFA_FORMS": {"authenticate": "superapp.apps.authentication.forms.LockAwareAuthenticateForm"},
        # allauth refuses to add a second factor while the account has an unverified email address (an attacker
        # could sign up with someone else's address and lock the owner out). With sign-up closed, admins create the
        # accounts, and staff with an unverified address would never get past the forced setup.
        "MFA_ALLOW_UNVERIFIED_EMAIL": not main_settings.get("SUPERAPP_ACCOUNT_SIGNUP_OPEN", False),
    }
    for key, value in project_overridable_defaults.items():
        main_settings.setdefault(key, value)
    # Every form that takes a passkey answer reads it by its shape first (passkey_read.py) and counts failed tries
    # against the address's limit (passkey_tries.py). Added next to a project's own MFA_FORMS; a project's entry for
    # the same key wins (and should subclass forms.PasskeyAnswerForm, see checks.py).
    main_settings["MFA_FORMS"] = {
        **{key: f"superapp.apps.authentication.forms.{name}" for key, name in PASSKEY_FORMS.items()},
        **main_settings["MFA_FORMS"],
    }

    main_settings.setdefault(
        "SOCIALACCOUNT_PROVIDERS",
        {
            "google": {
                "FETCH_USERINFO": True,
                "SCOPE": [
                    # 'profile',
                    "email",
                ],
                "AUTH_PARAMS": {
                    "access_type": "online",
                },
                # 'OAUTH_PKCE_ENABLED': True,
                "EMAIL_AUTHENTICATION": True,
                "EMAIL_AUTHENTICATION_AUTO_CONNECT": True,
                "APP": {
                    "client_id": os.environ["AUTH_GOOGLE_ID"],
                    "secret": os.environ["AUTH_GOOGLE_SECRET"],
                    "key": "",
                    "settings": {
                        # You can fine tune these settings per app:
                        "scope": [
                            "profile",
                            "email",
                        ],
                        "auth_params": {
                            "access_type": "online",
                        },
                        "FETCH_USERINFO": True,
                        "OAUTH_PKCE_ENABLED": True,
                    },
                },
            }
            if "AUTH_GOOGLE_ID" in os.environ
            else {},
        },
    )
    if usersessions_enabled:
        main_settings["MIDDLEWARE"] += [
            "allauth.usersessions.middleware.UserSessionsMiddleware",
        ]
    configure_mail(main_settings)

    main_settings["TURNSTILE_SITEKEY"] = os.environ.get("TURNSTILE_SITEKEY")
    main_settings["TURNSTILE_SECRET"] = os.environ.get("TURNSTILE_SECRET")
    main_settings["TURNSTILE_DEFAULT_CONFIG"] = {
        # 'onload': 'name_of_js_function',
        # 'render': 'explicit',
        # 'theme': 'auto',  # do not use data- prefix
        # 'size': 'compact',  # do not use data- prefix
    }
