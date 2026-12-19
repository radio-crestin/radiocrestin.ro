"""GET/POST /api/v1/reviews/email/<token>/: the reply email's "not me / stop" link. GET asks, POST takes the address
off the review (services/reviewer_email.py). The signed token is the permission, so the POST needs no CSRF cookie
(the public address keeps no session); a page for an old or broken link says so."""
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ..services import reviewer_email

TEMPLATE = 'radio_crestin/reviews/email_stop.html'
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)


def page(request, state: str, review=None, status: int = 200):
    response = render(request, TEMPLATE, {'state': state, 'station': review.station.title if review else ''},
                      status=status)
    response['Cache-Control'] = 'private, no-store'
    response['X-Robots-Tag'] = 'noindex, nofollow'
    response['Referrer-Policy'] = 'no-referrer'
    response['Content-Security-Policy'] = CONTENT_SECURITY_POLICY
    return response


@method_decorator(csrf_exempt, name='dispatch')
class ReviewEmailStopView(View):
    def get(self, request, token: str):
        review = reviewer_email.review_for(token)
        return page(request, 'confirm', review) if review else page(request, 'gone', status=404)

    def post(self, request, token: str):
        review = reviewer_email.review_for(token)
        if review is None:
            return page(request, 'gone', status=404)
        reviewer_email.forget(review)
        return page(request, 'done', review)
