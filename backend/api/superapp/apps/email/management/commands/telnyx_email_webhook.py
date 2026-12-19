from django.core.management.base import BaseCommand, CommandError

from superapp.apps.email.connectors import telnyx

EVENTS = ['email.received', 'email.sent', 'email.delivered', 'email.deferred', 'email.bounced', 'email.failed',
          'email.complained']


class Command(BaseCommand):
    help = "Points a Telnyx email domain's webhook at this app (/email/webhooks/telnyx/), creating or updating it"

    def add_arguments(self, parser):
        parser.add_argument('domain', help='The Telnyx email domain, e.g. mail.example.com')
        parser.add_argument('url', help='The public URL of /email/webhooks/telnyx/')

    def handle(self, *args, domain, url, **options):
        listed = telnyx.request('GET', '/email_domains', params={'filter[domain]': domain}).get('data', [])
        found = [item for item in listed if str(item.get('domain', '')).lower() == domain.lower()]
        if not found:
            raise CommandError(f'Telnyx has no email domain {domain}')
        domain_id = found[0]['id']
        hooks = telnyx.request('GET', f'/email_domains/{domain_id}/webhooks').get('data', [])
        existing = next((hook for hook in hooks if hook.get('url') == url), None)
        if existing:
            telnyx.request('PATCH', f'/email_domains/{domain_id}/webhooks/{existing["id"]}', json={'events': EVENTS})
            self.stdout.write(f'Updated the webhook of {domain}: {url}')
        else:
            telnyx.request('POST', f'/email_domains/{domain_id}/webhooks', json={'url': url, 'events': EVENTS})
            self.stdout.write(f'Created the webhook of {domain}: {url}')
