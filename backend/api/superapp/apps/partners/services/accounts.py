"""Partners' logins: made from the agreement's mailed link, one per agreement, in the "Parteneri" group (access.py).

The link (/portal/acces/<code>/) makes the account only while there is none: once it exists the code signs
nobody in, so a forwarded email can't take the account over. The account's address is the agreement's (the
owner's email, or the producer's `send_to`) and counts as verified: the link was mailed there.
"""
import logging
import uuid

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import Agreement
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


def refusal(agreement: Agreement) -> str:
    """Why the link can't make an account now ('' when it can)."""
    from . import terms

    left = terms.left_since_invited(agreement)
    if left:
        return 'rejected' if left == TermsDecisionKind.REJECT else 'deleted'
    if PartnerAccount.objects.filter(agreement=agreement).exists():
        return 'exists'
    email = email_for(agreement)
    if not email:
        return 'no_email'
    if get_user_model().objects.filter(email__iexact=email).exists():
        return 'email_taken'
    return ''


def create(agreement: Agreement, password: str) -> PartnerAccount:
    """The agreement's login, with this password (already checked by the form's validators)."""
    code = refusal(agreement)
    if code:
        raise AccountRefused(code)
    email = email_for(agreement)
    User = get_user_model()
    try:
        with transaction.atomic():
            # Staff: partners sign in to the admin, where the guard keeps them on their pages (access.py).
            user = User(email=email, is_staff=True, is_superuser=False, email_verified=timezone.now())
            user.set_password(password)
            user.save()
            EmailAddress.objects.create(user=user, email=email, primary=True, verified=True)
            account = PartnerAccount.objects.create(user=user, agreement=agreement)
            access.enroll(user)
    except IntegrityError as error:  # made meanwhile (a second tab), or the address was taken meanwhile
        raise AccountRefused('exists' if PartnerAccount.objects.filter(agreement=agreement).exists()
                             else 'email_taken') from error
    logger.info('Partner account %s made for agreement %s', user.pk, agreement.pk)
    return account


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
