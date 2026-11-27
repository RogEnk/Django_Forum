"""Message of the day: excerpts of funny posts, one picked per day."""
import random
import re
from html import unescape

from django.utils.html import strip_tags

MAX_LENGTH = 300

# Replies like these suggest the post before them (or the one they quote) was funny.
LAUGH_REPLY_RE = re.compile(r"\b(lol+|lmao+|rofl+|roflmao|ha(?:ha)+h?|he(?:he)+|lulz)\b|😂|🤣|😆|😹", re.I)
# Reaction names or icon files that mean "that was funny".
LAUGH_REACTION_RE = re.compile(r"laugh|haha|funny|lol|rofl|joy", re.I)

_QUOTE_RE = re.compile(r"<blockquote\b[^>]*>(?:(?!<blockquote\b).)*?</blockquote>", re.I | re.S)
_BLOCK_END_RE = re.compile(r"</(p|div|li|h\d)>|<br\s*/?>", re.I)


def excerpt(html, limit=MAX_LENGTH):
    """Plain text of a post without the posts it quotes. Empty if nothing is left."""
    html = html or ""
    while True:
        stripped = _QUOTE_RE.sub(" ", html)
        if stripped == html:
            break
        html = stripped
    text = unescape(strip_tags(_BLOCK_END_RE.sub("\n", html)))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = "\n".join(line for line in lines if line).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return text


def visible_quotes(user):
    from apps.forums.permissions import forums_where, is_unrestricted

    from .models import MotdQuote

    quotes = MotdQuote.objects.filter(is_active=True)
    if is_unrestricted(user):
        return quotes
    readable = forums_where(user, "read")
    from django.db.models import Q

    return quotes.filter(
        Q(post__isnull=True)
        | Q(post__is_hidden=False, post__topic__is_hidden=False, post__topic__forum__in=readable)
    )


def can_refresh(user):
    """Members of a group with "can refresh MOTD" (or, for visitors, the Guests group) and admins."""
    from apps.forums.permissions import groups_for, is_unrestricted

    return is_unrestricted(user) or any(g.can_refresh_motd for g in groups_for(user))


def another_quote(user, current_pk=None):
    """A random quote this visitor may see, other than the one showing."""
    from .models import MotdQuote

    ids = list(visible_quotes(user).exclude(pk=current_pk or 0).values_list("pk", flat=True))
    if not ids:
        return None
    return MotdQuote.objects.select_related("post").get(pk=random.choice(ids))


def quote_for(user, day):
    """The same quote all day for everyone who can see it; a different one tomorrow."""
    ids = sorted(visible_quotes(user).values_list("pk", flat=True))
    if not ids:
        return None
    pk = random.Random(day.toordinal()).choice(ids)
    from .models import MotdQuote

    return MotdQuote.objects.select_related("post").get(pk=pk)
