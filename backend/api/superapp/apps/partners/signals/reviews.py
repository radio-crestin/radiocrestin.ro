"""Reviews, for their station's owner (services/reviews.py): the email about a new review with a message, sent after
the commit, and the "Reviews" badge counted again when a review is saved or deleted."""
from django.db.models.signals import post_delete, post_save

from superapp.apps.radio_crestin.models import Reviews
from superapp.apps.radio_crestin.services.review_service import review_written

from ..services import reviews

review_written.connect(reviews.on_review_written, dispatch_uid='partners-review-written')
post_save.connect(reviews.on_review_saved, sender=Reviews, dispatch_uid='partners-review-saved')
post_delete.connect(reviews.on_review_saved, sender=Reviews, dispatch_uid='partners-review-deleted')
