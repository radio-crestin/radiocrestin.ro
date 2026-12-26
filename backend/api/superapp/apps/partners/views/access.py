"""The mailed link, /portal/acces/<code>/ (admin:partners_access): the first time it sets the password of the
partner's login (made at the invite: services/accounts.py) and opens the admin, where the first steps wait; once the
password is set it only opens the admin's sign-in page, so a forwarded link can't take the account over. Unknown codes answer 404 and count toward a per-IP
limit, like the agreements' API. Its pages are the admin's account pages (the sign-in card: templates/partners/access/),
for a visitor who isn't signed in yet. The old address, /parteneri/acces/<code>/, sends here (`old_link`)."""
from allauth.account.internal.flows.login import record_authentication
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.password_validation import CommonPasswordValidator, get_default_password_validators
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.views import View
from django.views.decorators.cache import cache_control, never_cache
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_safe
from django_ratelimit.core import get_usage

from superapp.apps.radio_crestin.models import Agreement, AgreementKind
from superapp.apps.radio_crestin.services import agreements
from superapp.apps.radio_crestin.utils.client_request import client_ip, safe_ip

from .. import access
from ..forms import PartnerPasswordForm
from ..models import PartnerAccount
from ..services import accounts, onboarding, terms

CODE_LENGTH = (6, 32)
REQUEST_RATE = ('partners-access-ip', '60/h')
# Shared with the agreements' API: a code guessed here or there counts once against the same limit.
MISS_RATE = ('agreement-miss', '20/h')
NO_CACHE = 'private, no-store'
LOGIN_BACKEND = 'django.contrib.auth.backends.ModelBackend'
LINK = 'partners/access/link.html'


@require_safe
@gzip_page
@cache_control(public=True, max_age=24 * 60 * 60)
def common_passwords(request):
    """The passwords the server refuses as too common, one a line: the validators' own list (Django's, about 20,000),
    so the sign-up's checklist (admin.js) says what the server will, with no password sent to ask."""
    passwords = set()
    for validator in get_default_password_validators():
        if isinstance(validator, CommonPasswordValidator):
            passwords |= validator.passwords
    return HttpResponse('\n'.join(sorted(passwords)), content_type='text/plain; charset=utf-8')


def old_link(request, code):
    """/parteneri/acces/<code>/, the address of emails sent before the move: the same page in the admin."""
    return _private(redirect('admin:partners_access', code=code))


def no_store(response):
    """A partner's page: never cached, never indexed."""
    response['Cache-Control'] = NO_CACHE
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


def sign_in_url() -> str:
    """The admin's sign-in page (allauth's), back to the admin afterwards."""
    return f"{reverse('account_login')}?next={reverse('admin:index')}"


def signed_in_to_admin():
    return redirect('admin:index')


def is_staff(request) -> bool:
    """Signed in as staff (partners sign in to the admin too, as staff: not them)."""
    return request.user.is_authenticated and request.user.is_staff and not access.is_partner(request.user)


def _usage(request, group: str, ip: str, rate: str, increment: bool) -> dict:
    return get_usage(request, group=group, key=lambda *_: ip, rate=rate, increment=increment) or {}


def _limited(request, ip: str) -> bool:
    asked = _usage(request, REQUEST_RATE[0], ip, REQUEST_RATE[1], increment=True)
    missed = _usage(request, MISS_RATE[0], ip, MISS_RATE[1], increment=False)
    return bool(asked and asked['count'] > asked['limit']) or bool(missed and missed['count'] >= missed['limit'])


def _private(response):
    # The address holds the code: never sent to another site as a referrer, never cached. same-origin, not
    # no-referrer: with that the browser posts "Origin: null" and Django's CSRF check refuses the form.
    response['Referrer-Policy'] = 'same-origin'
    return no_store(response)


@method_decorator(never_cache, name='dispatch')
@method_decorator(sensitive_post_parameters('new_password1', 'new_password2'), name='dispatch')
class AccessView(View):
    def dispatch(self, request, code):
        ip = safe_ip(client_ip(request)) or 'unknown'
        if _limited(request, ip):
            return _private(render(request, LINK, {'problem': 'rate_limited'}, status=429))
        agreement = None
        if code.isalnum() and code.islower() and CODE_LENGTH[0] <= len(code) <= CODE_LENGTH[1]:
            agreement = Agreement.objects.select_related('owner').filter(code=code).first()
        if agreement is None:
            _usage(request, MISS_RATE[0], ip, MISS_RATE[1], increment=True)
            return _private(render(request, LINK, {'problem': 'not_found'}, status=404))
        self.agreement = agreement
        return _private(super().dispatch(request, code))

    def get(self, request, code):
        if is_staff(request):
            return self.staff_notice(request)
        agreements.mark_opened(self.agreement)
        return self.answer(request, self.form())

    def post(self, request, code):
        if is_staff(request):
            return self.staff_notice(request)
        form = self.form(request.POST)
        if not form.is_valid():
            return self.answer(request, form)
        try:
            account = accounts.activate(self.agreement, form.cleaned_data['new_password1'], form.cleaned_data['email'])
        except accounts.AccountRefused as refused:
            if refused.code == 'email_taken':
                form.add_error('email', gettext('This address already has an account: sign in with it, or use '
                                                'another.'))
            return self.answer(request, form)
        if request.user.is_authenticated:
            logout(request)
        login(request, account.user, backend=LOGIN_BACKEND)
        record_authentication(request, account.user, method='password', email=account.user.email)
        accounts.session_id(request)
        return signed_in_to_admin()

    def staff_notice(self, request):
        """Someone of the team opened it (the admin's "Open its link"): only the partner sets its password, so the
        page says where the login stands instead, and the link doesn't count as opened."""
        return render(request, LINK, {
            'problem': 'staff', 'agreement': self.agreement, 'signs_in': accounts.has_login(self.agreement),
            'left': terms.left_since_invited(self.agreement),
        })

    def form(self, data=None):
        return PartnerPasswordForm(get_user_model()(email=accounts.link_email(self.agreement)), data)

    def answer(self, request, form):
        """The password form, or why there is none: its password is set (sign in), the partner deleted its account (or
        rejected the terms, before 2026-12-11), no address, or the address belongs to another account."""
        problem = accounts.refusal(self.agreement)
        if problem == 'exists':
            account = PartnerAccount.objects.filter(agreement=self.agreement).first()
            if request.user.is_authenticated and account is not None and request.user.pk == account.user_id:
                return signed_in_to_admin()
            return redirect(sign_in_url())
        if problem:
            return render(request, LINK, {'problem': problem, 'agreement': self.agreement})
        from .onboarding import stepper

        name = self.agreement.owner.name if self.agreement.owner_id else self.agreement.title
        if self.agreement.kind == AgreementKind.STATION:
            summary = gettext("For %(name)s. With this account you keep your stations' details current and see the "
                              "terms you accepted. Next time, sign in at admin.radiocrestin.ro with your email address "
                              "and password.") % {'name': name}
        else:
            summary = gettext('For %(name)s. With this account you keep your details current and see the terms you '
                              'accepted. Next time, sign in at admin.radiocrestin.ro with your email address and '
                              'password.') % {'name': name}
        return render(request, 'partners/access/set_password.html', {
            'form': form, 'title': gettext('Create your account'), 'summary': summary,
            'steps': stepper(self.agreement.kind, onboarding.PASSWORD),
        })
