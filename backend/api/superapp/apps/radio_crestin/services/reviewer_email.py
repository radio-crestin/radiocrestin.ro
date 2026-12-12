"""The reviewer's optional address: the one-click link in the reply email that takes it off the review ("not me /
stop"). Anyone can type any address on a review, so every email to it carries this link.

The link's token is signed and names the review and a fingerprint of its address (never the address: the token's
content is readable), so it stops working once the address changes or is removed."""
import hashlib
import os

from django.core import signing
from django.urls import reverse

from ..models import Reviews

SALT = 'radio_crestin.reviewer-email.stop'
# The page lives under /api/: the public address (api.radiocrestin.ro) routes only /api, /graphql and /health.
PUBLIC_API_URL_ENV = 'PUBLIC_API_URL'
DEFAULT_PUBLIC_API_URL = 'https://api.radiocrestin.ro'


def _fingerprint(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:16]


def stop_token(review: Reviews) -> str:
    return signing.dumps([review.pk, _fingerprint(review.email)], salt=SALT, compress=True)


def stop_url(review: Reviews) -> str:
    base = os.environ.get(PUBLIC_API_URL_ENV, DEFAULT_PUBLIC_API_URL).rstrip('/')
    return base + reverse('api_v1_review_email_stop', args=(stop_token(review),))


def review_for(token: str) -> Reviews | None:
    """The review whose address the token names, while it still has that address."""
    try:
        review_id, fingerprint = signing.loads(token, salt=SALT)
    except (signing.BadSignature, TypeError, ValueError):
        return None
    review = Reviews.objects.select_related('station').filter(pk=review_id).first()
    if review is None or not review.email or _fingerprint(review.email) != fingerprint:
        return None
    return review


def forget(review: Reviews) -> None:
    """The address is gone from the review: no email about it any more."""
    review.email = ''
    review.save(update_fields=['email'])
