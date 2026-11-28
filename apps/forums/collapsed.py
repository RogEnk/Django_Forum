"""Forum index categories a visitor has folded away.

Members keep the list on their account, so it follows them across sessions and
devices. Guests keep it in a cookie. The index is rendered with the folded
categories already closed, so nothing flashes open while the page loads.
"""

COOKIE = "collapsed"
MAX_IDS = 200


def _parse(value):
    ids = []
    for part in (value or "").split("."):
        if part.isdigit() and int(part) not in ids:
            ids.append(int(part))
    return ids[:MAX_IDS]


def collapsed_ids(request):
    """Ids of the categories this visitor has collapsed."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return set(user.collapsed_forums.values_list("pk", flat=True))
    return set(_parse(request.COOKIES.get(COOKIE)))


def set_collapsed(request, response, forum, collapsed):
    """Fold or unfold ``forum`` for this visitor."""
    user = request.user
    if user.is_authenticated:
        if collapsed:
            forum.collapsed_by.add(user)
        else:
            forum.collapsed_by.remove(user)
        return
    ids = [pk for pk in _parse(request.COOKIES.get(COOKIE)) if pk != forum.pk]
    if collapsed:
        ids.append(forum.pk)
    ids = ids[-MAX_IDS:]
    if ids:
        response.set_cookie(
            COOKIE, ".".join(map(str, ids)), max_age=365 * 24 * 3600, samesite="Lax", secure=request.is_secure()
        )
    else:
        response.delete_cookie(COOKIE, samesite="Lax")
