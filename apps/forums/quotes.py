"""Quoting posts.

Quotes are stored the way IPB 4 stores them, so imported quotes and new ones
look and behave the same (and the motd and email code that skips quotes works
on both):

    <blockquote class="ipsQuote" data-ipsquote="" data-ipsquote-contentapp="forums"
        data-ipsquote-contentcommentid="POST ID" data-ipsquote-timestamp="UNIX TIME"
        data-ipsquote-userid="USER ID" data-ipsquote-username="NAME">
      <div class="ipsQuote_citation">NAME said:</div>
      <div class="ipsQuote_contents">...the quoted post...</div>
    </blockquote>

IPB filled in the citation with JavaScript; here it is rebuilt when a post is
shown, with the date and a link back to the quoted post.
"""
import re
from datetime import datetime, timezone as dt_timezone
from html import unescape

from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as date_format
from django.utils.html import format_html

# The innermost quote: one with no other quote inside it.
_INNER_QUOTE_RE = re.compile(r"<blockquote\b[^>]*>(?:(?!<blockquote\b).)*?</blockquote>", re.S | re.I)
_QUOTE_TAG_RE = re.compile(r"<blockquote\b([^>]*\bdata-ipsquote-username=[^>]*)>", re.I)
_ATTR_RE = re.compile(r'\s(data-ipsquote-[a-z]+)="([^"]*)"', re.I)
# IPB's stored citation ("Name said:" or "Quote"), replaced by our own.
_CITATION_RE = re.compile(r'\s*<div class="ipsQuote_citation">(?:(?!<div\b).)*?</div>', re.S | re.I)


def without_quotes(html):
    """A post's HTML without the posts it quotes, so quoting it doesn't nest quotes."""
    html = html or ""
    while True:
        stripped = _INNER_QUOTE_RE.sub("", html)
        if stripped == html:
            return stripped.strip()
        html = stripped


_QUOTED_USER_RE = re.compile(r'\bdata-ipsquote-userid="(\d+)"', re.I)


def quoted_ids(html):
    """Member ids whose posts ``html`` quotes, in order, without repeats."""
    ids = []
    for match in _QUOTED_USER_RE.finditer(html or ""):
        pk = int(match.group(1))
        if pk and pk not in ids:
            ids.append(pk)
    return ids


def notify_quoted(post):
    """A line in the bell for members whose posts ``post`` quotes. Safe to call after an edit.

    Members also @mentioned in the post get the mention instead.
    """
    from apps.accounts.models import User
    from apps.notifications import services as bell

    from . import mentions, permissions

    if post.is_hidden or post.topic.is_hidden or not post.author_id:
        return
    ids = set(quoted_ids(post.content)) - {post.author_id} - set(mentions.mentioned_ids(post.content))
    key = f"quote:{post.pk}"
    for user in User.objects.filter(pk__in=ids, is_active=True):
        if bell.exists(user, key) or not permissions.can(user, "read", post.topic.forum):
            continue
        bell.notify(
            user, "quote", "quoted your post in", post.get_absolute_url(),
            where=post.topic.title, actor=post.author, key=key,
        )


def quote_data(post):
    """What the editor needs to quote a post."""
    return {
        "contentcommentid": post.pk,
        "contentapp": "forums",
        "username": post.author.username if post.author else (post.author_name or "Guest"),
        "userid": post.author_id or 0,
        "timestamp": int(post.created_at.timestamp()),
        "html": without_quotes(post.content),
    }


def _citation(attrs):
    name = unescape(attrs.get("data-ipsquote-username", "")) or "Someone"
    words = format_html("{} said:", name)
    stamp = attrs.get("data-ipsquote-timestamp", "")
    if stamp.isdigit() and int(stamp) > 0:
        when = timezone.localtime(datetime.fromtimestamp(int(stamp), tz=dt_timezone.utc))
        words = format_html("On {}, {} said:", date_format(when, "M j, Y"), name)
    pid = attrs.get("data-ipsquote-contentcommentid", "")
    # Quotes in imported private messages point at messages, not posts.
    app = attrs.get("data-ipsquote-contentapp", "forums")
    if pid.isdigit() and app == "forums":
        link = reverse("forums:post", args=[int(pid)])
        return format_html(
            '<div class="quote-citation"><a href="{}" title="Go to the quoted post">{}</a></div>', link, words
        )
    return format_html('<div class="quote-citation">{}</div>', words)


def render_citations(html):
    """Swap the stored citation of each quote for one with the date and a link to the post."""
    out, pos = [], 0
    for match in _QUOTE_TAG_RE.finditer(html):
        attrs = {k.lower(): v for k, v in _ATTR_RE.findall(match.group(0))}
        out.append(html[pos:match.start()])
        out.append(match.group(0) + _citation(attrs))
        pos = match.end()
        old = _CITATION_RE.match(html, pos)
        if old:
            pos = old.end()
    out.append(html[pos:])
    return "".join(out)
