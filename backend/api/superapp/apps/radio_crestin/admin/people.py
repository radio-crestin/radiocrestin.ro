"""Users, the one place for people in the admin.

- A person's page shows, after their details and groups, their invitations, email addresses, second factors and
  external accounts (tables that open those lists, which have left the sidebar); a partner's owner and login are the
  partners app's section (SUPERAPP_USER_SECTIONS).
- The list tells the team from the partners: an "Access" badge (Administrator, Staff, Partner, Producer, and an
  invited partner or producer whose link wasn't used yet) and the views Staff, Partners and Invited.
- "Invite to the team" (on Users and on Invitations) makes a team member's account without a password and mails
  the invitation with which they choose it; "Send invitation" on a person's page mails a new one. Both count in the
  day's emails (mail/capped_backend.py) and say so when the day's emails are used up.

The authentication app, a shared superapp-labs copy, registers its admins for these lists; ours replace them, so its
code stays as upstream ships it.
"""
import logging

from django import forms
from django.apps import apps
from django.contrib import messages
from django.contrib.admin.utils import unquote
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy
from unfold.decorators import display
from unfold.widgets import (
    UnfoldAdminCheckboxSelectMultipleWidget,
    UnfoldAdminEmailInputWidget,
    UnfoldAdminTextInputWidget,
)

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.containers import go
from superapp.apps.admin_portal.ui.pages import Action, QuickFilter
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.authentication import invites, privileged, roles, step_up
from superapp.apps.authentication.admin import InviteAdmin as SharedInviteAdmin
from superapp.apps.authentication.admin import UserAdmin as SharedUserAdmin
from superapp.apps.authentication.models import Invite
from superapp.apps.partners.services import accounts as partner_accounts

from ..mail import capped_backend
from ..models import AgreementKind

logger = logging.getLogger(__name__)
User = get_user_model()

# Users and Invitations, as tabs of one section (the sidebar's Users opens it).
PEOPLE_SECTION = (_('Users'), ('authentication.user', 'authentication.invite'))

PARTNER_GROUP = 'Parteneri'  # partners.access: given with a partner's login, never by hand


def _invited():
    """A team member's invitation still waiting, or a partner's login whose mailed link wasn't used yet (not one
    whose request email hasn't left yet)."""
    return (Q(Exists(Invite.objects.pending().filter(user_id=OuterRef('pk'))))
            | (partner_accounts.invited_q() & Q(partner_account__agreement__sent_count__gt=0)))


ACCESS_VIEWS = (
    QuickFilter('staff', _('Staff'), q=Q(is_superuser=True) | Q(is_staff=True, partner_account__isnull=True)),
    QuickFilter('partners', _('Partners'), q=Q(partner_account__isnull=False, is_superuser=False)),
    QuickFilter('invited', pgettext_lazy('people', 'Invited'), q=_invited),
)

INVITATION_VIEWS = (
    # As Invite.objects.pending(), whose time moves.
    QuickFilter('pending', _('Pending'),
                q=lambda: Q(used_at__isnull=True, cancelled_at__isnull=True, expires_at__gt=timezone.now())),
    QuickFilter('used', pgettext_lazy('invitations', 'Used'), q=Q(used_at__isnull=False)),
)

ACCESS_TONES = {'admin': 'warning', 'staff': 'info', 'partner': 'success', 'producer': 'success',
                'partner_invited': '', 'producer_invited': '', 'partner_new': '', 'producer_new': '', 'none': ''}


def access(user) -> tuple[str, str]:
    """What the account may open in the admin, as (key, words): a superuser, the team, a partner (a station
    owner's login) or a producer (a music producer's), or nothing (a listener's or a closed account). Every agreement
    with an address has its login, inactive until its mailed link is used (partners/services/accounts.py): before
    the request email leaves it is "not invited yet", then "invited", as the owner's page says."""
    if user.is_superuser:
        return 'admin', _('Administrator')
    account = _partner_account(user)
    if account is not None:
        kind = 'producer' if account.agreement.kind == AgreementKind.PRODUCER else 'partner'
        if not partner_accounts.is_invited(user):
            return kind, PARTNER_WORDS[kind]
        state = f'{kind}_invited' if account.agreement.sent_count else f'{kind}_new'
        return state, PARTNER_WORDS[state]
    if user.is_staff:
        return 'staff', _('Staff')
    return 'none', _('No access')


PARTNER_WORDS = {
    'partner': _('Partner'), 'producer': _('Producer'),
    'partner_invited': _('Invited partner'), 'producer_invited': _('Invited producer'),
    'partner_new': _('Partner, not invited yet'), 'producer_new': _('Producer, not invited yet'),
}


