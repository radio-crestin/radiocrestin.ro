"""The admin form of a station owner: its details, and which stations it has (forms/owner_stations.py)."""
from django import forms

from ..models import StationOwner
from . import owner_stations


class StationOwnerForm(forms.ModelForm):
    owner_stations = owner_stations.OwnerStationsField()

    class Meta:
        model = StationOwner
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        owner_stations.bind(self, self.instance)
