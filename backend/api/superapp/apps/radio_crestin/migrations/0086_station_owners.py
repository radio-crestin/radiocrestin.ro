"""Station owners: who owns which stations (docs/station-owner-agreements.md).

Groups the enabled, public stations by their first valid email into owners, and moves each station agreement
(and its answers' public details) from its station to the station's owner, keeping its link (code)."""
import django.db.models.deletion
import superapp.apps.storage.config
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import migrations, models


def first_email(text: str) -> str:
    for candidate in (text or '').replace(';', ',').replace(' ', ',').split(','):
        candidate = candidate.strip()
        try:
            validate_email(candidate)
        except ValidationError:
            continue
        return candidate.lower()
    return ''


def owner_name(stations) -> str:
    """The words every title starts with, when at least two ("Aripi Spre Cer" for "Aripi Spre Cer Popular"…,
    "Radio Elim" for "Radio Elim Kids" and "Radio Elim Plus"), else the first station's title."""
    titles = [station.title.split() for station in stations]
    common = []
    for words in zip(*titles):
        if len({word.casefold() for word in words}) > 1:
            break
        common.append(words[0])
    name = ' '.join(common) if len(common) >= 2 else stations[0].title
    return name.strip(' -–·,')[:200]


def seed_owners(apps, schema_editor):
    Stations = apps.get_model('radio_crestin', 'Stations')
    StationOwner = apps.get_model('radio_crestin', 'StationOwner')
    Agreement = apps.get_model('radio_crestin', 'Agreement')
    AgreementAnswer = apps.get_model('radio_crestin', 'AgreementAnswer')
    AgreementAnswerStation = apps.get_model('radio_crestin', 'AgreementAnswerStation')

    asked = set(Agreement.objects.filter(station__isnull=False).values_list('station_id', flat=True))
    groups = {}
    stations = Stations.objects.filter(models.Q(disabled=False, is_public=True) | models.Q(pk__in=asked))
    for station in stations.order_by('station_order', 'title'):
        email = first_email(station.email)
        groups.setdefault(email or f'station:{station.pk}', []).append(station)
    for key, members in groups.items():
        email = '' if key.startswith('station:') else key
        owner = StationOwner.objects.create(name=owner_name(members)[:200], email=email)
        Stations.objects.filter(pk__in=[station.pk for station in members]).update(owner=owner)

    for agreement in Agreement.objects.filter(station__isnull=False).order_by('pk'):
        station = Stations.objects.get(pk=agreement.station_id)
        owner = StationOwner.objects.get(pk=station.owner_id)
        for answer in AgreementAnswer.objects.filter(agreement=agreement):
            AgreementAnswerStation.objects.create(
                answer=answer, station=station, name=answer.name, website=answer.website,
                facebook=answer.facebook, stream_url=answer.stream_url, public_email=answer.public_email,
                phone=answer.phone, whatsapp=answer.whatsapp, artwork=answer.artwork.name,
            )
        if Agreement.objects.filter(owner=owner).exists():
            continue  # another of the owner's stations had one: this one keeps its answers, without an owner
        if agreement.send_to:
            owner.email = agreement.send_to
            owner.save(update_fields=['email'])
        agreement.owner = owner
        agreement.title = owner.name
        agreement.save(update_fields=['owner', 'title'])


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0085_agreements_and_platforms'),
    ]

    operations = [
        migrations.CreateModel(
            name='StationOwner',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(help_text="What we call it: its main station's name, or its legal name.", max_length=200, verbose_name='Name')),
                ('email', models.EmailField(blank=True, default='', help_text='Where we write to the owner: the update emails go here.', max_length=254, verbose_name='Email')),
                ('public_email', models.CharField(blank=True, default='', help_text='For the listeners of every station of the owner that has no email of its own.', max_length=254, verbose_name='Public email')),
                ('phone', models.CharField(blank=True, default='', help_text='For the listeners of every station of the owner that has no phone of its own.', max_length=40, verbose_name='Public phone')),
                ('whatsapp', models.CharField(blank=True, default='', help_text='For the listeners of every station of the owner that has no WhatsApp of its own.', max_length=40, verbose_name='WhatsApp')),
                ('owner_type', models.CharField(blank=True, choices=[('company', 'Company'), ('organization', 'Non-profit or church'), ('individual', 'Individual')], default='', max_length=16, verbose_name='Owner type')),
                ('legal_name', models.CharField(blank=True, default='', max_length=200, verbose_name='Legal name')),
                ('tax_id', models.CharField(blank=True, default='', max_length=40, verbose_name='Tax ID (CUI/CIF)')),
                ('registration_number', models.CharField(blank=True, default='', max_length=80, verbose_name='Registration number')),
                ('address', models.CharField(blank=True, default='', max_length=300, verbose_name='Address')),
                ('country', models.CharField(blank=True, default='', max_length=100, verbose_name='Country')),
                ('rights_info', models.TextField(blank=True, default='', verbose_name='Rights and licences')),
                ('representative_name', models.CharField(blank=True, default='', max_length=100, verbose_name='Representative')),
                ('representative_role', models.CharField(blank=True, default='', max_length=100, verbose_name='Representative role')),
                ('representative_email', models.CharField(blank=True, default='', max_length=254, verbose_name='Representative email')),
                ('representative_phone', models.CharField(blank=True, default='', max_length=40, verbose_name='Representative phone')),
                ('admin_notes', models.TextField(blank=True, default='', verbose_name='Admin notes')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Created at')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Updated at')),
            ],
            options={
                'verbose_name': 'Station Owner',
                'verbose_name_plural': 'Station Owners',
                'db_table': 'station_owners',
                'ordering': ('name',),
                'managed': True,
            },
        ),
        migrations.AddField(
            model_name='agreementanswer',
            name='new_stations',
            field=models.JSONField(blank=True, default=list, help_text="Station owners: the stations it asked us to add, as the contact page's new-station form (each also became a contact message).", verbose_name='Stations to add'),
        ),
        migrations.AddField(
            model_name='agreementanswer',
            name='owner_contacts',
            field=models.JSONField(blank=True, help_text="Station owners: {public_email, phone, whatsapp} for the listeners of all its stations; empty when the page didn't ask (before owners).", null=True, verbose_name="Owner's public contacts"),
        ),
        migrations.AlterField(
            model_name='agreement',
            name='send_to',
            field=models.EmailField(blank=True, default='', help_text="Music producers: where the request email goes (a station owner's goes to the owner's email).", max_length=254, verbose_name='Send to'),
        ),
        migrations.AlterField(
            model_name='agreementanswer',
            name='applied_fields',
            field=models.JSONField(blank=True, default=list, help_text="The changes the admin applied: <station id>:<field> for a station (name, website, public_email, phone, whatsapp, facebook, artwork), owner:<field> for the owner's contacts.", verbose_name='Applied to the station'),
        ),
        migrations.AlterField(
            model_name='stations',
            name='email',
            field=models.TextField(blank=True, default='', help_text="For listeners. Empty: the owner's public email.", verbose_name='Email'),
        ),
        migrations.AlterField(
            model_name='stations',
            name='phone',
            field=models.CharField(blank=True, default='', help_text="The number listeners can call. Empty: the owner's.", max_length=40, verbose_name='Public phone'),
        ),
        migrations.AlterField(
            model_name='stations',
            name='whatsapp',
            field=models.CharField(blank=True, default='', help_text="The number listeners can write to on WhatsApp. Empty: the owner's.", max_length=40, verbose_name='WhatsApp'),
        ),
        migrations.CreateModel(
            name='AgreementAnswerStation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(blank=True, default='', max_length=200, verbose_name='Name')),
                ('website', models.CharField(blank=True, default='', max_length=300, verbose_name='Website')),
                ('facebook', models.CharField(blank=True, default='', max_length=300, verbose_name='Facebook page')),
                ('stream_url', models.CharField(blank=True, default='', max_length=500, verbose_name='Stream URL')),
                ('public_email', models.CharField(blank=True, default='', help_text="Its own; empty: the owner's.", max_length=254, verbose_name='Public email')),
                ('phone', models.CharField(blank=True, default='', help_text="Its own; empty: the owner's.", max_length=40, verbose_name='Public phone')),
                ('whatsapp', models.CharField(blank=True, default='', help_text="Its own; empty: the owner's.", max_length=40, verbose_name='WhatsApp')),
                ('artwork', models.ImageField(blank=True, default='', help_text='The logo they sent: square PNG, at most 1024 px. Kept until an admin uses it.', storage=superapp.apps.storage.config.get_private_storage, upload_to='agreements/artwork/', verbose_name='New logo')),
                ('answer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='stations', to='radio_crestin.agreementanswer', verbose_name='Answer')),
                ('station', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='radio_crestin.stations', verbose_name='Station')),
            ],
            options={
                'verbose_name': 'Agreement Answer Station',
                'verbose_name_plural': 'Agreement Answer Stations',
                'db_table': 'agreement_answer_stations',
                'ordering': ('answer', 'id'),
                'managed': True,
            },
        ),
        migrations.AddField(
            model_name='agreement',
            name='owner',
            field=models.OneToOneField(blank=True, help_text="Radio stations only: one link for all the owner's stations.", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='agreement', to='radio_crestin.stationowner', verbose_name='Station owner'),
        ),
        migrations.AddField(
            model_name='contactmessage',
            name='station_owner',
            field=models.ForeignKey(blank=True, help_text="A station its owner asked us to add, from its update page: the new station is the owner's.", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='contact_messages', to='radio_crestin.stationowner', verbose_name='Station owner'),
        ),
        migrations.AddField(
            model_name='stations',
            name='owner',
            field=models.ForeignKey(blank=True, help_text="Who owns the station: its update emails go to the owner, with all the owner's stations.", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='stations', to='radio_crestin.stationowner', verbose_name='Owner'),
        ),
        migrations.RunPython(seed_owners, migrations.RunPython.noop),
    ]
