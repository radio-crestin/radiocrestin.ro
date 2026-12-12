"""A review's page, staff's (admin/reviews.py) and its station owner's (partners admin/partner_reviews.py), drawn as
one conversation.

- The card (templates/admin/radio_crestin/reviews/review_card.html): who wrote it (the name the website shows, never
  an address) and when, the station and the song it is about, the stars, then the message as the page's main text;
  under it, in a band of its own, the station's reply (`reply_template`: the owner's, with its reply box, or staff's,
  read only).
- The rail beside it (review_rail.html): the newer and the older review (the list's order, newest first; the owner's
  next unopened one first), the station's average rating and its number of reviews (a link to them), and, on staff's
  page only (the user's choice), how many other reviews the same listener wrote (its app login, else its device:
  counted, never shown).

Styles: static/radio_crestin/admin/review_page.css (`CSS`, each admin's Media). Each admin passes its own reviews (the owner's: its stations'
public ones) and its own links."""
from django.db.models import Avg, Count, Q, QuerySet
from django.template.loader import render_to_string
from django.utils.http import urlencode
from django.utils.translation import gettext as _

MAX_STARS = 5
CSS = 'radio_crestin/admin/review_page.css'
CARD_TEMPLATE = 'admin/radio_crestin/reviews/review_card.html'
RAIL_TEMPLATE = 'admin/radio_crestin/reviews/review_rail.html'
LIST_FILTERS = '_changelist_filters'


def reviewer_name(review) -> str:
    """The listener's name as the website shows it: the app user's first name, else "Anonymous listener" (never an
    address)."""
    first_name = (getattr(review.user, 'first_name', '') or '').strip() if review.user_id else ''
    return first_name or _('Anonymous listener')


def card_html(request, review, reply_template: str, reply_context: dict) -> str:
    name = reviewer_name(review)
    stars = max(0, min(review.stars or 0, MAX_STARS))
    return render_to_string(CARD_TEMPLATE, {
        **reply_context,
        'review': review,
        'reviewer': name,
        'reviewer_initial': name[:1].upper(),
        'stars_on': '★' * stars,
        'stars_off': '★' * (MAX_STARS - stars),
        'stars_label': _('%(stars)s of %(max)s') % {'stars': stars, 'max': MAX_STARS},
        'reply_template': reply_template,
    }, request=request)


def rail_html(request, **context) -> str:
    return render_to_string(RAIL_TEMPLATE, context, request=request)


# ---------------------------------------------------------------------------------------------- what the rail counts

def neighbours(reviews: QuerySet, review) -> tuple:
    """The review just newer and just older than this one, in the lists' order (newest first): (newer, older), None
    at either end."""
    at, pk = review.created_at, review.pk
    newer = reviews.filter(Q(created_at__gt=at) | Q(created_at=at, pk__gt=pk)).order_by('created_at', 'pk')
    older = reviews.filter(Q(created_at__lt=at) | Q(created_at=at, pk__lt=pk)).order_by('-created_at', '-pk')
    return newer.only('pk').first(), older.only('pk').first()


def station_numbers(reviews: QuerySet, station) -> dict:
    """The station's public reviews: how many, and their average stars (None without any)."""
    return reviews.filter(station=station, verified=True).aggregate(count=Count('pk'), average=Avg('stars'))


def same_listener(review) -> Q | None:
    """The reviews written by the same listener: its app login, or the device it wrote from; None when neither is
    known."""
    found = Q()
    if review.user_id:
        found |= Q(user_id=review.user_id)
    if review.user_identifier:
        found |= Q(user_identifier=review.user_identifier)
    return found or None


def listener_count(reviews: QuerySet, review) -> int | None:
    """How many other reviews the same listener wrote among `reviews`; None when the listener can't be known."""
    same = same_listener(review)
    return None if same is None else reviews.filter(same).exclude(pk=review.pk).count()


# ------------------------------------------------------------------------------------------- links that keep the list

def list_filters(request) -> str:
    """The list's filters the page was opened with (Django's `_changelist_filters`), as a query string."""
    return request.GET.get(LIST_FILTERS, '')


def keeping_list(url: str, request) -> str:
    """Another review's page, keeping the list the person came from (its breadcrumb goes back to it)."""
    filters = list_filters(request)
    return f'{url}?{urlencode({LIST_FILTERS: filters})}' if filters else url


def back_to_list(changelist_url: str, request) -> str:
    filters = list_filters(request)
    return f'{changelist_url}?{filters}' if filters else changelist_url
