"""The account pages (sign in, password reset: allauth's, in the admin theme's card, superapp/templates/components/):
the tab says whose page it is, the way back to the sign-in and whom to write to are below the card, and "Signed in
as" names the person as people write a name."""
import re

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

PASSWORD = 'Ceva-lung-si-greu-42'  # a test value only  gitleaks:allow


def title(response) -> str:
    found = re.search(r'<title>(.*?)</title>', response.content.decode(), re.S)
    return ' '.join(found.group(1).split())  # as a browser shows it


class AccountPagesTests(TestCase):
    def test_each_tab_names_the_site(self):
        self.assertEqual(title(self.client.get(reverse('account_login'))), 'Sign In | Radio Creștin')
        self.assertEqual(title(self.client.get(reverse('account_reset_password'))), 'Password Reset | Radio Creștin')

    def test_the_reset_leads_back_to_the_sign_in_and_to_us(self):
        response = self.client.get(reverse('account_reset_password'))
        self.assertContains(response, f'href="{reverse("account_login")}">Back to sign in</a>', html=False)
        self.assertContains(response, 'href="mailto:contact@radiocrestin.ro"')

    def test_the_sign_in_has_no_way_back_to_itself(self):
        response = self.client.get(reverse('account_login'))
        self.assertNotContains(response, 'Back to sign in')
        self.assertContains(response, 'href="mailto:contact@radiocrestin.ro"')

    def test_signed_in_as_the_name_as_people_write_it(self):
        user = get_user_model().objects.create_user(email='ana@exemplu.test', password=PASSWORD)
        get_user_model().objects.filter(pk=user.pk).update(
            first_name='Ana', last_name='Exemplu', is_staff=True, email_verified=timezone.now())
        response = self.client.post(reverse('account_login'), {'login': 'ana@exemplu.test', 'password': PASSWORD},
                                    follow=True)
        self.assertIn('Successfully signed in as Ana Exemplu.', [str(message) for message in response.context['messages']])
