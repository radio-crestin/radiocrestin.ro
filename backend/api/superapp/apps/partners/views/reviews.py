"""A station owner's reviews (/parteneri/recenzii/): the public reviews of its stations, newest first, 20 a page,
filtered by station (?station=<id>), song (?song=<id>; the stats page links here) and "Fără răspuns"
(?unanswered=1); each review's public reply is written, edited or deleted on its own page. Another owner's review
or station is a 404; every change is a POST with CSRF."""
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from superapp.apps.radio_crestin.models import Reviews, Songs
from superapp.apps.radio_crestin.services import agreements as rc
from superapp.apps.radio_crestin.services.review_replies import ReplyRefused

from ..forms import ReplyForm, ReviewEmailsForm
from ..services import reviews
from .portal import StationOwnerView

REFUSALS = {
    'empty': 'Scrieți răspunsul.',
    'too_long': ReplyForm.base_fields['reply'].error_messages['max_length'],
    'hidden': 'Echipa Radio Creștin a ascuns acest răspuns, așa că nu îl mai puteți modifica. Scrieți-ne la '
              'contact@radiocrestin.ro dacă aveți întrebări.',
}


def number(value) -> int | None:
    try:
        found = int(value)
    except (TypeError, ValueError):
        return None
    return found if found > 0 else None


class ReviewsView(StationOwnerView):
    def get(self, request):
        self.require_owner()
        stations = rc.stations_of(self.agreement)
        filters = self.filters(stations)
        page = Paginator(reviews.listing(self.agreement, filters), reviews.PER_PAGE).get_page(request.GET.get('page'))
        everything = reviews.listing(self.agreement, reviews.Filters(filters.station, filters.song))
        return self.render('partners/reviews.html', {
            'filters': filters,
            'stations': stations,
            'show_station': len(stations) > 1,
            'page': page,
            'tabs': [
                {'label': 'Toate', 'href': self.query(filters, unanswered=False),
                 'current': not filters.unanswered, 'count': everything.count()},
                {'label': 'Fără răspuns', 'href': self.query(filters, unanswered=True),
                 'current': filters.unanswered, 'count': reviews.unanswered(everything).count()},
            ],
            'previous_url': self.query(filters, page=page.previous_page_number()) if page.has_previous() else '',
            'next_url': self.query(filters, page=page.next_page_number()) if page.has_next() else '',
            'without_song_url': self.query(filters, song=None),
            'without_station_url': self.query(filters, station=None),
            'back': request.get_full_path(),
        })

    def filters(self, stations) -> reviews.Filters:
        station = song = None
        station_id = number(self.request.GET.get('station'))
        if station_id is not None:
            station = next((found for found in stations if found.pk == station_id), None)
            if station is None:
                raise Http404
        song_id = number(self.request.GET.get('song'))
        if song_id is not None:
            song = Songs.objects.select_related('artist').filter(pk=song_id).first()
            if song is None:
                raise Http404
        return reviews.Filters(station=station, song=song, unanswered=self.request.GET.get('unanswered') == '1')

    @staticmethod
    def query(filters: reviews.Filters, **changes) -> str:
        """This page's address with `changes` (None drops a filter; a new filter starts again at page 1)."""
        values = {'station': filters.station.pk if filters.station else None,
                  'song': filters.song.pk if filters.song else None,
                  'unanswered': filters.unanswered or None, 'page': None}
        values.update(changes)
        if values['unanswered'] is not None:
            values['unanswered'] = 1 if values['unanswered'] else None
        params = {name: value for name, value in values.items() if value is not None}
        return reverse('partners:reviews') + (f'?{urlencode(params)}' if params else '')


class ReviewReplyView(StationOwnerView):
    """One review and its reply's form: write, edit (a hidden reply only shows, with why)."""

    def get(self, request, pk):
        review = self.review(pk)
        return self.page(review, ReplyForm(initial={'reply': review.station_reply}))

    def post(self, request, pk):
        review = self.review(pk)
        form = ReplyForm(request.POST)
        if form.is_valid():
            first = not review.station_reply
            try:
                changed = reviews.reply(review, form.cleaned_data['reply'], request.user)
            except ReplyRefused as refused:
                form.add_error('reply', REFUSALS[refused.code])
            else:
                if changed:
                    messages.success(request, 'Am publicat răspunsul. Apare sub recenzie pe site și în aplicații '
                                              'în câteva secunde.' if first else 'Am salvat răspunsul modificat.')
                return redirect(self.back_url(review))
        return self.page(review, form, status=422)

    def review(self, pk) -> Reviews:
        self.require_owner()
        review = reviews.review_of(self.agreement, pk)
        if review is None:
            raise Http404
        return review

    def back(self) -> str:
        """The reviews list the partner came from (its filters and page), else the list."""
        found = self.request.POST.get('next') or self.request.GET.get('next') or ''
        start = reverse('partners:reviews')
        if found.startswith(start) and url_has_allowed_host_and_scheme(found, allowed_hosts=None):
            return found
        return start

    def back_url(self, review) -> str:
        return f'{self.back()}#recenzie-{review.pk}'

    def page(self, review, form, status=200):
        return self.render('partners/review_reply.html', {
            'review': review, 'form': form, 'back': self.back(), 'hidden': bool(review.station_reply_hidden_at),
            'show_station': len(rc.stations_of(self.agreement)) > 1,
        }, status=status)


class ReviewReplyDeleteView(ReviewReplyView):
    """"Ștergeți răspunsul": a confirmation, then the reply is gone from the site and the apps."""

    def get(self, request, pk):
        review = self.review(pk)
        if not review.station_reply or review.station_reply_hidden_at:
            return redirect('partners:review', pk)
        return self.render('partners/review_reply_delete.html', {
            'review': review, 'back': self.back(), 'show_station': len(rc.stations_of(self.agreement)) > 1,
        })

    def post(self, request, pk):
        review = self.review(pk)
        try:
            deleted = reviews.delete_reply(review)
        except ReplyRefused as refused:
            messages.error(request, REFUSALS[refused.code])
            return redirect('partners:review', pk)
        if deleted:
            messages.success(request, 'Am șters răspunsul. Nu mai apare pe site și în aplicații.')
        return redirect(self.back_url(review))


class ReviewEmailsView(StationOwnerView):
    """"Contul meu": the switch for the email about each new review with a message."""

    def get(self, request):
        return redirect('partners:account')

    def post(self, request):
        self.require_owner()
        form = ReviewEmailsForm(request.POST)
        wanted = form.is_valid() and form.cleaned_data['review_emails']
        reviews.set_review_emails(self.account, wanted)
        messages.success(request, 'Vă scriem pentru fiecare recenzie nouă cu mesaj.' if wanted else
                         'Nu vă mai scriem despre recenziile noi. Le vedeți în pagina Recenzii.')
        return redirect('partners:account')
