"""The portal after the first steps: the partner's stations (or a producer's details), the owner's public contacts,
stations to add, the account and the terms. A partner sees and changes only its own agreement's owner and stations:
anything else is a 404. Every change is a POST through a form, recorded as an answer for staff's review."""
from django.contrib import messages
from django.contrib.auth import logout
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse

from superapp.apps.radio_crestin.models import AgreementKind, Stations
from superapp.apps.radio_crestin.services import agreement_artwork, agreements as rc
from superapp.apps.radio_crestin.widgets import StreamCheckPolicyMixin

from ..forms import ContactsForm, NewStationForm, ProducerForm, StationForm, TermsForm, show_logo
from ..services import answers, evidence, rejection, stats, terms
from ..tasks.terms import send_rejection_emails
from .base import PartnerView

SAVED = 'Am primit modificările. Le verificăm înainte să apară pe site și în aplicații.'


class StationOwnerView(PartnerView):
    """A page only a station owner has."""

    def station(self, pk) -> Stations:
        if self.agreement.kind != AgreementKind.STATION or not self.agreement.owner_id:
            raise Http404
        station = next((station for station in rc.stations_of(self.agreement) if station.pk == pk), None)
        if station is None:
            raise Http404
        return station


class HomeView(PartnerView):
    def get(self, request):
        if self.agreement.kind == AgreementKind.PRODUCER:
            return self.render('partners/home_producer.html', {
                'values': answers.producer_values(self.agreement),
                'in_review': self.agreement.to_review,
                'has_picture': self.agreement.artist_id is not None and bool(self.agreement.artist.thumbnail_url),
                'picture_url': self.agreement.artist.thumbnail_url if self.agreement.artist_id else '',
            })
        stations = rc.stations_of(self.agreement)
        return self.render('partners/home.html', {
            'stations': [self.card(station) for station in stations],
            'listening': self.listening(stations),
            'contacts': answers.owner_contacts(self.agreement),
            'new_stations': list(answers.open_new_stations(self.agreement)),
            'can_add': answers.can_ask_to_add(self.agreement),
            'max_new': answers.MAX_OPEN_NEW_STATIONS,
            'in_review': self.agreement.to_review,
        })

    def listening(self, stations: list[Stations]) -> dict | None:
        """Statistici's summary: listeners now, and on average and listening hours over the last 7 days."""
        if not stations:
            return None
        now = stats.listening_now(self.agreement.owner_id, stations)
        return {'now': stats.total(now.values()),
                'audience': stats.audience(self.agreement.owner_id, stations, stats.DEFAULT_DAYS)}

    def card(self, station: Stations) -> dict:
        return {
            'station': station,
            'shown': bool(station.platforms),
            'removal': answers.pending_removal(self.agreement, station),
            'new_logo': agreement_artwork.pending_station(self.agreement, station) is not None
            and self.agreement.to_review,
        }


class StationView(StreamCheckPolicyMixin, StationOwnerView):
    """A station's details; its stream address is played and checked in the browser (hence the page's policy)."""

    def get(self, request, pk):
        station = self.station(pk)
        return self.page(station, StationForm(initial=answers.station_values(self.agreement, station)))

    def post(self, request, pk):
        station = self.station(pk)
        form = StationForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.page(station, form, status=422)
        values = {name: form.cleaned_data.get(name, '') for name in rc.STATION_FIELDS}
        answers.save_station(self.agreement, station, values, evidence.from_request(request),
                             artwork=form.cleaned_data.get('logo'))
        messages.success(request, SAVED)
        return redirect('partners:home')

    def page(self, station, form, status=200):
        pending = self.agreement.to_review and agreement_artwork.pending_station(self.agreement, station) is not None
        show_logo(form, 'logo', subject=station.title, current_url=station.thumbnail_url,
                  pending_url=reverse('partners:station_logo', args=(station.pk,)) if pending else '')
        return self.render('partners/station.html', {
            'station': station, 'form': form,
            'removal': answers.pending_removal(self.agreement, station),
            'only_station': len(rc.stations_of(self.agreement)) == 1,
        }, status=status)


class StationRemoveView(StationOwnerView):
    """"Cereți eliminarea stației": a confirmation, then a removal request for staff's review."""

    def get(self, request, pk):
        return self.render('partners/station_remove.html', {'station': self.station(pk)})

    def post(self, request, pk):
        station = self.station(pk)
        answers.save_station(self.agreement, station, {}, evidence.from_request(request), remove=True)
        messages.success(request, f'Am primit cererea de eliminare a stației {station.title}. O verificăm în cel '
                                  'mult 7 zile.')
        return redirect('partners:home')


class StationLogoView(StationOwnerView):
    """The new logo the partner sent and nobody reviewed yet, from private storage."""

    def get(self, request, pk):
        found = agreement_artwork.pending_station(self.agreement, self.station(pk))
        return picture(found)


class ProducerPictureView(PartnerView):
    def get(self, request):
        if self.agreement.kind != AgreementKind.PRODUCER:
            raise Http404
        return picture(agreement_artwork.pending_answer(self.agreement))


