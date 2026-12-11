"""A new review with a message on a station: its owner's email (services/reviews.py), sent after the commit."""
from superapp.apps.radio_crestin.services.review_service import review_written

from ..services import reviews

review_written.connect(reviews.on_review_written, dispatch_uid='partners-review-written')
