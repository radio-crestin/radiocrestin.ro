import os


def extend_superapp_settings(main_settings):
    main_settings['INSTALLED_APPS'] += ['superapp.apps.partners']
    middleware = main_settings['MIDDLEWARE']
    # Last: a partner signed in to the admin reaches only its own pages (middleware.py).
    guard = 'superapp.apps.partners.middleware.PartnerGuardMiddleware'
    if guard not in middleware:
        middleware.append(guard)

    # A partner's role in the account menu and under the site's name: not "Staff" (access.role_label).
    main_settings.setdefault('SUPERAPP_ROLE_LABEL', 'superapp.apps.partners.access.role_label')
    # A partner's login on the Users page names the station owner (or producer) it is (services/staff.py).
    main_settings.setdefault('SUPERAPP_USER_SECTIONS', []).append('superapp.apps.partners.services.staff.user_sections')

    # The partners' absolute links in emails: the admin's address (/portal/, and its /portal/acces/<code>/).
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
