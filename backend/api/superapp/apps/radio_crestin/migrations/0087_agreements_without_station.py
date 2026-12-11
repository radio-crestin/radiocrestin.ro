"""A station agreement belongs to the station's owner now (0086 moved them): the station column goes.

Its own migration: Postgres won't alter a table whose rows changed earlier in the same transaction."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0086_station_owners'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='agreement',
            name='station',
        ),
    ]
