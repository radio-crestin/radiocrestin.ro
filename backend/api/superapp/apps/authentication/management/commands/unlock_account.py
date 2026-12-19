from django.core.management.base import BaseCommand, CommandError

from ... import lockout


class Command(BaseCommand):
    help = "Unlock sign-in for an account locked after too many failed sign-ins."

    def add_arguments(self, parser):
        parser.add_argument("email", help="The account's email address.")

    def handle(self, *args, email, **options):
        user = lockout.find_user(email)
        if user is None:
            raise CommandError("No account with that email address.")
        if lockout.unlock(user):
            self.stdout.write(self.style.SUCCESS("Unlocked."))
        else:
            self.stdout.write("The account was not locked.")
