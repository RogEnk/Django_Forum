import re

import nh3
from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from ..quotes import render_citations

register = template.Library()

ALLOWED_TAGS = {
    "a", "abbr", "b", "blockquote", "br", "code", "del", "div", "em", "h1", "h2",
    "h3", "h4", "h5", "h6", "hr", "i", "img", "li", "ol", "p", "pre", "s", "span",
    "strike", "strong", "sub", "sup", "table", "tbody", "td", "th", "thead", "tr",
    "u", "ul", "iframe",
}
ALLOWED_ATTRIBUTES = {
    "*": {"class", "title"},
    "a": {"href"},
    "img": {"src", "alt", "width", "height"},
    # IPB-style quotes (see apps/forums/quotes.py).
    "blockquote": {
        "data-ipsquote", "data-ipsquote-username", "data-ipsquote-timestamp", "data-ipsquote-userid",
        "data-ipsquote-contentcommentid", "data-ipsquote-contentapp",
    },
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "iframe": {"src", "width", "height", "allowfullscreen"},
}
# Only embeds from these hosts survive, e.g. YouTube videos in old posts.
ALLOWED_IFRAME_PREFIXES = (
    "https://www.youtube.com/embed/",
    "https://www.youtube-nocookie.com/embed/",
    "https://player.vimeo.com/video/",
)


def _filter_attribute(element, attribute, value):
    if element == "iframe" and attribute == "src":
        return value if value.startswith(ALLOWED_IFRAME_PREFIXES) else None
    if element == "img" and attribute == "src" and value[:7].lower() == "http://":
        # The site is https, so browsers block or upgrade plain-http images anyway.
        return "https://" + value[7:]
    return value


def sanitize(html):
    return nh3.clean(
        html or "",
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        attribute_filter=_filter_attribute,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
    )


# IPB lazy-loads embeds: the real address is in data-embed-src.
_IFRAME_TAG_RE = re.compile(r"<iframe\b[^>]*>", re.IGNORECASE)
_SRC_ATTR_RE = re.compile(r"""\ssrc\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
_EMBED_SRC_RE = re.compile(r"\sdata-embed-src\s*=", re.IGNORECASE)

_YT_EMBED_RE = re.compile(
    r'<iframe\b[^>]*\ssrc="https://www\.youtube(?:-nocookie)?\.com/embed/([A-Za-z0-9_-]{11})([^"]*)"[^>]*>'
    r"\s*</iframe>"
)
YOUTUBE_URL = (
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?(?:[^\"<]*?&amp;)?v=|shorts/|embed/)|youtu\.be/)"
    r'([A-Za-z0-9_-]{11})([^"<\s]*)'
)
# A YouTube link on a line of its own, as IPB stores a video it couldn't embed.
_YT_LINK_RE = re.compile(
    r'<p>\s*<a href="' + YOUTUBE_URL + r'"[^>]*>[^<]*</a>\s*(?:<br>\s*)?</p>'
)
_START_RE = re.compile(r"[?&;](?:start|t)=(\d+)")


def _use_embed_src(match):
    tag = match.group(0)
    if not _EMBED_SRC_RE.search(tag):
        return tag
    return _EMBED_SRC_RE.sub(" src=", _SRC_ATTR_RE.sub("", tag))


def youtube_player(video_id, query=""):
    """A thumbnail that becomes the YouTube player when clicked (see static/js/embeds.js).

    Nothing loads from YouTube except the thumbnail until someone presses play.
    """
    start = _START_RE.search(query or "")
    start = int(start.group(1)) if start else 0
    watch = f"https://www.youtube.com/watch?v={video_id}" + (f"&t={start}s" if start else "")
    return format_html(
        '<div class="yt-lite" data-yt="{}" data-start="{}">'
        '<a href="{}" target="_blank" rel="noopener noreferrer" aria-label="Play video">'
        '<img src="https://i.ytimg.com/vi/{}/hqdefault.jpg" alt="" loading="lazy">'
        '<span class="yt-play" aria-hidden="true"></span></a></div>',
        video_id, start, watch, video_id,
    )


def lite_embeds(html):
    """Swap YouTube iframes and lone YouTube links in sanitised HTML for the light player."""
    html = _YT_EMBED_RE.sub(lambda m: youtube_player(m.group(1), m.group(2)), html)
    return _YT_LINK_RE.sub(lambda m: youtube_player(m.group(1), m.group(2)), html)


# Signatures from older IPB versions hold image addresses as plain text or as a
# link whose text is the address; IPB showed them as pictures.
_IMAGE_URL = r'(?:https?://|/)[^\s<>"]+?\.(?:png|jpe?g|gif|webp|bmp)(?:\?[^\s<>"]*)?'
_IMAGE_LINK_RE = re.compile(r'<a href="(' + _IMAGE_URL + r')"[^>]*>\s*\1\s*</a>', re.IGNORECASE)
_TEXT_RE = re.compile(r"(^|>)([^<]+)")
_IMAGE_TEXT_RE = re.compile(r'(^|(?<=\s))(' + _IMAGE_URL + r')(?=$|\s)', re.IGNORECASE)


def _image(url):
    url = url.replace("&amp;", "&")
    if url[:7].lower() == "http://":
        url = "https://" + url[7:]
    return format_html('<img src="{}" alt="" loading="lazy">', url)


def auto_images(html):
    """Show image addresses written as text, or as a link to themselves, as pictures."""
    html = _IMAGE_LINK_RE.sub(lambda m: _image(m.group(1)), html)

    def text(match):
        body = _IMAGE_TEXT_RE.sub(lambda m: m.group(1) + _image(m.group(2)), match.group(2))
        return match.group(1) + body

    # Only text outside links, so a link's own text stays a link.
    parts = re.split(r"(<a\b.*?</a>)", html, flags=re.IGNORECASE | re.DOTALL)
    return "".join(part if part[:2].lower() == "<a" else _TEXT_RE.sub(text, part) for part in parts)


# A link to a member's profile whose text starts with @: a mention made with the
# editor (/members/12-name/) or one imported from IPB (/profile/12-name/).
_MENTION_LINK_RE = re.compile(
    r'<a href="([^"]*/(?:members|profile)/\d+(?:-[^"/]*)?/?)"([^>]*)>(?=@)', re.IGNORECASE
)


def mark_mentions(html):
    """Give @mention links class="mention" so they stand out."""
    def mark(match):
        if "class=" in match.group(2):
            return match.group(0)
        return f'<a href="{match.group(1)}" class="mention"{match.group(2)}>'

    return _MENTION_LINK_RE.sub(mark, html)


@register.filter
def clean_signature(value):
    """Like clean_html, and image addresses show as pictures, as they did on IPB."""
    return mark_safe(auto_images(clean_html(value)))


@register.filter
def clean_html(value):
    """Render stored post HTML safely, stripping scripts and unsafe attributes."""
    html = _IFRAME_TAG_RE.sub(_use_embed_src, value or "")
    return mark_safe(render_citations(mark_mentions(lite_embeds(sanitize(html)))))


_COLOR_RE = __import__("re").compile(r"color\s*:\s*(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,20})")


@register.filter
def group_color(group):
    """The colour from an IPB group prefix such as <span style='color:green'>, or ''."""
    match = _COLOR_RE.search(getattr(group, "name_prefix", "") or "")
    return match.group(1) if match else ""
