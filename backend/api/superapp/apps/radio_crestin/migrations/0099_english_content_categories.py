"""The categories in English: their slugs (what the apps match songs and pictures on), names and descriptions.

Renamed in place, so the songs and pictures tagged with them keep them. The apps get both songs' and pictures'
categories from here and hold no slug of their own (December 2026); a TV app's cached pictures catch up with
its next batch.
"""
from django.db import migrations, models

# (Romanian slug, English slug, English name, English description)
RENAMED = (
    ('lauda', 'praise', 'Praise', 'Praise and worship songs; sunrises, golden light, mountain peaks.'),
    ('multumire', 'thanksgiving', 'Thanksgiving', 'Gratitude, harvest; wheat fields, autumn.'),
    ('rugaciune', 'prayer', 'Prayer', 'Prayer and meditation; night sky, stars, the moon.'),
    ('linistit', 'calm', 'Calm', 'Calm songs; mist, still lakes, a calm sea.'),
    ('speranta', 'hope', 'Hope', 'Trust and comfort; light breaking through clouds, sunbeams.'),
    ('cer', 'heaven', 'Heaven', "Heaven, eternity, the Lord's return; clouds, the Milky Way, the aurora."),
    ('natura', 'nature', 'Nature', "God's creation; forests, meadows, waterfalls, mountains."),
    ('craciun', 'christmas', 'Christmas', 'Carols and Christmas songs; snow, winter.'),
    ('pasti', 'easter', 'Easter', "The Lord's resurrection; dawn, light breaking through clouds."),
    ('copii', 'children', 'Children', "Children's songs; flowered meadows, green hills, bright colours."),
)
ROMANIAN = {
    'lauda': ('Laudă', 'Cântări de laudă și închinare; răsărituri, lumină aurie, vârfuri de munte.'),
    'multumire': ('Mulțumire', 'Recunoștință, roadă; lanuri de grâu, toamnă.'),
    'rugaciune': ('Rugăciune', 'Rugăciune și meditație; cer de noapte, stele, lună.'),
    'linistit': ('Liniștit', 'Cântări calme; ceață, lacuri liniștite, mare calmă.'),
    'speranta': ('Speranță', 'Încredere și mângâiere; lumină care străbate norii, raze de soare.'),
    'cer': ('Cerul', 'Cerul, veșnicia, revenirea Domnului; nori, Calea Lactee, aurora.'),
    'natura': ('Natura', 'Creația lui Dumnezeu; păduri, pajiști, cascade, munți.'),
    'craciun': ('Crăciun', 'Colinde și cântări de Crăciun; zăpadă, iarnă.'),
    'pasti': ('Paște', 'Învierea Domnului; zori, lumină care străbate norii.'),
    'copii': ('Copii', 'Cântări pentru copii; pajiști cu flori, dealuri verzi, culori vii.'),
}


def to_english(apps, schema_editor):
    ContentCategory = apps.get_model('radio_crestin', 'ContentCategory')
    for romanian, slug, name, description in RENAMED:
        if not ContentCategory.objects.filter(slug=slug).exists():
            ContentCategory.objects.filter(slug=romanian).update(slug=slug, name=name, description=description)


def to_romanian(apps, schema_editor):
    ContentCategory = apps.get_model('radio_crestin', 'ContentCategory')
    for romanian, slug, _, _ in RENAMED:
        name, description = ROMANIAN[romanian]
        if not ContentCategory.objects.filter(slug=romanian).exists():
            ContentCategory.objects.filter(slug=slug).update(slug=romanian, name=name, description=description)


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0098_song_recording_details'),
    ]

    operations = [
        migrations.RunPython(to_english, to_romanian),
        migrations.AlterField(
            model_name='contentcategory',
            name='description',
            field=models.CharField(blank=True, default='', help_text="Which songs and pictures fit it, for the editors and the lyrics worker's AI.", max_length=200, verbose_name='Description'),
        ),
        migrations.AlterField(
            model_name='contentcategory',
            name='name',
            field=models.CharField(help_text='Shown in the admin, in English.', max_length=64, verbose_name='Name'),
        ),
        migrations.AlterField(
            model_name='contentcategory',
            name='slug',
            field=models.SlugField(help_text="What the apps match on: lowercase English (e.g. christmas). Don't change it once used.", max_length=64, unique=True, verbose_name='Slug'),
        ),
    ]
