"""Who owns the stations: one person or organisation can own several (docs/station-owner-agreements.md).

The owner's legal details and its representative come from its update page and are private. Its public
contacts are shown for every one of its stations, unless the station has its own.
"""
from django.db import models
from django.utils.translation import gettext_lazy as _


class OwnerType(models.TextChoices):
    COMPANY = 'company', _('Company')
    ORGANIZATION = 'organization', _('Non-profit or church')
    INDIVIDUAL = 'individual', _('Individual')


# The owner's details its update page fills in (private: no API sends them back).
LEGAL_FIELDS = (
    'owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'country', 'rights_info',
    'representative_name', 'representative_role', 'representative_email', 'representative_phone',
)
# Shown to the listeners of each of its stations that has none of its own (`Stations.email`, `phone`, `whatsapp`).
PUBLIC_CONTACT_FIELDS = ('public_email', 'phone', 'whatsapp')


class StationOwner(models.Model):
    name = models.CharField(
        _("Name"), max_length=200,
        help_text=_("What we call it: its main station's name, or its legal name."),
    )
    email = models.EmailField(
        _("Email"), max_length=254, blank=True, default='',
        help_text=_("Where we write to the owner: the update emails go here."),
    )

    public_email = models.CharField(
        _("Public email"), max_length=254, blank=True, default='',
        help_text=_("For the listeners of every station of the owner that has no email of its own."),
    )
    phone = models.CharField(
        _("Public phone"), max_length=40, blank=True, default='',
        help_text=_("For the listeners of every station of the owner that has no phone of its own."),
    )
    whatsapp = models.CharField(
        _("WhatsApp"), max_length=40, blank=True, default='',
        help_text=_("For the listeners of every station of the owner that has no WhatsApp of its own."),
    )

    owner_type = models.CharField(_("Owner type"), max_length=16, choices=OwnerType.choices, blank=True, default='')
    legal_name = models.CharField(_("Legal name"), max_length=200, blank=True, default='')
    tax_id = models.CharField(_("Tax ID (CUI/CIF)"), max_length=40, blank=True, default='')
    registration_number = models.CharField(_("Registration number"), max_length=80, blank=True, default='')
    address = models.CharField(_("Address"), max_length=300, blank=True, default='')
    country = models.CharField(_("Country"), max_length=100, blank=True, default='')
    rights_info = models.TextField(_("Rights and licences"), blank=True, default='')

    representative_name = models.CharField(_("Representative"), max_length=100, blank=True, default='')
    representative_role = models.CharField(_("Representative role"), max_length=100, blank=True, default='')
    representative_email = models.CharField(_("Representative email"), max_length=254, blank=True, default='')
    representative_phone = models.CharField(_("Representative phone"), max_length=40, blank=True, default='')

    admin_notes = models.TextField(_("Admin notes"), blank=True, default='')
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'station_owners'
        ordering = ('name',)
        verbose_name = _("Station owner")
        verbose_name_plural = _("Station owners")

    def __str__(self):
        return self.name or self.legal_name or self.email or f'#{self.pk}'
