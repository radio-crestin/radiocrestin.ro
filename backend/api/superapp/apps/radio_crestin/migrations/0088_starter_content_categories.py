"""The starter categories (moods), and the seeded background pictures tagged with them.

Only pictures already there and still without categories are tagged, matched on their Unsplash photo id;
the categories already there keep their name. Reversing removes nothing an editor may have used.
"""
from django.db import migrations

STARTER_CATEGORIES = (
    ('lauda', 'Laudă', 'Cântări de laudă și închinare; răsărituri, lumină aurie, vârfuri de munte.'),
    ('multumire', 'Mulțumire', 'Recunoștință, roadă; lanuri de grâu, toamnă.'),
    ('rugaciune', 'Rugăciune', 'Rugăciune și meditație; cer de noapte, stele, lună.'),
    ('linistit', 'Liniștit', 'Cântări calme; ceață, lacuri liniștite, mare calmă.'),
    ('speranta', 'Speranță', 'Încredere și mângâiere; lumină care străbate norii, raze de soare.'),
    ('cer', 'Cerul', 'Cerul, veșnicia, revenirea Domnului; nori, Calea Lactee, aurora.'),
    ('natura', 'Natura', 'Creația lui Dumnezeu; păduri, pajiști, cascade, munți.'),
    ('craciun', 'Crăciun', 'Colinde și cântări de Crăciun; zăpadă, iarnă.'),
    ('pasti', 'Paște', 'Învierea Domnului; zori, lumină care străbate norii.'),
    ('copii', 'Copii', 'Cântări pentru copii; pajiști cu flori, dealuri verzi, culori vii.'),
)

