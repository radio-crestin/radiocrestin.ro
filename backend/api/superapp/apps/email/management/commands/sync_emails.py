from django.core.management.base import BaseCommand

from superapp.apps.email.models import Mailbox, Receiving
from superapp.apps.email.services import inbound


class Command(BaseCommand):
    help = 'Fetches new mail of every receiving mailbox (or one, by address) from its connector'

    def add_arguments(self, parser):
        parser.add_argument('--mailbox', help='Only this mailbox, by its address')

    def handle(self, *args, **options):
        mailboxes = Mailbox.objects.filter(is_active=True).exclude(receiving=Receiving.NONE)
        if options['mailbox']:
            mailboxes = mailboxes.filter(email__iexact=options['mailbox'])
        for mailbox in mailboxes:
            self.stdout.write(f'{mailbox.email}: {inbound.sync(mailbox)} new')