def picture(holder):
    if holder is None or not holder.artwork:
        raise Http404
    with holder.artwork.open('rb') as file:
        response = HttpResponse(file.read(), content_type='image/png')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'"
    return response


class ContactsView(StationOwnerView):
    def get(self, request):
        self.require_owner()
        return self.page(ContactsForm(initial=answers.owner_contacts(self.agreement)))

    def post(self, request):
        self.require_owner()
        form = ContactsForm(request.POST)
        if not form.is_valid():
            return self.page(form, status=422)
        answers.save_contacts(self.agreement, form.cleaned_data, evidence.from_request(request))
        messages.success(request, SAVED)
        return redirect('partners:home')

    def require_owner(self):
        if self.agreement.kind != AgreementKind.STATION or not self.agreement.owner_id:
            raise Http404

    def page(self, form, status=200):
        return self.render('partners/contacts.html', {'form': form}, status=status)


class AddStationView(ContactsView):
    def get(self, request):
        self.require_owner()
        return self.page(NewStationForm())

    def post(self, request):
        self.require_owner()
        if not answers.can_ask_to_add(self.agreement):
            messages.error(request, f'Puteți avea cel mult {answers.MAX_OPEN_NEW_STATIONS} cereri deschise. '
                                    'Scrieți-ne la contact@radiocrestin.ro pentru mai multe.')
            return redirect('partners:home')
        form = NewStationForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.page(form, status=422)
        answers.ask_to_add(self.agreement, form.result, evidence.from_request(request))
        messages.success(request, f'Am primit cererea pentru {form.result.data.get("station_name")}. Vă scriem '
                                  'după ce o verificăm.')
        return redirect('partners:home')

    def page(self, form, status=200):
        return self.render('partners/add_station.html', {'form': form, 'can_add': answers.can_ask_to_add(
            self.agreement), 'max_new': answers.MAX_OPEN_NEW_STATIONS}, status=status)


class ProducerView(PartnerView):
    def get(self, request):
        self.require_producer()
        return self.page(ProducerForm(initial=answers.producer_values(self.agreement)))

    def post(self, request):
        self.require_producer()
        form = ProducerForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.page(form, status=422)
        values = {name: form.cleaned_data.get(name, '') for name in answers.PRODUCER_PUBLIC}
        answers.save_producer(self.agreement, values, evidence.from_request(request),
                              artwork=form.cleaned_data.get('picture'))
        messages.success(request, SAVED)
        return redirect('partners:home')

    def require_producer(self):
        if self.agreement.kind != AgreementKind.PRODUCER:
            raise Http404

    def page(self, form, status=200):
        pending = self.agreement.to_review and agreement_artwork.pending_answer(self.agreement) is not None
        artist = self.agreement.artist if self.agreement.artist_id is not None else None
        show_logo(form, 'picture', subject=self.agreement.title, current_url=artist.thumbnail_url if artist else '',
                  pending_url=reverse('partners:producer_picture') if pending else '')
        return self.render('partners/producer.html', {'form': form}, status=status)


class AccountView(PartnerView):
    def get(self, request):
        return self.render('partners/account.html', {
            'decisions': list(terms.decisions(self.agreement)[:10]),
            'accepted': terms.accepted_decision(self.agreement),
            'legal': answers.legal_values(self.agreement),
        })


class TermsView(PartnerView):
    """The terms: what stands, a new version waiting for a decision (accept it here), and the way to reject."""

    def get(self, request):
        return self.page()

    def post(self, request):
        version = terms.pending(self.agreement)
        if version is None:
            return redirect('partners:terms')
        form = TermsForm(terms.consents_for(self.agreement, version), request.POST)
        if not form.is_valid():
            return self.page(form, status=422)
        terms.accept(self.agreement, version, evidence.from_request(request), form.ticked())
        messages.success(request, f'Ați acceptat {version.title}.')
        return redirect('partners:home' if request.POST.get('next') == 'home' else 'partners:terms')

    def page(self, form=None, status=200):
        version = terms.pending(self.agreement)
        if version is not None and form is None:
            form = TermsForm(terms.consents_for(self.agreement, version))
        return self.render('partners/terms.html', {
            'pending': version, 'form': form, 'accepted': terms.accepted_decision(self.agreement),
            'decisions': list(terms.decisions(self.agreement)[:10]),
        }, status=status)


class RejectView(PartnerView):
    """A confirmation that names what happens, then the rejection (services/rejection.py)."""

    def get(self, request):
        return self.render('partners/reject.html', self.consequences())

    def post(self, request):
        done = rejection.reject(self.account, evidence.from_request(request))
        rejection.tell_staff(done)
        try:
            send_rejection_emails.delay(done.decision.pk, done.email, done.station_titles)
        except Exception:  # the rejection stands; the emails are a convenience
            pass
        logout(request)
        return self.render_done(done)

    def consequences(self) -> dict:
        return {
            'version': terms.pending(self.agreement) or terms.current(self.agreement.kind),
            'stations': rc.stations_of(self.agreement),
        }

    def render_done(self, done):
        from django.shortcuts import render

        return render(self.request, 'partners/rejected.html', {
            'station_titles': done.station_titles, 'email': done.email,
            'is_station': self.agreement.kind == AgreementKind.STATION,
        })

