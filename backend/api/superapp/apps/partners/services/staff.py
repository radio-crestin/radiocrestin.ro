"""What staff see of a partner on the agreement's and the station owner's pages, and in the owners' list: its login
(`login_of`: a link to the user's page and where it stands), its onboarding and its terms. Never anything the partner
typed as a password; the decisions are the evidence."""
from dataclasses import dataclass

from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.db.models import BooleanField, Exists, ExpressionWrapper, F, OuterRef, Q
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext as _

from superapp.apps.admin_portal.templatetags.ui import pill
from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import time_html

from ..models import PartnerAccount, TermsDecision, TermsDecisionKind, TermsDecisionMethod
from . import accounts, onboarding, terms

STEP_NAMES = {onboarding.PASSWORD: 'Password', onboarding.OWNER: 'Owner', onboarding.REPRESENTATIVE: 'Representative',
              onboarding.TERMS: 'Terms'}


def account_of(agreement) -> PartnerAccount | None:
    if agreement is None:
        return None
    return PartnerAccount.objects.select_related('user').filter(agreement=agreement).first()


ACTIVE, INVITED, NOT_INVITED, DEACTIVATED, DELETED, NONE = (
    'active', 'invited', 'not_invited', 'deactivated', 'deleted', 'none')
STATE_TONES = {ACTIVE: 'success', INVITED: 'info', NOT_INVITED: 'neutral', DEACTIVATED: 'warning',
               DELETED: 'neutral', NONE: 'neutral'}


@dataclass(frozen=True)
class Login:
    """Where an agreement's login stands: `state` (above), its words, and the user (None without one)."""

    state: str
    words: str
    user: object = None

    @property
    def tone(self) -> str:
        return STATE_TONES[self.state]

    @property
    def url(self) -> str:
        return user_url(self.user) if self.user is not None else ''


def user_url(user) -> str:
    return reverse('admin:authentication_user_change', args=(user.pk,))


def login_state(*, has_user: bool, invited: bool, active: bool, sent: bool, deleted: bool) -> str:
    if not has_user:
        return DELETED if deleted else NONE
    if invited:
        return INVITED if sent else NOT_INVITED
    return ACTIVE if active else DEACTIVATED


def state_words(state: str) -> str:
    return {ACTIVE: _('Active'), INVITED: _('Invited'), NOT_INVITED: _('Not invited yet'),
            DEACTIVATED: _('Deactivated'), DELETED: _('Account deleted'), NONE: _('No login')}[state]


def login_of(agreement) -> Login:
    """Its login: active (its password set), invited (the link not used yet; "not invited yet" before the first
    request email), deactivated by the team, deleted by the partner, or none (no address, or another account's)."""
    account = account_of(agreement)
    user = account.user if account is not None else None
    state = login_state(
        has_user=user is not None, invited=user is not None and accounts.is_invited(user),
        active=user is not None and user.is_active, sent=bool(agreement and agreement.sent_count),
        deleted=agreement is not None and terms.left_since_invited(agreement) == TermsDecisionKind.ACCOUNT_DELETED)
    return Login(state, state_words(state), user)


def login_annotations(agreement: str) -> dict:
    """For a list's login column (`login_cell`), one query: `agreement` is the path to the agreement ('agreement'
    from station owners, 'pk' on agreements)."""
    path = '' if agreement == 'pk' else f'{agreement}__'
    user = f'{path}partner_account__user'
    return {
        'login_user_id': F(f'{user}_id'),
        'login_invited': ExpressionWrapper(Q(**{f'{user}__password__startswith': UNUSABLE_PASSWORD_PREFIX}),
                                           output_field=BooleanField()),
        'login_active': F(f'{user}__is_active'),
        'login_sent': ExpressionWrapper(Q(**{f'{path}sent_count__gt': 0}), output_field=BooleanField()),
        'login_deleted': Exists(TermsDecision.objects.filter(agreement=OuterRef(agreement),
                                                             decision=TermsDecisionKind.ACCOUNT_DELETED)),
    }


