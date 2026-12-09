"""The station's agreement page (www.radiocrestin.ro/acord-statie/<code>/): GET what it shows, POST its answer.

The code is the only credential. Unknown codes answer 404 and count toward a per-IP limit, so codes
can't be guessed; a client over it gets 429 even for a real code.
"""
import logging
import re

from django.core.exceptions import RequestDataTooBig, SuspiciousOperation, TooManyFieldsSent
from django.http import JsonResponse
from django.http.multipartparser import MultiPartParserError
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.core import get_usage

from ..models import StationAgreement
from ..services import station_agreements
from ..tasks.station_agreement_emails import send_station_agreement_answer_emails
from ..utils.client_request import client_country, client_ip, safe_ip

logger = logging.getLogger(__name__)

CODE_PATTERN = re.compile(r'^[a-z0-9]{6,32}$')
MAX_BODY_BYTES = 64 * 1024
REQUEST_RATE = ('station-agreement-ip', '120/h')
MISS_RATE = ('station-agreement-miss', '20/h')
ANSWER_RATES = (('station-agreement-answer-ip', 'ip', '30/h'), ('station-agreement-answer-code', 'code', '20/h'))


def _json(data, status=200) -> JsonResponse:
    response = JsonResponse(data, status=status, json_dumps_params={'ensure_ascii': False})
    response['Cache-Control'] = 'private, no-store'
    response['X-Robots-Tag'] = 'noindex, nofollow'
    response['Access-Control-Allow-Origin'] = '*'
    return response


def _usage(request, group: str, value: str, rate: str, increment: bool):
    return get_usage(request, group=group, key=lambda *_: value, rate=rate, increment=increment) or {}


def _over(usage: dict, increment: bool) -> bool:
    if not usage:
        return False
    return usage['count'] > usage['limit'] if increment else usage['count'] >= usage['limit']


@method_decorator(csrf_exempt, name='dispatch')
class StationAgreementView(View):
    """GET /api/v1/station-agreements/<code>/ -> the page's data (services/station_agreements.page_data).

    POST, as multipart/form-data or urlencoded (no preflight): the answer's fields, `decision`
    (accept | decline) and `consents` once per ticked key. 200 with the page's data, 400 with
    {"errors": {field: code}}, 404 for an unknown code, 429 when rate limited.
    """

    def dispatch(self, request, *args, **kwargs):
        self.ip = safe_ip(client_ip(request)) or 'unknown'
        group, rate = REQUEST_RATE
        if _over(_usage(request, group, self.ip, rate, increment=True), increment=True) or \
                _over(_usage(request, MISS_RATE[0], self.ip, MISS_RATE[1], increment=False), increment=False):
            return _json({'status': 'rate_limited'}, 429)
        return super().dispatch(request, *args, **kwargs)

    def _agreement(self, request, code: str):
        agreement = None
        if CODE_PATTERN.match(code):
            agreement = (StationAgreement.objects.select_related('station', 'latest_submission')
                         .filter(code=code).first())
        if agreement is None:
            _usage(request, MISS_RATE[0], self.ip, MISS_RATE[1], increment=True)
        return agreement

    def get(self, request, code):
        agreement = self._agreement(request, code)
        if agreement is None:
            return _json({'status': 'not_found'}, 404)
        station_agreements.mark_opened(agreement)
        return _json({'status': 'ok', **station_agreements.page_data(agreement)})

    def post(self, request, code):
        try:
            length = int(request.META.get('CONTENT_LENGTH') or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            return _json({'status': 'too_large'}, 413)
        agreement = self._agreement(request, code)
        if agreement is None:
            return _json({'status': 'not_found'}, 404)

        keys = {'ip': self.ip, 'code': code}
        if any(_over(_usage(request, group, keys[key], rate, increment=False), increment=False)
               for group, key, rate in ANSWER_RATES):
            return _json({'status': 'rate_limited'}, 429)
        try:
            post = request.POST
        except (RequestDataTooBig, TooManyFieldsSent, SuspiciousOperation, MultiPartParserError):
            return _json({'status': 'invalid', 'errors': {'form': 'invalid'}}, 400)

        answer = station_agreements.validate(post)
        if answer.errors:
            return _json({'status': 'invalid', 'errors': answer.errors}, 400)
        for group, key, rate in ANSWER_RATES:
            _usage(request, group, keys[key], rate, increment=True)

        submission = station_agreements.record(
            agreement, answer, ip=safe_ip(client_ip(request)), country_code=client_country(request) or '',
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
        )
        try:
            send_station_agreement_answer_emails.delay(submission.pk)
        except Exception as error:  # The answer is stored; the emails are a convenience.
            logger.error('Could not queue the emails for station agreement answer %s: %s', submission.pk, error)
        agreement.refresh_from_db()
        return _json({'status': 'ok', **station_agreements.page_data(agreement)})

    def options(self, request, *args, **kwargs):
        response = _json({})
        response['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        response['Access-Control-Allow-Headers'] = 'Content-Type'
        response['Access-Control-Max-Age'] = '86400'
        return response
