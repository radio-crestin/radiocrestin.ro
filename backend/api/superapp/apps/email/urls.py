from django.urls import path


def extend_superapp_urlpatterns(main_urlpatterns):
    """The Telnyx webhook; the inbox itself lives in the admin."""
    from superapp.apps.email.views.telnyx_webhook import telnyx_webhook

    main_urlpatterns.append(path('email/webhooks/telnyx/', telnyx_webhook, name='email_telnyx_webhook'))
