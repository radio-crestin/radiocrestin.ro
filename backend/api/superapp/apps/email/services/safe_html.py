"""Email HTML made safe to show and to send: a short allowlist of tags, no styles, scripts or images.

Incoming mail is shown as its plain text when it has one; its HTML only when it has nothing else, and
then only through `incoming`. What the team writes keeps bold, italic and line breaks (`composed`).
"""
import re
from html import unescape

import nh3
from bs4 import BeautifulSoup

INCOMING_TAGS = {
    'a', 'b', 'blockquote', 'br', 'div', 'em', 'i', 'li', 'ol', 'p', 'pre', 'strong', 'u', 'ul',
}
COMPOSED_TAGS = {'b', 'blockquote', 'br', 'div', 'em', 'i', 'p', 'strong', 'u'}
# Their content goes too, not only the tag.
DROPPED_WITH_CONTENT = {'script', 'style', 'title', 'head', 'template', 'noscript', 'iframe', 'object', 'svg', 'math'}


def incoming(html: str) -> str:
    """Received HTML reduced to text formatting and links that open apart from the admin."""
    return nh3.clean(
        html or '',
        tags=INCOMING_TAGS,
        clean_content_tags=DROPPED_WITH_CONTENT,
        attributes={'a': {'href'}},
        url_schemes={'http', 'https', 'mailto'},
        link_rel='noopener noreferrer nofollow',
        set_tag_attribute_values={'a': {'target': '_blank'}},
        strip_comments=True,
    )


def composed(html: str) -> str:
    """What the editor sent, as bold, italic, paragraphs and quotes only."""
    return nh3.clean(
        html or '',
        tags=COMPOSED_TAGS,
        clean_content_tags=DROPPED_WITH_CONTENT,
        attributes={},
        strip_comments=True,
    ).strip()


def to_text(html: str) -> str:
    """Plain text of an HTML body: paragraphs and line breaks kept, quotes marked with '>'."""
    if not html:
        return ''
    soup = BeautifulSoup(html, 'html.parser')
    for tag in soup.find_all(list(DROPPED_WITH_CONTENT)):
        tag.decompose()
    for quote in soup.find_all('blockquote'):
        lines = quote.get_text('\n').strip().splitlines()
        quote.replace_with('\n' + '\n'.join(f'> {line}' for line in lines) + '\n')
    for tag in soup.find_all('br'):
        tag.replace_with('\n')
    for tag in soup.find_all(['p', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6']):
        tag.append('\n')
    text = unescape(soup.get_text())
    text = re.sub(r'[ \t]+\n', '\n', text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def text_to_html(text: str) -> str:
    """Plain text as safe HTML paragraphs, for the HTML part of an email the team writes as text."""
    from django.utils.html import escape, linebreaks
    return linebreaks(escape(text or ''))
