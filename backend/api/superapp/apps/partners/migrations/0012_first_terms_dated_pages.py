"""The first terms (2026-12-09) link to their own dated pages, /termeni-statii/2026-12-09/ and
/termeni-producatori/2026-12-09/: the undated pages now carry the next wording, and a version partners accepted must
keep showing the text they accepted. Only rows that still name the undated page change."""
from django.db import migrations

SITE_URL = 'https://www.radiocrestin.ro'
PAGES = {'station': '/termeni-statii/', 'producer': '/termeni-producatori/'}
VERSION = '2026-12-09'


def forwards(apps, schema_editor):
    TermsVersion = apps.get_model('partners', 'TermsVersion')
    for kind, path in PAGES.items():
        TermsVersion.objects.filter(kind=kind, version=VERSION, url=SITE_URL + path).update(
            url=f'{SITE_URL}{path}{VERSION}/')


def backwards(apps, schema_editor):
    TermsVersion = apps.get_model('partners', 'TermsVersion')
    for kind, path in PAGES.items():
        TermsVersion.objects.filter(kind=kind, version=VERSION, url=f'{SITE_URL}{path}{VERSION}/').update(
            url=SITE_URL + path)


class Migration(migrations.Migration):
    dependencies = [('partners', '0011_logins_for_invited_partners')]
    operations = [migrations.RunPython(forwards, backwards)]
