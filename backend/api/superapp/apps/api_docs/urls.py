from django.urls import path


def extend_superapp_admin_urlpatterns(main_admin_urlpatterns):
    from superapp.apps.admin_portal.sites import superapp_admin_site

    from .views import api_docs_document_view, api_docs_page_view

    main_admin_urlpatterns += [
        path("api-docs/", api_docs_page_view(superapp_admin_site), name="api_docs"),
        path(
            "api-docs/documents/<slug:slug>/",
            api_docs_document_view(superapp_admin_site),
            name="api_docs_document",
        ),
    ]
