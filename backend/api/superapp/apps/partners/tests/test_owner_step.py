"""The shorter owner step (RADIO-048): the owner and, for an organization, its representative on one page, the
optional details folded away, and the password's rules ticked as one types. What is stored stays as it was with
the two pages (an owner part, then a representative part), for an organization and for a person."""
import json
import subprocess
from unittest.mock import patch

from django.contrib.auth.password_validation import CommonPasswordValidator
from django.contrib.staticfiles import finders
from django.urls import reverse

from superapp.apps.radio_crestin.models import StationOwner

from ..services import onboarding
from .helpers import OWNER, REPRESENTATIVE, PortalTestCase, station_agreement

EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'
OWNER_PAGE = 'admin:partners_start_owner'
ONE_PAGE = {'with_representative': 'on'}  # the page's hidden flag: it names the representative too
PERSON = {**OWNER, 'owner_type': 'individual', 'legal_name': 'Ana Exemplu', 'tax_id': '', 'registration_number': ''}
LEGAL = ('owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'country', 'representative_name',
         'representative_role', 'representative_phone', 'rights_info')


class OwnerStepTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.one = station_agreement('radio-unu', email='unu@exemplu.test')  # the new page
        self.two = station_agreement('radio-doi', email='doi@exemplu.test')  # the two pages, as before
        self.accounts = {self.one.pk: self.account(self.one), self.two.pk: self.account(self.two)}

    def redirects_to(self, response, name):
        self.assertRedirects(response, reverse(name), fetch_redirect_response=False)

    def start(self, agreement):
        self.agreement = agreement
        account = self.accounts[agreement.pk]
        self.client.force_login(account.user)
        return account

    def finish(self, account):
        with patch(EMAILS):
            self.redirects_to(self.accept_terms(), 'admin:partners_partnerstation_changelist')
        owner = StationOwner.objects.get(pk=account.agreement.owner_id)
        return {name: getattr(owner, name) for name in LEGAL if hasattr(owner, name)}

    def test_an_organization_and_its_representative_on_one_page_store_what_two_pages_did(self):
        one = self.start(self.one)
        self.redirects_to(self.name_owner(**REPRESENTATIVE, **ONE_PAGE), 'admin:partners_start_terms')
        one.refresh_from_db()
        self.assertEqual(onboarding.step(one), 'terms')  # the representative's step is done
        self.assertContains(self.client.get(reverse('admin:partners_start_terms')),
                            'You accept as Ana Exemplu, Președinte, on behalf of Asociația Exemplu.')

        two = self.start(self.two)
        self.redirects_to(self.name_owner(), 'admin:partners_start_representative')
        self.redirects_to(self.name_representative(), 'admin:partners_start_terms')
        two.refresh_from_db()

        self.assertEqual(one.draft, two.draft)  # the same parts, the same keys, the same values
        self.assertEqual(set(one.draft), {onboarding.OWNER, onboarding.REPRESENTATIVE})
        self.assertNotIn('with_representative', one.draft[onboarding.OWNER])
        self.start(self.one)
        stored_one = self.finish(one)
        self.start(self.two)
        stored_two = self.finish(two)
        self.assertEqual(stored_one, stored_two)
        self.assertEqual(stored_one['representative_name'], 'Ana Exemplu')

    def test_a_person_on_the_page_stores_what_it_did(self):
        one = self.start(self.one)
        self.redirects_to(self.name_owner(**PERSON, **ONE_PAGE), 'admin:partners_start_terms')
        two = self.start(self.two)
        self.redirects_to(self.name_owner(**PERSON), 'admin:partners_start_terms')  # a person had no second page
        one.refresh_from_db()
        two.refresh_from_db()
        self.assertEqual(one.draft, two.draft)
        self.assertEqual(set(one.draft), {onboarding.OWNER})
        self.start(self.one)
        stored_one = self.finish(one)
        self.start(self.two)
        self.assertEqual(stored_one, self.finish(two))

    def test_a_person_ignores_representative_fields_left_in_the_page(self):
        account = self.start(self.one)
        self.redirects_to(self.name_owner(**PERSON, **REPRESENTATIVE, **ONE_PAGE), 'admin:partners_start_terms')
        account.refresh_from_db()
        self.assertEqual(set(account.draft), {onboarding.OWNER})

    def test_an_organization_must_name_its_representative_on_the_page(self):
        self.start(self.one)
        response = self.name_owner(representative_role='Președinte', **ONE_PAGE)
        self.assertContains(response, 'Fill in this field.', count=1, status_code=422)

    def test_a_missing_choice_says_so_once(self):
        self.start(self.one)
        response = self.name_owner(owner_type='', **REPRESENTATIVE, **ONE_PAGE)
        self.assertContains(response, 'Fill in this field.', count=1, status_code=422)

    def test_the_page_asks_shortly_with_the_details_folded(self):
        self.start(self.one)
        page = self.client.get(reverse(OWNER_PAGE)).content.decode()
        self.assertIn('Who owns the stations?', page)
        self.assertIn('Why we ask: so that we may legally play your content', page)
        self.assertIn('name="with_representative"', page)
        for name in ('representative_name', 'representative_role'):
            self.assertIn(f'name="{name}"', page)
        fold = page.split('<details class="partner-fold"', 1)[1].split('</details>', 1)[0]
        for name in ('registration_number', 'address', 'country', 'representative_phone'):
            self.assertIn(f'name="{name}"', fold)
        self.assertTrue(fold.startswith('>'))  # closed on the first visit
        for name in ('legal_name', 'tax_id', 'rights_info'):
            self.assertNotIn(f'name="{name}"', fold)
        self.assertIn('partners/onboarding.css', page)
        # The rights' one plain sentence (the user approved it), above the boxes.
        sentence = page.index('Tick the licences you broadcast music with, and write their numbers if you have them')
        self.assertLess(sentence, page.index('name="rights_info"'))

    def test_a_folded_detail_with_a_problem_opens_the_fold(self):
        self.start(self.one)
        page = self.name_owner(country='', **REPRESENTATIVE, **ONE_PAGE).content.decode()
        self.assertIn('<details class="partner-fold" open>', page)


