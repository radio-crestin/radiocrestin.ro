import os


def extend_superapp_settings(main_settings):
    main_settings['INSTALLED_APPS'] += ['superapp.apps.partners']
    # Right after Django's LocaleMiddleware: the portal's pages are in Romanian (middleware.py).
    middleware = main_settings['MIDDLEWARE']
    portal_language = 'superapp.apps.partners.middleware.PortalLanguageMiddleware'
    if portal_language not in middleware:
        locale = 'django.middleware.locale.LocaleMiddleware'
        middleware.insert(middleware.index(locale) + 1 if locale in middleware else len(middleware), portal_language)
    # Last: a partner signed in to the admin reaches only its own pages (middleware.py).
    guard = 'superapp.apps.partners.middleware.PartnerGuardMiddleware'
    if guard not in middleware:
        middleware.append(guard)

    # The partners' absolute links in emails: the admin's address (/portal/, and /parteneri/acces/<code>/).
    main_settings.setdefault(
        'PARTNER_PORTAL_URL', os.environ.get('PARTNER_PORTAL_URL', 'https://admin.radiocrestin.ro').rstrip('/'))

    if os.getenv('SETUP_SCHEDULED_TASKS', 'true').lower() == 'true':
        from celery.schedules import crontab

        main_settings.setdefault('CELERY_BEAT_SCHEDULE', {}).update({
            # New terms: the reminder 7 days before they apply, then the tacit acceptance once they do.
            'partners-terms-daily': {
                'task': 'superapp.apps.partners.tasks.terms.run_terms_schedule',
                'schedule': crontab(hour=9, minute=0),  # 09:00 UTC: 11:00 in Romania (12:00 in summer)
            },
        })
