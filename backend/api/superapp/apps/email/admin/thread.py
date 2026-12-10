from django.contrib import admin
from django.urls import path

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.email.models import Thread
from superapp.apps.email.services import folders
from superapp.apps.email.views import inbox


def unread_badge(request):
    """Sidebar badge: conversations in the Inbox with unread mail. Unfold reads a badge twice a page (a lazy value,
    evaluated each time): it is counted once per request."""
    counted = getattr(request, '_unread_mail_badge', None)
    if counted is None:
        counted = str(folders.unread_count())
        if request is not None:
            request._unread_mail_badge = counted
    return counted


@admin.register(Thread, site=superapp_admin_site)
class InboxAdmin(SuperAppModelAdmin):
    """The inbox: the changelist shows folders, a change page shows the conversation (views/inbox)."""

    search_fields = ['subject']

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path('compose/', view(lambda request: inbox.compose_view(request, self)), name='email_thread_compose'),
            path('compose/<uuid:draft_id>/', view(lambda request, draft_id: inbox.compose_view(request, self, draft_id)),
                 name='email_thread_compose_draft'),
            path('attachment/<uuid:pk>/', view(lambda request, pk: inbox.attachment(request, self, pk)),
                 name='email_attachment'),
            path('<uuid:pk>/status/', view(lambda request, pk: inbox.thread_status(request, self, pk)),
                 name='email_thread_status'),
            *super().get_urls(),
        ]

    def changelist_view(self, request, extra_context=None):
        return inbox.thread_list(request, self)

    def change_view(self, request, object_id, form_url='', extra_context=None):
        return inbox.thread_detail(request, self, object_id)
