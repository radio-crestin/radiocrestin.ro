"""What staff see of a partner on the agreement's and the station owner's pages: its login, its onboarding and its
terms. Never anything the partner typed as a password; the decisions are the evidence."""
from django.urls import reverse
from django.utils.translation import gettext as _

from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import time_html

from ..models import PartnerAccount, TermsDecisionKind, TermsDecisionMethod
from . import onboarding, terms

STEP_NAMES = {onboarding.PASSWORD: 'Password', onboarding.OWNER: 'Owner', onboarding.REPRESENTATIVE: 'Representative',
              onboarding.TERMS: 'Terms'}


def account_of(agreement) -> PartnerAccount | None:
    if agreement is None:
        return None
    return PartnerAccount.objects.select_related('user').filter(agreement=agreement).first()


def account_rows(agreement) -> list[DetailRow]:
    """Its login (none, or since when and its last sign-in) and how far the onboarding got."""
    account = account_of(agreement)
    if account is None:
        return [DetailRow(_('Login'), _('None yet: made from the request email\'s link'))]
    steps = onboarding.progress(account)
    done = sum(1 for _name, finished in steps if finished)
    progress = _('Done') if done == len(steps) else _('%(done)d of %(total)d steps (next: %(next)s)') % {
        'done': done, 'total': len(steps),
        'next': _(STEP_NAMES[next(name for name, finished in steps if not finished)])}
    return [
        DetailRow(_('Login'), account.user.email, copy=True),
        DetailRow(_('Created'), time_html(account.created_at)),
        DetailRow(_('Last sign-in'), time_html(account.user.last_login) if account.user.last_login else _('Never')),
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
