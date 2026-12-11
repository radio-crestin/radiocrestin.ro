"""The first steps after the password: (b) the terms, (c) who owns it and who represents it (services/onboarding.py
decides which one a partner is on)."""
from django.shortcuts import redirect

from ..forms import OwnershipForm, TermsForm
from ..services import answers, evidence, onboarding, terms
from .base import PartnerView

STEPS = (('password', 'Parola'), (onboarding.TERMS, 'Termenii'), (onboarding.OWNERSHIP, 'Titularul'))


def steps_context(current: str) -> list[dict]:
    names = [name for name, _label in STEPS]
    return [{'label': label, 'done': names.index(name) < names.index(current), 'current': name == current,
             'number': index + 1} for index, (name, label) in enumerate(STEPS)]


class TermsStepView(PartnerView):
    step = onboarding.TERMS

    def get(self, request):
        return self.page(self.form())

    def post(self, request):
        form = self.form(request.POST)
        version = terms.current(self.agreement.kind)
        if version is None or not form.is_valid():
            return self.page(form)
        terms.accept(self.agreement, version, evidence.from_request(request), form.ticked())
        return redirect('partners:onboarding_ownership')

    def form(self, data=None):
        version = terms.current(self.agreement.kind)
        return TermsForm(terms.consents_for(self.agreement, version) if version else [], data)

    def page(self, form):
        return self.render('partners/onboarding_terms.html', {
            'form': form, 'version': terms.current(self.agreement.kind), 'steps': steps_context(onboarding.TERMS),
        })


class OwnershipStepView(PartnerView):
    """Step (c) during onboarding; afterwards the same form is "Titularul" in the account (OwnershipView)."""

    step = onboarding.OWNERSHIP
    template = 'partners/onboarding_ownership.html'

    def get(self, request):
        return self.page(OwnershipForm(initial=self.initial(), account_email=request.user.email))

    def post(self, request):
        form = OwnershipForm(request.POST, account_email=request.user.email)
        if not form.is_valid():
            return self.page(form)
        answers.save_ownership(self.agreement, form.cleaned_data, evidence.from_request(request))
        return self.done()

    def done(self):
        return redirect('partners:home')

    def initial(self) -> dict:
        values = answers.legal_values(self.agreement)
        values['country'] = values.get('country') or 'România'
        return values

    def page(self, form):
        return self.render(self.template, {'form': form, 'steps': steps_context(onboarding.OWNERSHIP)})


class OwnershipView(OwnershipStepView):
    step = None
    template = 'partners/ownership.html'

    def done(self):
        from django.contrib import messages

        messages.success(self.request, 'Am salvat datele titularului.')
        return redirect('partners:account')
