"""Images that fall back to a placeholder when the file is missing.

Imported avatars and gallery images point at files copied from IPB. If a file
didn't come across (or uploads weren't copied, as in local testing), the
browser shows a placeholder instead of a broken image.
"""

from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


def _img(url, placeholder, css_class, alt, extra=""):
    fallback = static(placeholder)
    return format_html(
        '<img class="{}" src="{}" alt="{}" loading="lazy" '
        "onerror=\"this.onerror=null;this.src='{}'\"{}>",
        css_class, url or fallback, alt, fallback, extra,
    )


@register.simple_tag
def avatar(user, css_class="avatar"):
    url = user.avatar.url if user and getattr(user, "avatar", None) else ""
    return _img(url, "img/avatar-placeholder.svg", css_class, "")


@register.simple_tag
def gallery_img(image, size="thumb", css_class="gallery-thumb"):
    if size == "thumb":
        url = image.thumb_url
    else:
        url = image.file.url if image.file else ""
    return _img(url, "img/image-placeholder.svg", css_class, image.title)
