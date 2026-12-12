"""The partner widgets (radio_crestin/widgets/): what their fields clean to, and the HTML their script reads."""
import re
from io import BytesIO

from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.test import SimpleTestCase
from django.utils.datastructures import MultiValueDict
from PIL import Image

from ..services import agreement_artwork, agreements
from ..widgets import LogoField, RightsField, StreamUrlField, WhatsAppField
from ..widgets import rights


def picture(size=(1600, 900), fmt='PNG', mode='RGBA'):
    image = Image.new(mode, size, (200, 40, 40, 255) if mode == 'RGBA' else (200, 40, 40))
    out = BytesIO()
    image.save(out, format=fmt)
    content_type = 'image/png' if fmt == 'PNG' else 'image/jpeg'
    return SimpleUploadedFile(f'logo.{fmt.lower()}', out.getvalue(), content_type=content_type)


class PartnerForm(forms.Form):
    logo = LogoField(required=False)
    stream_url = StreamUrlField(required=False)
    phone = forms.CharField(required=False)
    whatsapp = WhatsAppField(phone_field='phone')

    def __init__(self, *args, current_url='', pending_url='', **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['logo'].widget.show(subject='Radio Test', current_url=current_url, pending_url=pending_url)


def posted(files=None, **data):
    """The form bound to a POST: `logo__discard` posts `logo-discard`."""
    query = QueryDict(mutable=True)
    for key, value in data.items():
        query[key.replace('__', '-')] = value
    return PartnerForm(data=query, files=MultiValueDict(files or {}))


class LogoFieldTests(SimpleTestCase):
    def test_a_big_picture_comes_out_a_square_png_of_1024(self):
        form = posted({'logo': [picture((2000, 1200))]})
        self.assertTrue(form.is_valid(), form.errors)
        with Image.open(form.cleaned_data['logo']) as saved:
            self.assertEqual((saved.format, saved.size), ('PNG', (1024, 1024)))

    def test_the_editors_png_and_a_jpeg_are_taken(self):
        for upload in (picture((1024, 1024)), picture((800, 600), fmt='JPEG', mode='RGB')):
            form = posted({'logo': [upload]})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertTrue(form.cleaned_data['logo'].name.endswith('.png'))

    def test_too_small(self):
        form = posted({'logo': [picture((150, 400))]})
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors.as_data()['logo'][0].code, 'too_small')
        self.assertIn('200 × 200', form.errors['logo'][0])

    def test_not_an_image(self):
        upload = SimpleUploadedFile('logo.png', b'<svg xmlns="http://www.w3.org/2000/svg"/>', content_type='image/png')
        form = posted({'logo': [upload]})
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors.as_data()['logo'][0].code, 'invalid_image')
        self.assertIn('PNG, JPG or WebP', form.errors['logo'][0])

    def test_too_big(self):
        upload = SimpleUploadedFile('logo.png', b'\0' * (agreement_artwork.MAX_UPLOAD_BYTES + 1),
                                    content_type='image/png')
        form = posted({'logo': [upload]})
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors.as_data()['logo'][0].code, 'too_large')
        self.assertIn('10 MB', form.errors['logo'][0])

    def test_nothing_sent_is_none_and_dropping_the_pending_logo_is_false(self):
        form = posted(stream_url='')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data['logo'])
        form = posted(logo__discard='1')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIs(form.cleaned_data['logo'], False)
        self.assertIn('logo', form.changed_data)

    def test_a_form_back_with_errors_keeps_the_pending_logo_dropped(self):
        query = QueryDict('logo-discard=1&whatsapp=abc')
        form = PartnerForm(data=query, files=MultiValueDict(), current_url='https://cdn.example.test/logo.png',
                           pending_url='/pending.png')
        self.assertFalse(form.is_valid())
        html = str(form['logo'])
        self.assertRegex(html, r'name="logo-discard"[^>]*checked')
        self.assertIn('src="https://cdn.example.test/logo.png"', html)  # the current one shows again
        self.assertIn('Square, at least 512 pixels.', html)

    def test_a_new_picture_wins_over_dropping(self):
        form = posted({'logo': [picture()]}, logo__discard='1')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.cleaned_data['logo'])


