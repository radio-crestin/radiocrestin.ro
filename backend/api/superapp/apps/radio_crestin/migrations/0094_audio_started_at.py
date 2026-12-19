from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0093_lyrics_worker_recordings_on_demand'),
    ]

    operations = [
        migrations.AddField(
            model_name='stationsnowplayinghistory',
            name='audio_started_at',
            field=models.DateTimeField(blank=True, help_text="When the song started to be heard on the station, found by matching the stream's audio to its recording; Song started at is when its title changed. Empty until measured.", null=True, verbose_name='Audio started at'),
        ),
        migrations.AddField(
            model_name='songrecording',
            name='fingerprint_sound_start_seconds',
            field=models.FloatField(blank=True, editable=False, null=True),
        ),
    ]