def login_cell(obj) -> str:
    """The login's state as a pill, a link to the user's page when there is one (`login_annotations`)."""
    user_id = getattr(obj, 'login_user_id', None)
    state = login_state(has_user=user_id is not None, invited=bool(obj.login_invited), active=bool(obj.login_active),
                        sent=bool(obj.login_sent), deleted=bool(obj.login_deleted))
    badge = pill(STATE_TONES[state], state_words(state))
    if user_id is None:
        return badge
    return format_html('<a href="{}" title="{}">{}</a>', reverse('admin:authentication_user_change', args=(user_id,)),
                       _("Open the partner's login"), badge)


def _why_none(agreement) -> str:
    return (_('No address to send its link to') if not accounts.email_for(agreement)
            else _('Its address is another account\'s: change the address, then send the email again'))


def account_rows(agreement) -> list[DetailRow]:
    """Its login (a link to the user's page) and where it stands, its last sign-in and how far the first steps got."""
    login = login_of(agreement)
    if login.user is None:
        hint = (_('The partner deleted its account. Send the request email again to invite it back.')
                if login.state == DELETED else _why_none(agreement))
        return [DetailRow(_('Login'), login.words, hint=hint)]
    account = account_of(agreement)
    steps = onboarding.progress(account)
    done = sum(1 for _name, finished in steps if finished)
    progress = _('Done') if done == len(steps) else _('%(done)d of %(total)d steps (next: %(next)s)') % {
        'done': done, 'total': len(steps),
        'next': _(STEP_NAMES[next(name for name, finished in steps if not finished)])}
    return [
        DetailRow(_('Login'), login.user.email, href=login.url, icon='user'),
        DetailRow(_('State'), pill(login.tone, login.words)),
        DetailRow(_('Last sign-in'), time_html(login.user.last_login) if login.user.last_login
                  else _('Never signed in')),
        DetailRow(_('Made'), time_html(account.created_at)),
        DetailRow(_('Onboarding'), progress),
    ]


def terms_rows(agreement) -> list[DetailRow]:
    """The terms that stand for it, and a newer version waiting for its decision."""
    if agreement is None:
        return []
    latest = terms.latest_decision(agreement)
    if latest is None:
        return [DetailRow(_('Terms'), _('Not accepted yet'))]
    how = _('tacitly') if latest.method == TermsDecisionMethod.TACIT else _('explicitly')
    verb = _('Accepted') if latest.decision == TermsDecisionKind.ACCEPT else _('Rejected')
    rows = [DetailRow(_('Terms'), f'{verb} {latest.terms_version.version} ({how})',
                      href=reverse('admin:partners_termsdecision_change', args=(latest.pk,))),
            DetailRow(_('Decided'), time_html(latest.created_at))]
    pending = terms.pending(agreement)
    if pending is not None:
        rows.append(DetailRow(_('Waiting for'), _('%(version)s, applies %(day)s') % {
            'version': pending.version, 'day': f'{pending.effective_at:%-d %b %Y}'}))
    return rows


def decisions_url(agreement) -> str:
    return reverse('admin:partners_termsdecision_changelist') + f'?agreement__id__exact={agreement.pk}'


def user_sections(request, user) -> list:
    """The Users page of a partner's login (SUPERAPP_USER_SECTIONS): "Partner", the station owner or producer it is
    (a link to its page, for staff who may see it), its agreement and where the login stands."""
    from superapp.apps.admin_portal.ui.record import DetailSection

    account = PartnerAccount.objects.select_related('agreement__owner').filter(user_id=getattr(user, 'pk', None)).first()
    if account is None:
        return []
    agreement = account.agreement
    rows = []
    if agreement.owner_id is not None:
        owner_url = (reverse('admin:radio_crestin_stationowner_change', args=(agreement.owner_id,))
                     if request.user.has_perm('radio_crestin.view_stationowner') else '')
        rows.append(DetailRow(_('Station owner'), agreement.owner.name, href=owner_url))
    agreement_url = (reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,))
                     if request.user.has_perm('radio_crestin.view_agreement') else '')
    rows.append(DetailRow(_('Agreement'), agreement.get_status_display(), href=agreement_url))
    login = login_of(agreement)
    rows.append(DetailRow(_('Partner login'), pill(login.tone, login.words)))
    return [DetailSection(str(_('Partner')), rows)]