def _partner_account(user):
    try:
        return user.partner_account
    except User.partner_account.RelatedObjectDoesNotExist:
        return None


def _change_url(model_name: str, pk) -> str:
    return reverse(f'admin:{model_name}_change', args=(pk,))


class InviteForm(forms.Form):
    """A new team member: their account, without a password, and the invitation that lets them choose one."""

    email = forms.EmailField(label=_('Email'), widget=UnfoldAdminEmailInputWidget)
    first_name = forms.CharField(label=_('First name'), required=False, widget=UnfoldAdminTextInputWidget)
    last_name = forms.CharField(label=_('Last name'), required=False, widget=UnfoldAdminTextInputWidget)
    groups = forms.ModelMultipleChoiceField(
        label=_('Groups'), required=False, queryset=Group.objects.none(),
        widget=UnfoldAdminCheckboxSelectMultipleWidget,
        help_text=_('What they may do in the admin. You can change it later on their page.'),
    )

    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        groups = Group.objects.exclude(name=PARTNER_GROUP).exclude(pk__in=roles.group_ids()).order_by('name')
        if groups.exists():
            self.fields['groups'].queryset = groups
        else:  # nothing to choose: no empty field
            del self.fields['groups']

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data['email']).strip()
        existing = User.objects.filter(email__iexact=email).first()
        if existing is not None:
            raise ValidationError(format_html(
                str(_('{} already has an account: open it and use "Send invitation" there.')),
                format_html('<a href="{}">{}</a>', _change_url('authentication_user', existing.pk), email)))
        return email

    def clean(self):
        cleaned = super().clean()
        if not capped_backend.has_room():
            raise ValidationError(_("Today's emails are used up (%(limit)d a day): the invitation can't leave before "
                                    "midnight.") % {'limit': capped_backend.limit()})
        return cleaned

    def save(self):
        data = self.cleaned_data
        try:
            # The account exists only if its invitation left: a failed email leaves nothing behind.
            with transaction.atomic():
                user = User.objects.create_user(email=data['email'])
                user.first_name, user.last_name, user.is_staff = data['first_name'], data['last_name'], True
                user.save(update_fields=['first_name', 'last_name', 'is_staff'])
                user.groups.set(data.get('groups', ()))
                invite = invites.issue(user, request=self.request, created_by=self.request.user)
        except Exception as error:  # the email could not be sent (no mail server, refused, ...)
            logger.exception('Invitation to a new team member failed')
            raise ValidationError(_('The invitation email could not be sent (%(error)s); no account was made.')
                                  % {'error': type(error).__name__}) from error
        logger.info('Team member user=%s invited by user=%s', user.pk, self.request.user.pk)
        return invite