# The checklist's script (admin.js) in Node, on a page with only the password, the email and the rules: types each
# password and says which ones show the "common" rule as met, and every address asked for.
CHECKLIST_JS = """
const { script, list, passwords } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const field = (value) => ({ value, on: [], addEventListener(_, run) { this.on.push(run); } });
const fields = { password: field(""), email: field("contact@radio-unu.test") };
const rules = ["similar", "length", "common", "numeric"].map((rule) => {
  const on = new Set();
  return { dataset: { rule, min: "8" }, on, classList: { toggle: (name, yes) => (yes ? on.add(name) : on.delete(name)) } };
});
const checklist = { dataset: { for: "password", email: "email", common: "/list" }, querySelectorAll: () => rules };
global.document = { readyState: "complete", addEventListener() {}, getElementById: (id) => fields[id],
  querySelectorAll: () => [checklist] };
const asked = [];
global.fetch = async (...request) => {
  asked.push(request);
  if (list === null) throw new Error("offline");
  return { ok: true, status: 200, text: async () => list };
};
const met = () => passwords.filter((password) => {
  fields.password.value = password;
  fields.password.on.forEach((run) => run());
  return rules[2].on.has("is-met");
});
(0, eval)(script);
const before = met();
setTimeout(() => console.log(JSON.stringify({ before, after: met(), asked })), 0);
"""


class PasswordRulesTests(PortalTestCase):
    def common_rule(self, passwords, served=None):
        with open(finders.find('partners/admin.js'), encoding='utf-8') as script:
            page = {'script': script.read(), 'list': served, 'passwords': passwords}
        run = subprocess.run(['node', '-e', CHECKLIST_JS], input=json.dumps(page), capture_output=True, text=True,
                             timeout=60, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_a_password_the_server_finds_too_common_never_ticks_the_common_rule(self):
        response = self.client.get(reverse('admin:partners_common_passwords'))  # nobody is signed in yet
        self.assertEqual(response.status_code, 200)
        self.assertIn('max-age', response['Cache-Control'])
        refused = sorted(CommonPasswordValidator().passwords)
        for password in ('password123', 'football', 'sunshine1', 'password'):
            self.assertIn(password, refused)
        uncommon = ['munte-verde-42', 'Lumina din zori']
        typed = [*refused, *(p.upper() for p in refused if p.isascii()), *(f' {p}  ' for p in refused), *uncommon]
        result = self.common_rule(typed, response.content.decode())
        self.assertEqual(result['after'], uncommon)
        # Only the list is asked for, once: no password goes anywhere.
        self.assertEqual(result['asked'], [['/list']])
        # Until the list is here, or without it, nothing is promised.
        self.assertEqual(result['before'], [])
        self.assertEqual(self.common_rule(uncommon)['after'], [])

    def test_the_sign_up_lists_the_password_rules_to_tick(self):
        agreement = station_agreement('radio-unu')
        page = self.client.get(reverse('admin:partners_access', args=[agreement.code])).content.decode()
        rules = page.split('data-password-rules', 1)[1].split('</ul>', 1)[0]
        self.assertEqual(rules.count('data-rule='), 4)
        for key in ('similar', 'length', 'common', 'numeric'):
            self.assertIn(f'data-rule="{key}"', rules)
        self.assertIn('data-min="8"', rules)
        self.assertIn(f'data-common="{reverse("admin:partners_common_passwords")}"', rules)
        self.assertIn('partners/onboarding.css', page)