class StreamUrlFieldTests(SimpleTestCase):
    def clean(self, value):
        return StreamUrlField().clean(value)

    def test_the_scheme_is_added_and_spaces_go(self):
        self.assertEqual(self.clean('  stream.radio.ro/live '), 'https://stream.radio.ro/live')
        self.assertEqual(self.clean('http://radio.ro:8000/stream.mp3'), 'http://radio.ro:8000/stream.mp3')
        self.assertEqual(self.clean('https://hls.radiocrestin.ro/hls/x/index.m3u8'),
                         'https://hls.radiocrestin.ro/hls/x/index.m3u8')

    def test_only_http_and_https_addresses(self):
        for value in ('ftp://radio.ro/live', 'javascript:alert(1)', 'https://radio .ro/live', 'not an address',
                      'rtmp://radio.ro/live'):
            with self.subTest(value=value), self.assertRaises(forms.ValidationError) as caught:
                self.clean(value)
            self.assertEqual(caught.exception.error_list[0].code, 'invalid')

    def test_at_most_500_characters(self):
        with self.assertRaises(forms.ValidationError) as caught:
            self.clean('https://radio.ro/' + 'a' * 490)
        self.assertEqual(caught.exception.error_list[0].code, 'max_length')
        self.assertIn('500', caught.exception.messages[0])

    def test_required_and_optional(self):
        with self.assertRaises(forms.ValidationError):
            self.clean('')
        self.assertEqual(StreamUrlField(required=False).clean('  '), '')

    def test_the_same_rules_as_the_update_pages_api(self):
        for value in ('radio.ro/live', 'https://radio.ro/live;', 'ftp://x.ro', 'https://', 'radio'):
            answer = agreements.Answer()
            api = agreements._read({'stream_url': value}, {'stream_url': (500, 'url')}, '', answer)
            try:
                ours, error = self.clean(value), None
            except forms.ValidationError:
                ours, error = None, 'invalid_url'
            with self.subTest(value=value):
                self.assertEqual(error, answer.errors.get('stream_url'))
                if not error:
                    self.assertEqual(ours, api['stream_url'])


class WhatsAppFieldTests(SimpleTestCase):
    def test_ticked_it_is_the_phones_number(self):
        form = posted(phone='0712 345 678', whatsapp='', whatsapp__same='1')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['whatsapp'], '0712 345 678')
        self.assertIs(type(form.cleaned_data['whatsapp']), str)

    def test_ticked_the_phones_errors_stay_the_phones(self):
        form = posted(phone='abc', whatsapp='0712 345 678', whatsapp__same='1')
        self.assertNotIn('whatsapp', form.errors)

    def test_its_own_number_has_the_phone_rules(self):
        form = posted(phone='', whatsapp='0712 345 678')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['whatsapp'], '0712 345 678')
        for value in ('abc', '123', '+40 7' + '1' * 20):
            with self.subTest(value=value):
                self.assertIn('whatsapp', posted(whatsapp=value).errors)

    def test_the_box_starts_ticked_when_whatsapp_is_the_phone(self):
        html = str(PartnerForm(initial={'phone': '0712345678', 'whatsapp': '0712345678'})['whatsapp'])
        self.assertRegex(html, r'name="whatsapp-same"[^>]*checked')
        html = str(PartnerForm(initial={'phone': '0712345678', 'whatsapp': '0799999999'})['whatsapp'])
        self.assertNotRegex(html, r'name="whatsapp-same"[^>]*checked')

    def test_a_form_back_with_errors_keeps_the_box(self):
        form = posted(phone='0712 345 678', whatsapp__same='1', stream_url='ftp://x')
        self.assertFalse(form.is_valid())
        self.assertRegex(str(form['whatsapp']), r'name="whatsapp-same"[^>]*checked')
        form = posted(phone='0712 345 678', whatsapp='0712 345 678', stream_url='ftp://x')
        self.assertNotRegex(str(form['whatsapp']), r'name="whatsapp-same"[^>]*checked')


INLINE_HANDLER = re.compile(r'\son[a-z]+\s*=', re.I)


