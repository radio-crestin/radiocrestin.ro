"""Partners' logins: one per agreement, made when the agreement is (or, for one made before, when it is invited),
in the "Parteneri" group (access.py). The user's request: "create users for the owners which are invited", "so the
station owner will be a link to a user".

- `invite` makes it, inactive and without a password, as soon as the agreement has an address nobody else signs in
  with; every request email (`agreements.mark_sent`) calls it again: it reuses the login and, while the link wasn't
  used, moves it to the agreement's current address. A partner that deleted its account gets a new one only once
  the team invites it again (terms.left_since_invited).
- The mailed link (/portal/acces/<code>/) sets its password once (`activate`), which activates it; after that the
  code signs nobody in, so a forwarded email can't take the account over. Its address counts as verified then: the
  link was mailed there.
- Where a login stands for staff (the owner's and the agreement's pages, the owners' list): staff.py `login_of`.
"""
import logging
import uuid

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import Agreement, StationOwner
from superapp.apps.radio_crestin.services import agreements

from .. import access
from ..models import PartnerAccount, TermsDecisionKind

logger = logging.getLogger(__name__)

# A random id per signed-in browser session, kept with each decision and answer (the session cookie itself is the
# session's whole content with signed cookie sessions: never stored).
SESSION_ID_KEY = 'partners_session_id'


class AccountRefused(Exception):
    """`code`: no_email (the agreement has no address), email_taken (another account has it), exists."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def portal_url(path: str = '') -> str:
    return settings.PARTNER_PORTAL_URL.rstrip('/') + path


def absolute(url_name: str, *args) -> str:
    """An admin page's whole address, for emails ("admin:partners_terms")."""
    return portal_url(reverse(url_name, args=args))


def account_of(user) -> PartnerAccount | None:
    if not getattr(user, 'is_authenticated', False):
        return None
    return (PartnerAccount.objects.select_related('agreement__owner', 'agreement__latest_answer', 'user')
            .filter(user=user).first())


def email_for(agreement: Agreement) -> str:
    return (agreements.recipient(agreement) or '').strip().lower()


def invited_q(prefix: str = '') -> Q:
    """On users (or `prefix`ed, e.g. 'user__'): a partner's login whose link wasn't used yet."""
    return Q(**{f'{prefix}partner_account__isnull': False,
                f'{prefix}password__startswith': UNUSABLE_PASSWORD_PREFIX})


def is_invited(user) -> bool:
    """Its password isn't set yet: the mailed link sets it."""
    return not user.has_usable_password()


def _taken(email: str, user=None) -> bool:
    others = get_user_model().objects.filter(email__iexact=email)
    return others.exclude(pk=user.pk).exists() if user is not None else others.exists()


def _account(agreement: Agreement) -> PartnerAccount | None:
    return PartnerAccount.objects.select_related('user').filter(agreement=agreement).first()


def invite(agreement: Agreement) -> PartnerAccount | None:
    """The agreement's login, made inactive and without a password the first time; None while it can't have one (no
    address, an address another account signs in with, or it left and wasn't invited again)."""
    from . import terms

    if terms.left_since_invited(agreement):
        return None
    account = _account(agreement)
    email = email_for(agreement)
    if account is not None:
        if is_invited(account.user) and email and account.user.email != email and not _taken(email, account.user):
            _move(account.user, email)
        return account
    if not email or _taken(email):
        return None
    User = get_user_model()
    try:
        with transaction.atomic():
            user = User(email=email, is_active=False, is_staff=True, is_superuser=False)
            user.set_unusable_password()
            user.save()
            EmailAddress.objects.create(user=user, email=email, primary=True, verified=False)
            account = PartnerAccount.objects.create(user=user, agreement=agreement)
            access.enroll(user)
    except IntegrityError:  # made meanwhile, or the address was taken meanwhile
        return _account(agreement)
    logger.info('Partner login %s made for agreement %s', user.pk, agreement.pk)
    return account


def _move(user, email: str):
    """An invited login follows the agreement's address (changed before the link was used)."""
    with transaction.atomic():
        EmailAddress.objects.filter(user=user).delete()
        user.email = email
        user.save(update_fields=['email'])
        EmailAddress.objects.create(user=user, email=email, primary=True, verified=False)


def refusal(agreement: Agreement) -> str:
    """Why the link can't set a password now ('' when it can): rejected or deleted (it left), exists (the password is
    set: sign in), no_email, email_taken."""
    from . import terms

    left = terms.left_since_invited(agreement)
    if left:
        return 'rejected' if left == TermsDecisionKind.REJECT else 'deleted'
    account = _account(agreement)
    if account is not None:
        return '' if is_invited(account.user) else 'exists'
    email = email_for(agreement)
    if not email:
        return 'no_email'
    return 'email_taken' if _taken(email) else ''


def link_email(agreement: Agreement) -> str:
    """The address the link's form shows: the login's, else the agreement's."""
    account = _account(agreement)
    return account.user.email if account is not None else email_for(agreement)


def activate(agreement: Agreement, password: str, email: str = '') -> PartnerAccount:
    """The link's form: sets the login's password (already checked by the form's validators) and activates it, with
    the address the partner typed (`email`, else the invited one): verified, since only the code, mailed to the
    owner, opens the form and it opens once; the owner's address (a producer's send_to) follows it."""
    code = refusal(agreement)
    if code:
        raise AccountRefused(code)
    account = invite(agreement)
    if account is None:
        raise AccountRefused(refusal(agreement) or 'no_email')
    User = get_user_model()
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=account.user_id)
        if not is_invited(user):  # set meanwhile (a second tab)
            raise AccountRefused('exists')
        email = (email or user.email).strip().lower()
        if email != user.email:
            if _taken(email, user):
                raise AccountRefused('email_taken')
            EmailAddress.objects.filter(user=user).delete()
            user.email = email
            _follow(agreement, email)
        user.set_password(password)
        user.is_active = True
        user.is_staff = True
        user.email_verified = timezone.now()
        user.save()
        EmailAddress.objects.update_or_create(user=user, email=user.email,
                                              defaults={'primary': True, 'verified': True})
    account.user = user
    logger.info('Partner login %s activated for agreement %s', user.pk, agreement.pk)
    return account


def _follow(agreement: Agreement, email: str):
    """Our emails go where the partner signs in now (no signal: the login isn't invited any more)."""
    if agreement.owner_id:
        StationOwner.objects.filter(pk=agreement.owner_id).update(email=email)
    else:
        Agreement.objects.filter(pk=agreement.pk).update(send_to=email)


def has_login(agreement: Agreement) -> bool:
    """It signs in: its login's password is set."""
    account = _account(agreement)
    return account is not None and not is_invited(account.user)


def session_id(request) -> str:
    """This browser session's id (made the first time)."""
    value = request.session.get(SESSION_ID_KEY)
    if not value:
        value = uuid.uuid4().hex
        request.session[SESSION_ID_KEY] = value
    return value


def mark_onboarded(account: PartnerAccount):
    if account.onboarded_at is None:
        account.onboarded_at = timezone.now()
        PartnerAccount.objects.filter(pk=account.pk, onboarded_at__isnull=True).update(onboarded_at=account.onboarded_at)
