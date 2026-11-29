"""@Name mentions in chatbox messages, which are plain text."""
import re

from django.db.models import Q

from apps.accounts.models import User

MAX_MENTIONS = 10
# An @ at the start or after a space or bracket, then the first stretch of the
# name. Names can hold spaces, so the full name is matched against members.
_AT_RE = re.compile(r"(?:^|(?<=[\s(\[]))@(\w+|\S)")


def find_mentions(text):
    """Members named after an @ in ``text``: [{"name", "id", "url"}], in order.

    The longest member name that follows the @ wins, so "@Bob Smith hi" finds
    "Bob Smith" rather than "Bob" when both exist.
    """
    starts = [(m.start(), m.group(1)) for m in _AT_RE.finditer(text)][:MAX_MENTIONS]
    if not starts:
        return []
    query = Q()
    for _, head in starts:
        query |= Q(username__istartswith=head)
    names = sorted(
        User.objects.filter(query, is_active=True).values_list("username", "pk"),
        key=lambda pair: -len(pair[0]),
    )
    found, seen = [], set()
    lowered = text.lower()
    for at, _ in starts:
        for name, pk in names:
            end = at + 1 + len(name)
            if lowered[at + 1:end] == name.lower() and not (end < len(text) and text[end].isalnum()):
                if pk not in seen:
                    seen.add(pk)
                    user = User(pk=pk, username=name)
                    found.append({"name": name, "id": pk, "url": user.get_absolute_url()})
                break
    return found
