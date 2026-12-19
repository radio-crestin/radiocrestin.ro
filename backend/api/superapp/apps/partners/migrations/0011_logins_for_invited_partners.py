"""A login for every agreement that has none, as services/accounts.py invite makes them from now on: inactive and
without a password (the mailed link sets it), its address unverified until then, in the "Parteneri" group (made
staff and grouped by access.sync_group after migrate). Skipped: agreements without an address, an address another
account signs in with, and partners that left and weren't invited again. The reverse removes only the logins
whose password was never set."""
from django.conf import settings
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX, make_password
from django.db import migrations

LEAVING = ('reject', 'account_deleted')


def left(agreement, TermsDecision) -> bool:
    latest = TermsDecision.objects.filter(agreement=agreement).order_by('-created_at', '-pk').first()
    if latest is None or latest.decision not in LEAVING:
        return False
    return agreement.last_sent_at is None or agreement.last_sent_at <= latest.created_at


def make_logins(apps, schema_editor):
    Agreement = apps.get_model('radio_crestin', 'Agreement')
    PartnerAccount = apps.get_model('partners', 'PartnerAccount')
    TermsDecision = apps.get_model('partners', 'TermsDecision')
    User = apps.get_model(settings.AUTH_USER_MODEL)
    EmailAddress = apps.get_model('account', 'EmailAddress')
    for agreement in Agreement.objects.select_related('owner').filter(partner_account__isnull=True):
        email = ((agreement.owner.email if agreement.owner_id else agreement.send_to) or '').strip().lower()
        if not email or User.objects.filter(email__iexact=email).exists() or left(agreement, TermsDecision):
            continue
        user = User.objects.create(email=email, password=make_password(None), is_active=False, is_staff=True)
        EmailAddress.objects.create(user=user, email=email, primary=True, verified=False)
        PartnerAccount.objects.create(user=user, agreement=agreement)


def remove_unused_logins(apps, schema_editor):
    User = apps.get_model(settings.AUTH_USER_MODEL)
    User.objects.filter(partner_account__isnull=False, password__startswith=UNUSABLE_PASSWORD_PREFIX).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('partners', '0010_station_reviews'),
        ('radio_crestin', '0097_owner_without_representative_email'),
        ('account', '0009_emailaddress_unique_primary_email'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [migrations.RunPython(make_logins, remove_unused_logins)]
