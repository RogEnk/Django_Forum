"""The Members page: who may see it, and the filters and sorting it offers."""
from datetime import timedelta

from django.db.models import F, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, Lower
from django.utils import timezone

from .models import MemberGroup, User

PER_PAGE = 30

# key -> (label, ordering). Nulls (never seen) go last either way.
SORTS = {
    "name": ("Name A to Z", [Lower("username").asc()]),
    "-name": ("Name Z to A", [Lower("username").desc()]),
    "-posts": ("Most posts", [F("post_count").desc(), Lower("username")]),
    "posts": ("Fewest posts", [F("post_count").asc(), Lower("username")]),
    "-reputation": ("Best reputation", [F("rep_points").desc(), Lower("username")]),
    "reputation": ("Worst reputation", [F("rep_points").asc(), Lower("username")]),
    "-joined": ("Newest members", [F("date_joined").desc()]),
    "joined": ("Oldest members", [F("date_joined").asc()]),
    "-active": ("Recently active", [F("last_activity").desc(nulls_last=True), Lower("username")]),
    "active": ("Longest inactive", [F("last_activity").asc(nulls_last=True), Lower("username")]),
}
DEFAULT_SORT = "name"

# key -> (label, days)
JOINED = {"7": ("In the last week", 7), "30": ("In the last month", 30), "365": ("In the last year", 365)}
ACTIVE = {
    "1": ("In the last day", 1), "7": ("In the last week", 7), "30": ("In the last month", 30),
    "365": ("In the last year", 365), "over365": ("Not for over a year", None),
}
POSTS = {"1": "At least 1", "10": "At least 10", "100": "At least 100", "1000": "At least 1,000"}


def can_view(user):
    """True if ``user`` may open the Members page (guests use the guest group)."""
    if user is None or not user.is_authenticated:
        guest = MemberGroup.guest_group()
        return bool(guest and guest.can_view_members)
    if not user.is_active:
        return False
    return user.is_superuser or user.in_any_group(is_admin=True) or user.in_any_group(can_view_members=True)


def groups():
    """Groups to filter by: every group but the guests'."""
    return MemberGroup.objects.filter(is_guest_group=False)


def reputation_subquery():
    """Each member's site-wide reputation, as ranks.reputation_points counts it, for sorting."""
    from apps.forums.models import PostReaction

    rows = (
        PostReaction.objects.filter(post__author_id=OuterRef("pk"))
        .exclude(user_id=F("post__author_id"))
        .exclude(post__topic__forum__separate_reputation=True)
        .order_by()
        .values("post__author_id")
        .annotate(points=Sum("reaction__value"))
        .values("points")
    )
    return Coalesce(Subquery(rows, output_field=IntegerField()), Value(0))


def clean(params):
    """The filters picked in ``params`` (request.GET), with anything unknown dropped."""
    picked = {
        "q": params.get("q", "").strip()[:100],
        "group": params.get("group", ""),
        "joined": params.get("joined", ""),
        "active": params.get("active", ""),
        "posts": params.get("posts", ""),
        "sort": params.get("sort", DEFAULT_SORT),
    }
    if not picked["group"].isdigit() or not groups().filter(pk=picked["group"]).exists():
        picked["group"] = ""
    for key, choices in (("joined", JOINED), ("active", ACTIVE), ("posts", POSTS)):
        if picked[key] not in choices:
            picked[key] = ""
    if picked["sort"] not in SORTS:
        picked["sort"] = DEFAULT_SORT
    return picked


def search(picked):
    """Active members matching ``picked`` (from ``clean``), in the order it asks for."""
    now = timezone.now()
    found = User.objects.filter(is_active=True).select_related("primary_group")
    if picked["q"]:
        found = found.filter(username__icontains=picked["q"])
    if picked["group"]:
        group = int(picked["group"])
        found = found.filter(Q(primary_group_id=group) | Q(secondary_groups__id=group)).distinct()
    if picked["joined"]:
        found = found.filter(date_joined__gte=now - timedelta(days=JOINED[picked["joined"]][1]))
    if picked["active"] == "over365":
        found = found.filter(Q(last_activity__lt=now - timedelta(days=365)) | Q(last_activity__isnull=True))
    elif picked["active"]:
        found = found.filter(last_activity__gte=now - timedelta(days=ACTIVE[picked["active"]][1]))
    if picked["posts"]:
        found = found.filter(post_count__gte=int(picked["posts"]))
    if picked["sort"].lstrip("-") == "reputation":
        found = found.annotate(rep_points=reputation_subquery())
    return found.order_by(*SORTS[picked["sort"]][1], "pk")
