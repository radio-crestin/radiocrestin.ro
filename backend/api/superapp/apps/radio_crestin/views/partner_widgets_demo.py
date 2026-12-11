"""A page to try the partner widgets (radio_crestin/widgets/) by hand, only while DEBUG is on (urls.py): a form with
the three of them, a station's logo as the current one, and stream addresses from this database to paste. Posting it
shows what each field cleaned to; the logo is checked as the server would save it, nothing is stored.
"""
import base64
from io import BytesIO

from django import forms
from django.utils.translation import gettext_lazy as _
from PIL import Image

from superapp.apps.admin_portal.ui.views import UIFormPage

from ..models import StationStreams, Stations
from ..widgets import LogoField, StreamCheckPolicyMixin, StreamUrlField, WhatsAppField


class PartnerWidgetsForm(forms.Form):
    logo = LogoField(label=_('Sigla stației'), required=False)
    stream_url = StreamUrlField(label=_('Adresa fluxului live'))
    phone = forms.CharField(label=_('Telefon'), required=False, max_length=40,
                            widget=forms.TextInput(attrs={'class': 'el-input', 'type': 'tel'}))
    whatsapp = WhatsAppField(label=_('WhatsApp'), phone_field='phone')

    def __init__(self, *args, station=None, pending_url='', **kwargs):
        super().__init__(*args, **kwargs)
        if station is not None:
            self.fields['logo'].widget.show(subject=station.title, current_url=station.thumbnail_url or '',
                                            pending_url=pending_url)


def _sample_streams():
    """One direct stream, one HLS stream (ours) and a broken address, to paste into the form."""
    streams = StationStreams.objects.order_by('order', 'id')
    direct = streams.filter(type='direct_stream', stream_url__startswith='https://').values_list('stream_url', flat=True)
    hls = streams.filter(stream_url__icontains='.m3u8').values_list('stream_url', flat=True)
    return [
        (_('Direct (MP3)'), direct.first() or ''),
        (_('HLS'), hls.first() or ''),
        (_('Broken'), 'https://stream.example.invalid/live'),
    ]


def _logo_facts(content):
    """What the server would save: its size, mode and bytes, and a data: URL to show it."""
    data = content.read()
    with Image.open(BytesIO(data)) as image:
        facts = {'width': image.width, 'height': image.height, 'format': image.format, 'mode': image.mode}
    facts.update(kb=round(len(data) / 1024), src='data:image/png;base64,' + base64.b64encode(data).decode())
    return facts


class PartnerWidgetsDemoPage(StreamCheckPolicyMixin, UIFormPage):
    title = _('Partner widgets')
    summary = _('The logo editor, the stream address check and WhatsApp, as the partner portal will use them.')
    template_name = 'radio_crestin/partner_widgets_demo.html'
    form_class = PartnerWidgetsForm
    boost_safe = False  # its form's script must run when the page loads

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['station'] = Stations.objects.exclude(thumbnail_url__isnull=True).exclude(thumbnail_url='').first()
        kwargs['pending_url'] = self.request.GET.get('pending', '')
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['samples'] = _sample_streams()
        return context

    def form_valid(self, form):
        logo = form.cleaned_data['logo']
        result = {
            'logo': _logo_facts(logo) if logo else None,
            'logo_dropped': logo is False,
            'stream_url': form.cleaned_data['stream_url'],
            'whatsapp': form.cleaned_data['whatsapp'],
        }
        return self.render_to_response(self.get_context_data(form=form, result=result))
