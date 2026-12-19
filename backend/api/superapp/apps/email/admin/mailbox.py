from django import forms
from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.widgets import PasswordToggleWidget
from superapp.apps.email.models import Mailbox


class MailboxForm(forms.ModelForm):
    class Meta:
        model = Mailbox
        fields = '__all__'
        widgets = {
            'smtp_password': PasswordToggleWidget(),
            'imap_password': PasswordToggleWidget(),
        }


@admin.register(Mailbox, site=superapp_admin_site)
class MailboxAdmin(SuperAppModelAdmin):
    form = MailboxForm
    list_display = ['email', 'name', 'sending', 'receiving', 'is_default', 'is_active', 'last_synced_at']
    list_filter = ['is_active', 'sending', 'receiving']
    search_fields = ['email', 'name']
    readonly_fields = ['created_at', 'updated_at', 'last_synced_at']
    fieldsets = (
        (None, {'fields': ('email', 'name', 'is_active', 'is_default')}),
        (_('Connectors'), {
            'fields': ('sending', 'receiving', 'forward_to', 'telnyx_inbox_id'),
            'description': _('Telnyx uses TELNYX_API_KEY; its webhook (/email/webhooks/telnyx/) is checked with '
                             'TELNYX_PUBLIC_KEY. SMTP and IMAP use the settings below.'),
        }),
        (_('SMTP'), {'fields': ('smtp_connection_type', 'smtp_server', 'smtp_port', 'smtp_username', 'smtp_password'),
                     'classes': ('collapse',)}),
        (_('IMAP'), {'fields': ('imap_connection_type', 'imap_server', 'imap_port', 'imap_username', 'imap_password'),
                     'classes': ('collapse',)}),
        (_('Timestamps'), {'fields': ('last_synced_at', 'created_at', 'updated_at')}),
    )
