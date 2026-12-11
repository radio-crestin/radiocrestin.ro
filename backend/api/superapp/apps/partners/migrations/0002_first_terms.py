"""The first terms (radio_crestin services/agreement_terms.py TERMS, 2026-12-09) as published versions, and an
explicit acceptance for every agreement whose latest answer accepted them, copied from that answer's evidence. The
texts are copied here as they were, so this migration always writes the same evidence."""
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import migrations

SITE_URL = 'https://www.radiocrestin.ro'
TITLES = {'station': 'Termenii pentru stații', 'producer': 'Termenii pentru producători'}
FIRST_TERMS = {'station': {'version': '2026-12-09',
                 'path': '/termeni-statii/',
                 'consents': [{'key': 'rights',
                               'ro': 'Confirm că reprezint titularul stației și că acesta deține drepturile și '
                                     'licențele necesare pentru fluxul live și pentru materialele difuzate (muzică, '
                                     'emisiuni, siglă).',
                               'ro_many': 'Confirm că reprezint titularul stațiilor și că acesta deține drepturile și '
                                          'licențele necesare pentru fluxurile live și pentru materialele difuzate '
                                          '(muzică, emisiuni, sigle).',
                               'en': 'I confirm that I represent the owner of the station and that it holds the rights '
                                     'and licences needed for the live stream and the material broadcast (music, '
                                     'programmes, logo).',
                               'en_many': 'I confirm that I represent the owner of the stations and that it holds the '
                                          'rights and licences needed for the live streams and the material broadcast '
                                          '(music, programmes, logos).'},
                              {'key': 'terms',
                               'ro': 'Am citit și accept Termenii pentru stații și Politica de confidențialitate.',
                               'ro_many': '',
                               'en': 'I have read and accept the Station Terms and the Privacy Policy.',
                               'en_many': ''}]},
     'producer': {'version': '2026-12-09',
                  'path': '/termeni-producatori/',
                  'consents': [{'key': 'rights',
                                'ro': 'Confirm că reprezint producătorul și că acesta deține drepturile și licențele '
                                      'necesare pentru melodiile pe care ni le oferă (înregistrări, compoziții, '
                                      'versuri, coperți).',
                                'ro_many': '',
                                'en': 'I confirm that I represent the producer and that it holds the rights and '
                                      'licences needed for the songs it gives us (recordings, compositions, lyrics, '
                                      'covers).',
                                'en_many': ''},
                               {'key': 'terms',
                                'ro': 'Am citit și accept Termenii pentru producători și Politica de '
                                      'confidențialitate.',
                                'ro_many': '',
                                'en': 'I have read and accept the Producer Terms and the Privacy Policy.',
                                'en_many': ''}]}}


def published_on(version: str):
    return datetime.strptime(version, '%Y-%m-%d').replace(tzinfo=ZoneInfo('Europe/Bucharest'))


def forwards(apps, schema_editor):
    TermsVersion = apps.get_model('partners', 'TermsVersion')
    TermsDecision = apps.get_model('partners', 'TermsDecision')
    Agreement = apps.get_model('radio_crestin', 'Agreement')
    for kind, first in FIRST_TERMS.items():
        when = published_on(first['version'])
        version, _created = TermsVersion.objects.get_or_create(kind=kind, version=first['version'], defaults={
            'title': TITLES[kind], 'url': SITE_URL + first['path'], 'consents': first['consents'],
            'published_at': when, 'effective_at': when, 'notified_at': when,
        })
        # Answers before versions were stored carry none: they accepted the only terms there were.
        accepted = Agreement.objects.filter(
            kind=kind, latest_answer__decision='accept', latest_answer__terms_version__in=(first['version'], ''),
        ).exclude(terms_decisions__terms_version=version).select_related('latest_answer')
        for agreement in accepted:
            answer = agreement.latest_answer
            decision = TermsDecision.objects.create(
                agreement=agreement, terms_version=version, decision='accept', method='explicit',
                email=answer.representative_email, consents=answer.consents or [], ip=answer.ip,
                user_agent=answer.user_agent, session_id=answer.session_id,
            )
            TermsDecision.objects.filter(pk=decision.pk).update(created_at=answer.created_at)


def backwards(apps, schema_editor):
    TermsVersion = apps.get_model('partners', 'TermsVersion')
    TermsDecision = apps.get_model('partners', 'TermsDecision')
    for kind, first in FIRST_TERMS.items():
        TermsDecision.objects.filter(terms_version__kind=kind, terms_version__version=first['version']).delete()
        TermsVersion.objects.filter(kind=kind, version=first['version']).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('partners', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
