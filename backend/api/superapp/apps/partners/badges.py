"""Counts on the partners' sidebar entries (radio_crestin/sidebar.py PARTNER_PAGES): each a callable(request) that
admin_portal's sidebar runs on every admin page the partner opens, so each is one cached count."""
from .access import account_for, owner_for
from .services import onboarding, reviews


def unopened_reviews(request) -> int:
    """"Reviews": the station owner's reviews with a message it hasn't opened yet (services/reviews.py)."""
    return reviews.unopened_count(owner_for(request))


def stations_to_review(request) -> int:
    """"My stations": the station owner's stations that still need its review (services/onboarding.py
    stations_left, as the guide and Home's card)."""
    return onboarding.stations_to_review(account_for(request))
