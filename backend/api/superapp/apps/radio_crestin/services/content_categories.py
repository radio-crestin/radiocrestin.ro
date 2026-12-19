"""The moods and themes shared by songs and background pictures (ContentCategory).

The apps get them as slugs: `categories` on every song they are sent and on every picture of
/api/v1/background-images/; a picture sharing a category with the song heard comes up more often.
"""
from django.db.models import Prefetch

from ..models import ContentCategory

# Only what the payloads read; a song or picture lists its categories in their Meta.ordering.
SLUGS_ONLY = ContentCategory.objects.only('id', 'slug', 'ordering', 'name')


def upsert(slug: str, name: str, description: str = '', ordering: int = 0) -> ContentCategory:
    category, _ = ContentCategory.objects.update_or_create(
        slug=slug, defaults={'name': name, 'description': description, 'ordering': ordering},
    )
    return category


def delete(slug: str) -> None:
    ContentCategory.objects.filter(slug=slug).delete()


def prefetch(lookup: str = 'categories') -> Prefetch:
    """Loads the categories of every row in one query; `slugs` then reads them without another."""
    return Prefetch(lookup, queryset=SLUGS_ONLY)


def slugs(obj) -> list[str]:
    """The category slugs of a song or a picture (from its prefetch when there is one)."""
    return [category.slug for category in obj.categories.all()]