# The seeded pictures (seed_background_images.json), by Unsplash photo id.
PICTURE_CATEGORIES = {
    'photo-1476362555312-ab9e108a0b7e': ('linistit', 'natura'),
    'photo-1475767239063-103c472f2c63': ('lauda', 'natura'),
    'photo-1552152370-fb05b25ff17d': ('natura',),
    'photo-1448518340475-e3c680e9b4be': ('lauda', 'linistit', 'speranta', 'pasti'),
    'photo-1444044205806-38f3ed106c10': ('lauda', 'linistit', 'cer'),
    'photo-1510554310709-f60fc3cf34e6': ('lauda', 'rugaciune'),
    'photo-1596124006538-6d7594009d37': ('lauda', 'speranta'),
    'photo-1534568292380-49954e6859e8': ('rugaciune',),
    'photo-1512923927402-a9867a68180e': ('lauda', 'linistit', 'speranta', 'natura'),
    'photo-1446104838475-bc6508184f08': ('rugaciune', 'linistit', 'natura'),
    'photo-1603661798607-3268d6a5def0': ('linistit', 'natura'),
    'photo-1562448610-af579836b14d': ('lauda', 'multumire', 'natura'),
    'photo-1657626625832-2c0851cdaa9b': ('lauda', 'multumire', 'natura'),
    'photo-1507720708252-1ddeb1dbff34': ('lauda', 'natura', 'copii'),
    'photo-1543359278-18e6c95a483c': ('rugaciune', 'cer', 'craciun'),
    'photo-1582581284343-70f34198dda8': ('lauda', 'natura', 'craciun'),
    'photo-1610011722905-a2d4b5fca8c0': ('linistit', 'natura', 'craciun'),
    'photo-1545854480-c9eb0affde3a': ('natura', 'craciun'),
    'photo-1704815737135-b0982904509f': ('speranta', 'natura', 'craciun'),
    'photo-1523712999610-f77fbcfc3843': ('lauda', 'multumire', 'speranta', 'natura'),
    'photo-1445964047600-cdbdb873673d': ('multumire', 'linistit', 'natura'),
    'photo-1508144322886-717c284ab392': ('lauda', 'multumire'),
    'photo-1445855743215-296f71d4b49c': ('lauda', 'multumire', 'natura'),
    'photo-1529061498291-c978a148ee6e': ('natura', 'copii'),
    'photo-1519681393784-d120267933ba': ('rugaciune', 'cer', 'craciun'),
    'photo-1494253188410-ff0cdea5499e': ('rugaciune', 'cer'),
    'photo-1502657877623-f66bf489d236': ('rugaciune', 'cer'),
    'photo-1444090542259-0af8fa96557e': ('lauda', 'cer', 'natura'),
    'photo-1475727946784-2890c8fdb9c8': ('lauda', 'cer'),
    'photo-1500835176302-48dbd01f6437': ('speranta', 'cer', 'pasti'),
    'photo-1502747812021-0ae746b6c23f': ('lauda', 'cer'),
    'photo-1419833173245-f59e1b93f9ee': ('lauda', 'speranta', 'cer', 'pasti'),
    'photo-1438045809872-34a58ff469f6': ('lauda', 'speranta', 'cer'),
    'photo-1533757879476-8f4a3cb1ae4b': ('rugaciune', 'linistit'),
    'photo-1602557089158-f91c696af5fd': ('multumire', 'linistit', 'natura'),
    'photo-1475319122043-5ca9eeceefaf': ('lauda', 'speranta', 'natura'),
    'photo-1513803302974-44bd99bcf333': ('linistit', 'natura', 'craciun'),
    'photo-1502526830269-3bf50994d57c': ('rugaciune', 'linistit', 'natura'),
    'photo-1548272475-4a32d90e4f91': ('rugaciune', 'natura'),
    'photo-1542708993627-b6e5bbae43c4': ('linistit', 'natura', 'copii'),
    'photo-1565118531796-763e5082d113': ('natura', 'copii'),
    'photo-1600699260716-d5ed9a3f9efe': ('cer', 'natura', 'copii'),
    'photo-1475518845976-0fd87b7e4e5d': ('linistit', 'speranta', 'cer'),
    'photo-1483347756197-71ef80e95f73': ('speranta', 'cer', 'natura'),
    'photo-1678063412571-c09ec5f4a5cc': ('linistit', 'natura'),
    'photo-1591164115502-09f4edf9f005': ('lauda', 'natura'),
    'photo-1746147520347-4b4574999995': ('lauda', 'linistit', 'speranta', 'pasti'),
    'photo-1591683245135-de765003918e': ('linistit',),
    'photo-1473448912268-2022ce9509d8': ('natura',),
    'photo-1535025075092-5a1cf795130b': ('linistit', 'natura'),
    'photo-1508402476522-c77c2fa4479d': ('rugaciune', 'cer', 'natura'),
    'photo-1709804889528-66d4e8f269f4': ('lauda', 'rugaciune', 'cer'),
    'photo-1417577097439-425fb7dec05e': ('rugaciune', 'linistit', 'cer', 'natura'),
    'photo-1509773896068-7fd415d91e2e': ('rugaciune', 'linistit', 'cer', 'natura'),
    'photo-1523255971896-2c08d93dd3a8': ('rugaciune', 'cer', 'natura', 'craciun'),
    'photo-1522124624696-7ea32eb9592c': ('rugaciune', 'cer', 'craciun'),
    'photo-1760659391924-86d657118008': ('rugaciune', 'cer', 'natura', 'craciun'),
    'photo-1765476608471-c30c09564def': ('rugaciune', 'cer', 'natura', 'craciun'),
    'photo-1652454159675-11ead6275680': ('rugaciune', 'natura'),
    'photo-1632168704789-8d4c9443efc0': ('rugaciune', 'linistit', 'natura'),
    'photo-1642548666500-7990b88e691f': ('rugaciune', 'craciun'),
    'photo-1689890076926-afb4add0bc86': ('rugaciune',),
    'photo-1464054313797-e27fb58e90a9': ('linistit', 'speranta', 'cer', 'natura'),
    'photo-1504858700536-882c978a3464': ('linistit', 'speranta', 'cer'),
    'photo-1473425021274-58232d06e88b': ('linistit', 'speranta', 'cer', 'craciun'),
    'photo-1540582685196-7f031fa5354e': ('speranta', 'cer', 'natura', 'craciun'),
    'photo-1599036629621-07f8cb665695': ('rugaciune', 'linistit'),
    'photo-1533034744568-1d14ff0a67d5': ('rugaciune', 'cer'),
    'photo-1557188969-5bd3c1de7817': ('rugaciune',),
    'photo-1520607725487-81e65ed08c8b': ('rugaciune', 'natura', 'craciun'),
}


def photo_id(image_url):
    return image_url.split('?', 1)[0].rstrip('/').rsplit('/', 1)[-1]


def add_starter_categories(apps, schema_editor):
    ContentCategory = apps.get_model('radio_crestin', 'ContentCategory')
    BackgroundImage = apps.get_model('radio_crestin', 'BackgroundImage')
    by_slug = {}
    for ordering, (slug, name, description) in enumerate(STARTER_CATEGORIES):
        by_slug[slug], _ = ContentCategory.objects.get_or_create(
            slug=slug, defaults={'name': name, 'description': description, 'ordering': ordering},
        )
    for image in BackgroundImage.objects.filter(categories__isnull=True):
        slugs = PICTURE_CATEGORIES.get(photo_id(image.image_url), ())
        image.categories.set([by_slug[slug] for slug in slugs])


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0087_content_categories'),
    ]

    operations = [
        migrations.RunPython(add_starter_categories, migrations.RunPython.noop),
    ]
