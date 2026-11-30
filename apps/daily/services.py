"""Picking the quote and joke of the day, posting them, and filling the collection."""
import json
import logging
import random
import urllib.request
from html import escape
from pathlib import Path

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import formats, timezone

from .models import JOKE, KINDS, QUOTE, DailyItem, DailyPick, DailyPost

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parent / "data"
KIND_NAMES = dict(KINDS)
ICANHAZDADJOKE = "https://icanhazdadjoke.com"
USER_AGENT = "Djangora forum (https://github.com/RogEnk/Djangora)"


def today():
    return timezone.localdate()


# Picking ------------------------------------------------------------------

def pick_for(kind, day=None):
    """The item of the day: the same for everyone all day, a new one tomorrow.

    The pick is saved, so it stays put when items are added. Items that have
    waited longest come first, so nothing repeats until every item has had a turn.
    """
    day = day or today()
    pick = DailyPick.objects.filter(day=day, kind=kind).select_related("item").first()
    if pick and pick.item.is_active:
        return pick.item
    active = DailyItem.objects.filter(kind=kind, is_active=True)
    oldest = active.order_by(F("last_shown_on").asc(nulls_first=True)).values_list("last_shown_on", flat=True)[:1]
    if not oldest:
        return None
    oldest = oldest[0]
    pool = active.filter(last_shown_on__isnull=True) if oldest is None else active.filter(last_shown_on=oldest)
    item = DailyItem.objects.get(pk=random.Random(f"{kind}-{day.toordinal()}").choice(sorted(pool.values_list("pk", flat=True))))
    try:
        with transaction.atomic():
            if pick:
                pick.item = item
                pick.save(update_fields=["item"])
            else:
                DailyPick.objects.create(day=day, kind=kind, item=item)
    except IntegrityError:  # another request picked at the same moment: use theirs
        return DailyPick.objects.select_related("item").get(day=day, kind=kind).item
    DailyItem.objects.filter(pk=item.pk).update(last_shown_on=day, times_shown=F("times_shown") + 1)
    return item


def another(kind, current_pk=None):
    """A random active item other than the one showing, for the ↻ button."""
    ids = list(DailyItem.objects.filter(kind=kind, is_active=True).exclude(pk=current_pk or 0).values_list("pk", flat=True))
    return DailyItem.objects.get(pk=random.choice(ids)) if ids else None


# Posting ------------------------------------------------------------------

def post_html(item):
    if item.kind == QUOTE:
        html = f"<p><em>“{escape(item.text)}”</em></p>"
        if item.author:
            html += f"<p>— {escape(item.author)}</p>"
        return html
    html = f"<p>{escape(item.text)}</p>"
    if item.punchline:
        html += f"<p><strong>{escape(item.punchline)}</strong></p>"
    return html


def post(rule, day=None):
    """Post the item of the day for one rule. Returns the post, or None with nothing to post."""
    from apps.forums import services as forum_services

    day = day or today()
    item = pick_for(rule.kind, day)
    if item is None or rule.poster is None:
        return None
    content = post_html(item)
    if rule.where == DailyPost.NEW_TOPIC:
        title = rule.title.replace("{kind}", KIND_NAMES[rule.kind]).replace("{date}", formats.date_format(day, "j M Y"))
        post = forum_services.create_topic(rule.forum, rule.poster, title[:255], content).posts.get()
    else:
        post = forum_services.create_reply(rule.topic, rule.poster, content)
    rule.last_posted_on = day
    rule.last_post = post
    rule.save(update_fields=["last_posted_on", "last_post"])
    return post


def post_due(now=None):
    """Post for every active rule whose hour has come and that hasn't posted today."""
    now = timezone.localtime(now)
    posted = []
    rules = DailyPost.objects.filter(is_active=True, hour__lte=now.hour).exclude(last_posted_on=now.date())
    for rule in rules.select_related("forum", "topic", "poster"):
        if rule.where == DailyPost.REPLY and rule.topic and rule.topic.is_locked:
            log.warning("Daily %s not posted: topic %s is locked", rule.kind, rule.topic_id)
            continue
        result = post(rule, now.date())
        if result:
            posted.append(result)
    return posted


# Filling ------------------------------------------------------------------

def load_bundled():
    """Add the jokes and quotes that come with Djangora that aren't in the list (deleted ones come back)."""
    return load_bundled_into(DailyItem)


def load_bundled_into(model):
    """Shared with the data migration, which passes its historical model."""
    added = 0
    for kind, name in ((JOKE, "jokes.json"), (QUOTE, "quotes.json")):
        rows = json.loads((DATA / name).read_text(encoding="utf-8"))
        have = set(model.objects.filter(source="bundled", kind=kind).values_list("source_id", flat=True))
        new = []
        for number, (first, second) in enumerate(rows, 1):
            source_id = f"{kind}-{number}"
            if source_id in have:
                continue
            fields = {"punchline": second} if kind == JOKE else {"author": second}
            new.append(model(kind=kind, text=first, source="bundled", source_id=source_id, **fields))
        model.objects.bulk_create(new)
        added += len(new)
    return added


def import_lines(kind, text):
    """Add one item per line: "text | punchline" for jokes, "text | author" for quotes.

    Lines already in the list are skipped. Returns (added, skipped).
    """
    have = set(DailyItem.objects.filter(kind=kind).values_list("text", flat=True))
    new, skipped = [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        first, _, second = (part.strip() for part in line.partition("|"))
        if not first or first in have:
            skipped += 1
            continue
        have.add(first)
        fields = {"punchline": second[:500]} if kind == JOKE else {"author": second[:255]}
        new.append(DailyItem(kind=kind, text=first, source=DailyItem.OWN, **fields))
    DailyItem.objects.bulk_create(new)
    return len(new), skipped


def _get_json(url, timeout=10):
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def fetch_dad_jokes(get=_get_json, max_pages=50):
    """Copy every joke at icanhazdadjoke.com (free, no key) into the list. Returns how many were new."""
    have = set(DailyItem.objects.filter(source=DailyItem.ICANHAZDADJOKE).values_list("source_id", flat=True))
    texts = set(DailyItem.objects.filter(kind=JOKE).values_list("text", flat=True))
    new = []
    page = 1
    while page <= max_pages:
        data = get(f"{ICANHAZDADJOKE}/search?limit=30&page={page}")
        for row in data.get("results", []):
            text = " ".join((row.get("joke") or "").split())
            if not text or row.get("id") in have or text in texts:
                continue
            have.add(row["id"])
            texts.add(text)
            new.append(DailyItem(kind=JOKE, text=text, source=DailyItem.ICANHAZDADJOKE, source_id=row["id"]))
        if page >= int(data.get("total_pages") or 1):
            break
        page += 1
    DailyItem.objects.bulk_create(new)
    return len(new)