class WidgetHtmlTests(SimpleTestCase):
    def render(self, **kwargs):
        form = PartnerForm(initial={'stream_url': 'https://radio.ro/live', 'phone': '0712345678'}, **kwargs)
        return form, {name: str(form[name]) for name in ('logo', 'stream_url', 'whatsapp')}

    def test_no_inline_script_handler_or_style(self):
        form, html = self.render(current_url='https://cdn.example.test/logo.png', pending_url='/pending.png')
        for name, markup in html.items():
            with self.subTest(name=name):
                self.assertNotIn('<script', markup)
                self.assertIsNone(INLINE_HANDLER.search(markup))
                self.assertNotIn('style=', markup)
                self.assertNotRegex(markup, r'#[0-9a-fA-F]{3,6}\b')
        self.assertIn('radio_crestin/widgets/widgets.js', str(form.media))
        self.assertNotIn('defer', str(form.media))  # it must register before Alpine starts

    def test_unfold_file_name_helper_writes_into_the_logo_s_own_sink(self):
        """Unfold's app.js sets the first input[type=text] three parents above a file input to the file's name."""
        from html.parser import HTMLParser

        html = LogoField().widget.render('artwork', None, attrs={'id': 'id_artwork'})

        class Tree(HTMLParser):
            def __init__(self):
                super().__init__()
                self.stack, self.found = [], None

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                node = {'tag': tag, 'attrs': attrs, 'texts': []}
                for ancestor in self.stack:
                    if tag == 'input' and attrs.get('type') == 'text':
                        ancestor['texts'].append(attrs)
                if tag == 'input' and attrs.get('type') == 'file':
                    self.found = list(self.stack)
                if tag not in ('input', 'img', 'br', 'meta', 'link'):
                    self.stack.append(node)

            def handle_endtag(self, tag):
                if self.stack and self.stack[-1]['tag'] == tag:
                    self.stack.pop()

        tree = Tree()
        tree.feed(html)
        third_parent = tree.found[-3]
        self.assertIn('rc-logo', third_parent['attrs'].get('class', ''))
        first_text = third_parent['texts'][0]
        self.assertIn('rc-logo-sink', first_text.get('class', ''))
        self.assertIn('disabled', first_text)
        self.assertNotIn('name', first_text)

    def test_logo_carries_what_its_script_reads(self):
        _, html = self.render(current_url='https://cdn.example.test/logo.png', pending_url='/pending.png')
        logo = html['logo']
        for attribute in ('x-data="rcLogoField"', 'data-current="https://cdn.example.test/logo.png"',
                          'data-pending="/pending.png"', 'data-side="1024"', 'data-min-side="200"',
                          'data-text-too-small=', 'data-text-not-image=', 'x-ref="file"', 'x-ref="dialog"',
                          'x-ref="canvas"', 'name="logo-discard"', 'accept="image/png,image/jpeg,image/webp"'):
            self.assertIn(attribute, logo)
        self.assertIn('src="/pending.png"', logo)  # the logo waiting for review shows
        self.assertIn('Logo of Radio Test', logo)
        self.assertNotIn(' required', logo)

    def test_logo_without_pictures(self):
        _, html = self.render()
        self.assertNotIn('name="logo-discard"', html['logo'])
        self.assertIn('Choose the logo', html['logo'])

    def test_stream_url_carries_what_its_script_reads(self):
        _, html = self.render()
        stream = html['stream_url']
        for attribute in ('x-data="rcStreamField"', 'data-delay="3000"', 'data-timeout="10000"',
                          'data-hls="/static/radio_crestin/vendor/hls/hls.min.js"', 'x-ref="input"',
                          'x-ref="play"', 'x-ref="status"', 'id="id_stream_url_status"',
                          'aria-describedby="id_stream_url_status"', 'inputmode="url"', 'type="text"',
                          'value="https://radio.ro/live"', 'maxlength="500"'):
            self.assertIn(attribute, stream)

    def test_whatsapp_names_its_phone_field(self):
        form = PartnerForm(prefix='owner')
        html = str(form['whatsapp'])
        self.assertIn('data-phone="owner-phone"', html)
        self.assertIn('name="owner-whatsapp-same"', html)
        self.assertIn('x-data="rcWhatsAppField"', html)


class StreamCheckPolicyTests(SimpleTestCase):
    """Only a page that checks a stream address in the browser may fetch from any https host and play blob: media."""

    def test_the_site_wide_policy_stays_strict(self):
        from django.conf import settings
        self.assertNotIn('https:', settings.SECURE_CSP.get('connect-src', []))
        self.assertNotIn('blob:', settings.SECURE_CSP.get('media-src', []))

    def test_a_stream_check_page_adds_them_to_the_sites_policy(self):
        from django.conf import settings
        from django.http import HttpResponse
        from superapp.apps.radio_crestin.widgets import allow_stream_checks
        policy = allow_stream_checks(HttpResponse())._csp_config
        self.assertIn('https:', policy['connect-src'])
        self.assertIn('blob:', policy['media-src'])
        self.assertEqual(policy['script-src'], list(settings.SECURE_CSP['script-src']))


