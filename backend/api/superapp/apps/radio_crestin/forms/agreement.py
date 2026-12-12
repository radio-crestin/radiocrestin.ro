"""The admin form of an agreement: a radio station's needs its owner, a music producer's its name."""
from django import forms
from django.utils.translation import gettext_lazy as _

from ..models import Agreement, AgreementKind


class AgreementForm(forms.ModelForm):
    class Meta:
        model = Agreement
        fields = '__all__'

    def clean(self):
        data = super().clean()
        kind = data.get('kind') or self.instance.kind
        if kind == AgreementKind.STATION and not (data.get('owner') or self.instance.owner_id):
            self.add_error('owner' if 'owner' in self.fields else None, _('Pick the station owner.'))
        if kind == AgreementKind.PRODUCER and not (data.get('title') or self.instance.title):
            self.add_error('title' if 'title' in self.fields else None, _("Write the producer's name."))
        return data
