"""The admin form of an agreement: a radio station's needs its owner, a music producer's its name."""
from django import forms
from django.utils.translation import gettext_lazy as _

from ..models import Agreement, AgreementKind
from . import owner_stations


class AgreementForm(forms.ModelForm):
    # A station owner's stations, once the agreement has its owner (forms/owner_stations.py).
    owner_stations = owner_stations.OwnerStationsField()

    class Meta:
        model = Agreement
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        owner_stations.bind(self, self.instance.owner if self.instance.owner_id else None)

    def clean(self):
        data = super().clean()
        kind = data.get('kind') or self.instance.kind
        if kind == AgreementKind.STATION and not (data.get('owner') or self.instance.owner_id):
            self.add_error('owner' if 'owner' in self.fields else None, _('Pick the station owner.'))
        if kind == AgreementKind.PRODUCER and not (data.get('title') or self.instance.title):
            self.add_error('title' if 'title' in self.fields else None, _("Write the producer's name."))
        return data
