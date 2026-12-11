"""A station's public reply to a review: its owner writes, edits or deletes it in the partner portal (partners app),
staff hide it or show it again in the admin. While hidden, the API serves none (`Reviews.public_reply`).

Each change saves only the reply's fields, so the review's own `updated_at` (public: when the listener last edited
it) stays. The save sends post_save, which moves the admin Overview's reviews version; the public GET
/api/v1/reviews needs nothing more: it answers per 10-second timestamp window (Redis 10 s, then a new URL), so a
change shows within 10 seconds, as a listener's new review does."""
from django.utils import timezone

from ..models import Reviews
from ..models.reviews import MAX_STATION_REPLY_LENGTH

REPLY_FIELDS = ['station_reply', 'station_reply_at', 'station_reply_by']


class ReplyRefused(ValueError):
    """`code`: empty, too_long, hidden (staff hid it: only staff can show it again)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def clean_text(text: str) -> str:
    """The reply as it is kept: trimmed, Windows line ends made plain."""
    return (text or '').replace('\r\n', '\n').strip()


def upsert(review: Reviews, text: str, by) -> bool:
    """Write or edit the reply (by the owner's login `by`); False when the text didn't change."""
    text = clean_text(text)
    if not text:
        raise ReplyRefused('empty')
    if len(text) > MAX_STATION_REPLY_LENGTH:
        raise ReplyRefused('too_long')
    if review.station_reply_hidden_at:
        raise ReplyRefused('hidden')
    if text == review.station_reply:
        return False
    review.station_reply = text
    review.station_reply_at = timezone.now()
    review.station_reply_by = by
    review.save(update_fields=REPLY_FIELDS)
    return True


def delete(review: Reviews) -> bool:
    """Take the reply away; False when there was none. A hidden one stays until staff show it again."""
    if not review.station_reply:
        return False
    if review.station_reply_hidden_at:
        raise ReplyRefused('hidden')
    review.station_reply = ''
    review.station_reply_at = None
    review.station_reply_by = None
    review.save(update_fields=REPLY_FIELDS)
    return True


def hide(review: Reviews) -> bool:
    """Staff: the reply stays stored, the API and the apps stop showing it."""
    if not review.station_reply or review.station_reply_hidden_at:
        return False
    review.station_reply_hidden_at = timezone.now()
    review.save(update_fields=['station_reply_hidden_at'])
    return True


def show(review: Reviews) -> bool:
    """Staff: a hidden reply shows again (nobody is emailed)."""
    if not review.station_reply_hidden_at:
        return False
    review.station_reply_hidden_at = None
    review.save(update_fields=['station_reply_hidden_at'])
    return True
