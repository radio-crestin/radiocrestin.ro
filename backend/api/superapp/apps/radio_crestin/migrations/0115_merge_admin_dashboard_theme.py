"""Joins the deploy line (lyrics reports, 0114) and the admin dashboard theme's release (owners without a
representative's email, 0097). No operations: the release's migrations touch no field the deploy line changed (their
AlterField and AlterModelOptions name other fields and options), so the state ends as models.py says."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0097_owner_without_representative_email'),
        ('radio_crestin', '0114_merge_lyrics_reports'),
    ]

    operations = []
