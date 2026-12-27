"""An owner's stations as a list (forms/owner_stations.py): the theme's searchable selector to add (type a station's
name, tick it), and under it the stations chosen, each with "Remove". The list is drawn by the server and kept in step
by owner_stations.js; without the script the selector alone works (untick to remove)."""
from django.utils.translation import gettext

from superapp.apps.admin_portal.ui.widgets import ComboMultiple


class OwnerStationsWidget(ComboMultiple):
    template_name = 'radio_crestin/widgets/owner_stations.html'

    class Media:
        css = {'all': ['radio_crestin/widgets/owner_stations.css']}
        js = ['radio_crestin/widgets/owner_stations.js']

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context['remove_words'] = gettext('Remove {name}')
        context['chosen'] = [option for _group, options, _index in context['widget']['optgroups']
                             for option in options if option['selected'] and option['value'] not in ('', None)]
        return context