class RightsForm(forms.Form):
    rights_info = RightsField()

    def __init__(self, *args, kind='station', **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['rights_info'].set_kind(kind)


def rights_posted(*ticked, kind='station', **data):
    query = QueryDict(mutable=True)
    query.setlist('rights_info', list(ticked))
    for key, value in data.items():
        query[f'rights_info-{key}'] = value
    return RightsForm(data=query, kind=kind)


class RightsFieldTests(SimpleTestCase):
    def test_the_choices_are_kept_as_text_that_reads_back_into_them(self):
        form = rights_posted('ucmr_ada', 'upfr', 'other', ucmr_ada=' nr.  123/2025 ', upfr='',
                             credidam='not ticked: dropped', other='Contract cu artiștii')
        self.assertTrue(form.is_valid(), form.errors)
        text = form.cleaned_data['rights_info']
        self.assertEqual(text, 'UCMR-ADA: nr. 123/2025\nUPFR\nAltele: Contract cu artiștii')
        back = rights.read(text)
        self.assertEqual((back.ticked, back.details['ucmr_ada'], back.details['other']),
                         (('ucmr_ada', 'upfr', 'other'), 'nr. 123/2025', 'Contract cu artiștii'))
        self.assertEqual(rights.read(rights.write(rights.read('Difuzăm doar conținut propriu'))).ticked,
                         ('own_content',))

    def test_an_older_free_text_reads_as_other(self):
        old = rights.read('UCMR-ADA nr. 5/2019, CREDIDAM nr. 7')
        self.assertEqual((old.ticked, old.details['other']), (('other',), 'UCMR-ADA nr. 5/2019, CREDIDAM nr. 7'))

    def test_what_it_refuses(self):
        self.assertEqual(rights_posted().errors['rights_info'], ['Choose at least one option.'])
        self.assertEqual(rights_posted('other', other=' ').errors['rights_info'],
                         ['Write which other rights or licences.'])
        self.assertIn('“We broadcast only our own content” leaves the other options out',
                      rights_posted('own_content', 'upfr').errors['rights_info'][0])
        self.assertIn('at most 80 characters', rights_posted('upfr', upfr='1' * 81).errors['rights_info'][0])

    def test_a_form_with_an_error_keeps_what_was_ticked_and_typed(self):
        html = str(rights_posted('credidam', 'own_content', credidam='nr. 9/2024')['rights_info'])
        self.assertIn('value="credidam" id="id_rights_info_1" checked', html)
        self.assertIn('value="own_content" id="id_rights_info_4" checked', html)
        self.assertIn('name="rights_info-credidam" value="nr. 9/2024"', html)
        self.assertIn('x-data="rcRights"', html)
        self.assertIn('<div class="rc-rights-detail" x-show="has(\'credidam\')">', html)
        unbound = str(RightsForm(initial={'rights_info': 'CREDIDAM: nr. 1/2020'})['rights_info'])
        self.assertIn('name="rights_info-credidam" value="nr. 1/2020"', unbound)
        self.assertIn('aria-label="CREDIDAM licence or contract number (optional)"', unbound)
        self.assertIn('data-alone="own_content"', unbound)

    def test_a_producer_has_its_own_choices(self):
        form = rights_posted('own_rights', 'label', kind='producer', label=' Elim  Music ')
        self.assertTrue(form.is_valid(), form.errors)
        text = form.cleaned_data['rights_info']
        self.assertEqual(text, 'Dețin drepturile asupra melodiilor trimise\nPrin casa de discuri sau distribuitor: Elim Music')
        self.assertEqual(rights.read(text, 'producer').ticked, ('own_rights', 'label'))
        self.assertEqual(rights_posted('label', kind='producer').errors['rights_info'],
                         ["Write the record label's or distributor's name."])
        self.assertEqual(rights_posted('upfr', kind='producer').errors['rights_info'], ['Choose at least one option.'])
        # A station's line in a producer's answer, or the other way round, reads as "Altele".
        self.assertEqual(rights.read('UPFR: nr. 1', 'producer').details['other'], 'UPFR: nr. 1')
        html = str(RightsForm(kind='producer')['rights_info'])
        self.assertIn('I hold the rights to the songs I send', html)
        self.assertNotIn('UCMR-ADA', html)
