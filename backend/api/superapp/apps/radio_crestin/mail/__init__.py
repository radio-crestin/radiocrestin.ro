"""Every email the backend sends goes through the daily limit (capped_backend.py)."""
import os

CAPPED_BACKEND = 'superapp.apps.radio_crestin.mail.capped_backend.CappedEmailBackend'
DEFAULT_DAILY_LIMIT = 200
DEFAULT_NOTIFICATION_LIMIT = 150


def cap_daily_mail(main_settings):
    """Wraps the configured EMAIL_BACKEND (the authentication app's: Resend's SMTP, a relay or the console) so at most
    EMAIL_DAILY_LIMIT emails go out a day, notifications only up to EMAIL_DAILY_NOTIFICATION_LIMIT. Call it after the
    apps' settings, in superapp/settings.py."""
    if main_settings.get('EMAIL_BACKEND') == CAPPED_BACKEND:
        return
    main_settings['CAPPED_EMAIL_BACKEND'] = main_settings.get(
        'EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
    main_settings['EMAIL_BACKEND'] = CAPPED_BACKEND
    main_settings.setdefault('EMAIL_DAILY_LIMIT', int(os.environ.get('EMAIL_DAILY_LIMIT', DEFAULT_DAILY_LIMIT)))
    main_settings.setdefault('EMAIL_DAILY_NOTIFICATION_LIMIT', int(os.environ.get(
        'EMAIL_DAILY_NOTIFICATION_LIMIT', DEFAULT_NOTIFICATION_LIMIT)))
