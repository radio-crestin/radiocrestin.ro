from django.core.management.base import BaseCommand, CommandError

from superapp.apps.email.models import Mailbox, Receiving, Sending


class Command(BaseCommand):
    help = 'Creates or updates a mailbox: its address, connectors, forwarding and whether it is the default'

    def add_arguments(self, parser):
        parser.add_argument('email')
        parser.add_argument('--name', help='Display name of the sender')
        parser.add_argument('--sending', choices=Sending.values)
        parser.add_argument('--receiving', choices=Receiving.values)
        parser.add_argument('--forward-to', action='append', help='Forward every received email here (repeatable)')
        parser.add_argument('--no-forward', action='store_true', help='Stop forwarding received emails')
        parser.add_argument('--default', action='store_true', help="Send the platform's emails from it")

    def handle(self, *args, email, **options):
        if options['forward_to'] and options['no_forward']:
            raise CommandError('Pass --forward-to or --no-forward, not both')
        mailbox, created = Mailbox.objects.get_or_create(email=email.lower())
        for field in ('name', 'sending', 'receiving'):
            if options[field] is not None:
                setattr(mailbox, field, options[field])
        if options['forward_to'] or options['no_forward']:
            mailbox.forward_to = '\n'.join(options['forward_to'] or [])
        if options['default']:
            mailbox.is_default = True
        mailbox.save()
        verb = 'Created' if created else 'Updated'
        forwards = ', '.join(mailbox.forward_addresses()) or 'nobody'
        self.stdout.write(f'{verb} {mailbox.email}: sends through {mailbox.sending}, receives through '
                          f'{mailbox.receiving}, forwards to {forwards}{", default" if mailbox.is_default else ""}')
