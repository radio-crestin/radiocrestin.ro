def extend_superapp_settings(main_settings):
    # This app first: its templates override strawberry_django's (templates/strawberry_django/debug_toolbar.html).
    main_settings["INSTALLED_APPS"] += [
        "superapp.apps.graphql",
        "strawberry_django",
    ]
    main_settings['MIDDLEWARE'] += [
        'superapp.apps.graphql.middleware.GraphQlSuperuserApiAuthMiddleware',
    ]
    main_settings['DATA_UPLOAD_MAX_MEMORY_SIZE'] = 1024 * 1024 * 10  # 10MB
    # The view refuses larger queries itself (graphql_get_view.MAX_BODY_BYTES): let no more through before it.
    from .limits import MAX_BODY_BYTES
    for graphql_path in (r"/graphql", r"/v1/graphql"):
        _allow_api_bodies(main_settings, graphql_path, MAX_BODY_BYTES)

    # Replace Django's debug toolbar with Strawberry's version (only in DEBUG mode)
    debug = main_settings.get('DEBUG', False)
    main_settings['MIDDLEWARE'] = [
        middleware for middleware in main_settings['MIDDLEWARE']
        if middleware != 'debug_toolbar.middleware.DebugToolbarMiddleware'
    ]
    if debug:
        main_settings['MIDDLEWARE'] += [
            'strawberry_django.middlewares.debug_toolbar.DebugToolbarMiddleware',
        ]

    # Add connection abort handler middleware early in the chain
    main_settings['MIDDLEWARE'].insert(0, 'superapp.apps.graphql.middleware.ConnectionAbortMiddleware')

    # First in the list means its response phase runs last, which is the only
    # place the Vary headers added by Session/Locale middleware can be undone.
    main_settings['MIDDLEWARE'].insert(0, 'superapp.apps.graphql.middleware.PublicCacheHeadersMiddleware')



def _allow_api_bodies(main_settings, path, most):
    """API-key requests to /graphql have no session: admin_portal's body limits give such requests 64 KB, and a path
    in their "api" list its own limit. Added only where the installed admin_portal knows that list (and a project's
    own SUPERAPP_BODY_LIMITS dict keeps its other keys)."""
    try:
        from superapp.apps.admin_portal.middleware.body_limit import DEFAULTS  # noqa: PLC0415
    except ImportError:
        return
    if "api" not in DEFAULTS:
        return
    limits = main_settings.get("SUPERAPP_BODY_LIMITS")
    if limits is None or limits is True:
        limits = main_settings["SUPERAPP_BODY_LIMITS"] = {}
    if isinstance(limits, dict) and not any(entry[0] == path for entry in limits.get("api", ())):
        limits["api"] = [*limits.get("api", ()), (path, most)]
