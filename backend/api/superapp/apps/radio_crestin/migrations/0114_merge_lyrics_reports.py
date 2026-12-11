# The deploy line's migrations (to 0113) and the lyrics reports (0097_lyrics_reports, from
# tv-player-home-polish) meet here.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0113_merge_station_owners'),
        ('radio_crestin', '0097_lyrics_reports'),
    ]

    operations = []
