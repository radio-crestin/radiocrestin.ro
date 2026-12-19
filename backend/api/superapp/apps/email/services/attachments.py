"""Storing attachments as opaque bytes, and recognising the few image types safe to show inline."""
import os
import re
import unicodedata

from django.core.files.base import ContentFile

from ..models import Attachment

# Magic bytes of the raster images shown inline. Anything else, SVG included, is only ever downloaded.
IMAGE_SIGNATURES = (
    (b'\x89PNG\r\n\x1a\n', 'image/png'),
    (b'\xff\xd8\xff', 'image/jpeg'),
    (b'GIF87a', 'image/gif'),
    (b'GIF89a', 'image/gif'),
)


def image_type(head: bytes) -> str:
    for signature, kind in IMAGE_SIGNATURES:
        if head.startswith(signature):
            return kind
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image/webp'
    return ''


def safe_filename(name: str) -> str:
    """A display name with no path, control characters or quotes."""
    name = unicodedata.normalize('NFC', os.path.basename((name or '').replace('\\', '/')))
    name = re.sub(r'[\x00-\x1f\x7f"<>|:*?]+', '_', name).strip(' .')
    return name[:200] or 'attachment'


def save(email_obj, *, filename: str, content: bytes, content_type: str = '', content_id: str = '',
         is_inline: bool = False) -> Attachment:
    attachment = Attachment(
        email=email_obj, filename=safe_filename(filename), content_type=(content_type or '')[:127],
        size=len(content), image_type=image_type(content[:16]), content_id=(content_id or '')[:255],
        is_inline=is_inline,
    )
    attachment.file.save('attachment', ContentFile(content), save=False)
    attachment.save()
    return attachment


def copy(attachment: Attachment, to_email) -> Attachment:
    with attachment.file.open('rb') as handle:
        content = handle.read()
    return save(to_email, filename=attachment.filename, content=content, content_type=attachment.content_type,
                content_id=attachment.content_id, is_inline=attachment.is_inline)


def delete_all(email_obj) -> None:
    for attachment in email_obj.attachments.all():
        attachment.file.delete(save=False)
        attachment.delete()
