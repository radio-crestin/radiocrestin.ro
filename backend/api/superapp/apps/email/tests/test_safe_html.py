from django.test import SimpleTestCase

from superapp.apps.email.services import safe_html
from superapp.apps.email.services.attachments import image_type, safe_filename


class IncomingHtmlTests(SimpleTestCase):
    def test_scripts_styles_and_handlers_are_gone(self):
        html = ('<p onclick="steal()">Hi <b>there</b></p><script>alert(1)</script><style>p{}</style>'
                '<img src="https://tracker.example/p.gif" onerror="x()"><iframe src="https://evil"></iframe>'
                '<svg><script>alert(2)</script></svg><form action="/x"><input name="a"></form>')
        cleaned = safe_html.incoming(html)
        self.assertEqual(cleaned, '<p>Hi <b>there</b></p>')

    def test_links_keep_only_safe_schemes_and_open_apart(self):
        cleaned = safe_html.incoming('<a href="javascript:alert(1)">x</a> <a href="https://ok.example" style="color:red">ok</a>')
        self.assertNotIn('javascript', cleaned)
        self.assertNotIn('style', cleaned)
        self.assertIn('href="https://ok.example"', cleaned)
        self.assertIn('target="_blank"', cleaned)
        self.assertIn('noopener', cleaned)

    def test_composed_keeps_only_bold_italic_and_paragraphs(self):
        cleaned = safe_html.composed('<p>a <b>b</b> <i>c</i> <a href="https://x">d</a> <span style="x">e</span></p>'
                                     '<img src=x onerror=alert(1)>')
        self.assertEqual(cleaned, '<p>a <b>b</b> <i>c</i> d e</p>')

    def test_text_of_html(self):
        text = safe_html.to_text('<p>One</p><p>Two<br>Three</p><blockquote>quoted</blockquote><script>no()</script>')
        self.assertEqual(text, 'One\nTwo\nThree\n\n> quoted')


class AttachmentSafetyTests(SimpleTestCase):
    def test_only_real_raster_images_are_images(self):
        self.assertEqual(image_type(b'\x89PNG\r\n\x1a\n....'), 'image/png')
        self.assertEqual(image_type(b'\xff\xd8\xff\xe0'), 'image/jpeg')
        self.assertEqual(image_type(b'RIFF\x00\x00\x00\x00WEBPVP8 '), 'image/webp')
        self.assertEqual(image_type(b'<svg xmlns="http://www.w3.org/2000/svg">'), '')
        self.assertEqual(image_type(b'<html><script>'), '')

    def test_filenames_lose_paths_and_control_characters(self):
        self.assertEqual(safe_filename('../../etc/passwd'), 'passwd')
        self.assertEqual(safe_filename('C:\\temp\\a"b\r\n.pdf'), 'a_b_.pdf')
        self.assertEqual(safe_filename(''), 'attachment')
