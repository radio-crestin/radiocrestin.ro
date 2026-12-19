"""POST /email/webhooks/telnyx/: Telnyx tells us a mail arrived or how a sent one fared.

Only requests signed with TELNYX_PUBLIC_KEY's private half are read. A received mail is never taken
from the request: it only starts a sync, which reads the mail from the Telnyx API.
"""
import json
import logging

from django.conf import settings
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..connectors import telnyx
from ..services import delivery_events, mailboxes

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 256 * 1024


@csrf_exempt
@require_POST
def telnyx_webhook(request):
    if len(request.body) > MAX_BODY_BYTES:
        return HttpResponse(status=413)
    public_key = getattr(settings, 'TELNYX_PUBLIC_KEY', '')
    signed = public_key and telnyx.signature_is_valid(
        request.body, request.headers.get('telnyx-signature-ed25519', ''),
        request.headers.get('telnyx-timestamp', ''), public_key,
    )
    if not signed:
        return HttpResponseForbidden('bad signature')
    try:
        event = json.loads(request.body)['data']
        event_type = str(event.get('event_type', ''))
    except (ValueError, KeyError, TypeError, AttributeError):
        return HttpResponseBadRequest('not a Telnyx event')

    if event_type == 'email.received':
        mailbox = telnyx.mailbox_for_event(event.get('payload') or {}, list(mailboxes.telnyx_mailboxes()))
        if mailbox is None:
            logger.info('Telnyx email.received for no mailbox here')
            return JsonResponse({'ok': True, 'mailbox': None})
        from ..tasks import sync_mailbox
        sync_mailbox.delay(str(mailbox.pk))
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': True, 'recorded': delivery_events.record(event)})
