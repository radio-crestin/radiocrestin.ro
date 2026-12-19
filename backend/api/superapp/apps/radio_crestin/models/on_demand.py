from django.db import models
from django.utils.translation import gettext_lazy as _


class OnDemand(models.TextChoices):
    """Whether a YouTube channel, an artist or a song lets us offer its songs on demand.

    A song is available on demand when one of the three approves and none refuses
    (`Songs.on_demand_available`, kept by services/on_demand.py).
    """
    UNDECIDED = '', _('Not decided')
    APPROVED = 'approved', _('Approved')
    REFUSED = 'refused', _('Refused')


def on_demand_field():
    return models.CharField(
        _("Music on demand"), max_length=16, choices=OnDemand.choices, blank=True, default='', db_default='',
        help_text=_("Approved: its songs may be offered on demand, unless their artist, channel or the song "
                    "itself refuses. Refused: never, whatever the others say."),
    )