class PeopleUserAdmin(SharedUserAdmin):
    ui_section = PEOPLE_SECTION
    ui_quick_filters = ACCESS_VIEWS
    ui_status_column = 'display_access'
    list_display = ['display_header', 'display_access', 'is_active', 'display_created']
    # A person's sign-in records, as tables on their page (each opens its list, filtered to them); none is added here.
    ui_related = (
        ('invites', {'title': _('Invitations'), 'add': False,
                     'columns': ('display_state', 'created_at', 'expires_at', 'created_by')}),
        ('emailaddress_set', {'title': _('Email addresses'), 'add': False,
                              'columns': ('email', 'primary', 'verified')}),
        ('authenticator_set', {'title': _('Second factors'), 'add': False,
                               'columns': ('type', 'created_at', 'last_used_at')}),
        ('socialaccount_set', {'title': _('External accounts'), 'add': False, 'columns': ('provider', 'uid')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('partner_account__agreement__owner')

    @display(description=_('Access'), label=ACCESS_TONES)
    def display_access(self, instance):
        return access(instance)

    def get_ui_actions(self, request):
        found = list(super().get_ui_actions(request))
        invite_admin = self.admin_site._registry.get(Invite)
        if invite_admin is not None and invite_admin.has_add_permission(request):
            found.append(Action(_('Invite to the team'), href=reverse('admin:authentication_invite_add'),
                                icon='send', attrs=invite_admin.ui_add_attrs()))
        return found

    # A partner's owner and login are its "Partner" section, the partners app's (SUPERAPP_USER_SECTIONS).
    def get_ui_detail_badges(self, request, obj):
        key, words = access(obj)
        badges = [(ACCESS_TONES[key] or 'neutral', words)]
        if key.endswith('_invited') or invites.pending_invite(obj) is not None:
            badges.append(('warn', _('Invitation pending')))
        elif not obj.is_active and not key.endswith('_new'):
            badges.append(('bad', _('Inactive')))
        return badges

    # Sending an invitation from a person's page ---------------------------------------------------

    def _invite_refusal(self, request, user):
        """Why no invitation can go to this account now, or None."""
        if not user.is_active or not user.email or user.is_directory_account:
            return _('No invitation for inactive accounts, accounts without an email address or directory accounts.')
        return privileged.refusal(request.user, user, privileged.INVITE)

    def get_object_actions(self, request, obj):
        found = list(super().get_object_actions(request, obj))
        if obj is None or not self.has_change_permission(request, obj):
            return found
        pending = invites.pending_invite(obj) is not None
        # A header button for a team member who has no password yet; otherwise (a partner signs in with its access
        # link, someone who chose a password) under "More actions".
        waiting = not obj.has_usable_password() and _partner_account(obj) is None
        send = ObjectAction(
            _('Send the invitation again') if pending else _('Send invitation'),
            reverse('admin:authentication_user_send_invitation', args=(obj.pk,)), icon='send', container='post',
            group=None if waiting else _('Sign-in'), disabled_reason=self._invite_refusal(request, obj),
            description=_('An email with a link to choose their password, valid %(days)s days.')
            % {'days': f'{invites.invite_days():g}'})
        return [*found, send] if send.group else [send, *found]

    def get_urls(self):
        return [
            path('<path:object_id>/send-invitation/', self.admin_site.admin_view(self.send_invitation_view),
                 name='authentication_user_send_invitation'),
            *super().get_urls(),
        ]

    def send_invitation_view(self, request, object_id):
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        user = self.get_object(request, unquote(object_id))
        if user is None or not self.has_change_permission(request, user):
            raise PermissionDenied
        page = _change_url('authentication_user', user.pk)
        if confirm := step_up.require(request, next_url=page):
            return confirm
        refusal = self._invite_refusal(request, user)
        if refusal is None and not capped_backend.has_room():
            refusal = _("Today's emails are used up (%(limit)d a day): the invitation can't leave before "
                        "midnight.") % {'limit': capped_backend.limit()}
        if refusal:
            self.message_user(request, refusal, messages.ERROR)
            return HttpResponseRedirect(page)
        try:
            invites.issue(user, request=request, created_by=request.user)
        except Exception as error:  # the email could not be sent
            logger.exception('Invitation to user=%s failed', user.pk)
            self.message_user(request, _('The invitation email could not be sent (%(error)s).')
                              % {'error': type(error).__name__}, messages.ERROR)
        else:
            self.message_user(request, _('Invitation sent to %(email)s.') % {'email': user.email})
        return HttpResponseRedirect(page)


class PeopleInviteAdmin(SharedInviteAdmin):
    ui_section = PEOPLE_SECTION
    ui_quick_filters = INVITATION_VIEWS
    ui_add_form = InviteForm
    ui_add_dialog = True
    ui_add_container = 'dialog'
    ui_add_label = _('Invite to the team')
    ui_add_summary = _('They get an email with a link to choose their password; then their account opens the admin.')
    ui_empty_text = _('Invitations sent from "Invite to the team" or from a person\'s page show here.')

    def has_add_permission(self, request):
        # A team member is a staff account, which only superusers invite (authentication/privileged.py).
        return request.user.is_superuser and request.user.has_perm('authentication.add_user')

    def add_view(self, request, form_url='', extra_context=None):
        if self.has_add_permission(request):
            if confirm := step_up.require(request, next_url=reverse('admin:authentication_invite_add')):
                return go(confirm['Location']) if request.headers.get('HX-Request') else confirm
        return super().add_view(request, form_url, extra_context)

    def get_ui_add_next(self, request, obj):
        return _change_url('authentication_user', obj.user_id)

    def get_ui_add_message(self, request, obj):
        return _('Invitation sent to %(email)s.') % {'email': obj.email}


def _replace(model, admin_class):
    superapp_admin_site.unregister(model)
    superapp_admin_site.register(model, admin_class)


_replace(User, PeopleUserAdmin)
_replace(Invite, PeopleInviteAdmin)

# Signing in with an external account: its providers (System › External sign-in), with the accounts and tokens they
# made as the section's other tabs. allauth's admins, which the authentication app registers.
EXTERNAL_SIGN_IN = (_('External sign-in'),
                    ('socialaccount.socialapp', 'socialaccount.socialaccount', 'socialaccount.socialtoken'))
for _label in EXTERNAL_SIGN_IN[1]:
    try:
        _registered = superapp_admin_site._registry.get(apps.get_model(_label))
    except LookupError:
        continue
    if _registered is not None:
        _registered.ui_section = EXTERNAL_SIGN_IN
