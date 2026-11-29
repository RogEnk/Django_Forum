from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import F, Prefetch, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts import ranks
from apps.addons.models import Addon
from apps.chat.models import Emoticon
from apps.donations.models import Campaign
from apps.donations.supporters import supporter_ids
from apps.gallery.permissions import visible_images
from apps.pages import motd
from apps.pages.models import MotdQuote, SidebarBlock

from django.views.decorators.csrf import csrf_exempt

from . import collapsed, permissions, reactions, services, subscriptions
from .forms import PostForm, TopicForm
from .models import Attachment, Forum, Post, Reaction, Topic, TopicSubscription

TOPICS_PER_PAGE = 30
POSTS_PER_PAGE = 20


ONLINE_WINDOW = timedelta(minutes=15)


def sidebar_blocks(user):
    """Visible sidebar blocks, each with the birthdays or events it shows."""
    from apps.events import calendar_data

    today = calendar_data.today()
    blocks = list(SidebarBlock.visible_to(user))
    for block in blocks:
        if block.kind == SidebarBlock.BIRTHDAYS_TODAY:
            block.members = [(m, m.age_on(today)) for m in calendar_data.birthdays_on(today)]
        elif block.kind == SidebarBlock.BIRTHDAYS_MONTH:
            by_day = calendar_data.birthdays_in_month(today.year, today.month)
            block.days = [(today.replace(day=d), members) for d, members in sorted(by_day.items()) if d >= today.day]
        elif block.kind == SidebarBlock.UPCOMING_EVENTS:
            block.events = calendar_data.upcoming_events()
        elif block.kind == SidebarBlock.MOTD:
            block.quote = motd.quote_for(user, today)
            block.can_refresh = block.quote is not None and motd.can_refresh(user)
    # A message of the day with nothing this visitor may read is left out.
    return [b for b in blocks if b.kind != SidebarBlock.MOTD or b.quote]


def index(request):
    visible = permissions.forums_where(request.user, "view")
    rows = Forum.objects.select_related("last_post__topic", "last_post__author").prefetch_related("children")
    categories = visible.filter(parent__isnull=True).prefetch_related(Prefetch("children", queryset=rows))
    visible_ids = set(visible.values_list("pk", flat=True))
    User = get_user_model()
    totals = Forum.objects.filter(pk__in=visible_ids).aggregate(topics=Sum("topic_count"), posts=Sum("post_count"))
    online = User.objects.filter(last_activity__gte=timezone.now() - ONLINE_WINDOW).order_by("username")
    return render(
        request,
        "forums/index.html",
        {
            "categories": categories,
            "visible_ids": visible_ids,
            "collapsed_ids": collapsed.collapsed_ids(request),
            "totals": totals,
            "member_count": User.objects.filter(is_active=True).count(),
            "newest_member": User.objects.filter(is_active=True).order_by("-date_joined").first(),
            "online": online,
            "latest_images": (visible_images(request.user).order_by("-created_at")[:4]
                              if Addon.enabled(Addon.GALLERY) else []),
            "emoticons": [e.as_dict() for e in Emoticon.objects.all()],
            # Set by chatbox.js when the emoticon panel is opened or closed.
            "smileys_open": request.COOKIES.get("chat_smileys") == "open",
            "sidebar_blocks": sidebar_blocks(request.user),
            "donation_campaign": (
                Campaign.objects.filter(year=timezone.localdate().year).first()
                if request.user.is_active and request.user.is_staff else None
            ),
        },
    )


def collapse_category(request):
    """Remember that a category on the index was folded away or opened again."""
    if request.method != "POST":
        raise PermissionDenied
    forum = get_object_or_404(Forum, pk=request.POST.get("forum") or 0)
    if not permissions.can(request.user, "view", forum):
        raise Http404
    if request.headers.get("X-Requested-With") == "fetch":
        response = HttpResponse(status=204)
    else:
        response = redirect("forums:index")
    collapsed.set_collapsed(request, response, forum, request.POST.get("collapsed") == "1")
    return response


def forum_detail(request, pk, slug=None, page_number=None):
    forum = get_object_or_404(Forum, pk=pk)
    if not permissions.can(request.user, "view", forum):
        raise Http404
    topics = forum.topics.filter(is_hidden=False).select_related("author")
    page = Paginator(topics, TOPICS_PER_PAGE).get_page(page_number or request.GET.get("page"))
    subforums = permissions.forums_where(request.user, "view").filter(parent=forum)
    return render(
        request,
        "forums/forum.html",
        {
            "forum": forum,
            "page": page,
            "subforums": subforums,
            "can_start": request.user.is_authenticated
            and not forum.is_category
            and permissions.can(request.user, "start_topics", forum),
        },
    )


def topic_detail(request, pk, slug=None, page_number=None):
    topic = get_object_or_404(Topic.objects.select_related("forum"), pk=pk)
    if not permissions.can(request.user, "read", topic.forum):
        raise Http404
    if topic.is_hidden and not (
        request.user.is_authenticated and request.user.is_forum_moderator
    ):
        raise Http404
    is_mod = request.user.is_authenticated and request.user.is_forum_moderator
    posts = topic.posts.select_related("author", "author__primary_group")
    if not is_mod:
        posts = posts.filter(is_hidden=False)

    # Old IPB links to a single post: /topic/12-title/?do=findComment&comment=345
    comment = request.GET.get("comment")
    if comment and comment.isdigit():
        target = posts.filter(pk=int(comment)).first()
        if target:
            before = posts.filter(created_at__lt=target.created_at).count()
            page = before // POSTS_PER_PAGE + 1
            return redirect(f"{topic.get_absolute_url()}?page={page}#post-{target.pk}")

    page = Paginator(posts, POSTS_PER_PAGE).get_page(page_number or request.GET.get("page"))
    if not request.GET.get("page") and not page_number:
        Topic.objects.filter(pk=topic.pk).update(view_count=F("view_count") + 1)
    for post in page:
        post.can_edit = services.can_edit(request.user, post)
    donors = supporter_ids({post.author_id for post in page if post.author_id and post.author.show_supporter_badge})
    for post in page:
        post.sandbox_supporter = post.author_id in donors
    reactions.annotate(page, request.user)
    ranks.annotate((post.author for post in page), forum=topic.forum)
    subscription = None
    if request.user.is_authenticated:
        subscription = TopicSubscription.objects.filter(user=request.user, topic=topic).first()
        if subscription:
            subscriptions.mark_seen(request.user, topic)
    return render(
        request,
        "forums/topic.html",
        {
            "topic": topic,
            "page": page,
            "can_reply": can_reply(request.user, topic),
            "subscription": subscription,
            "follow_choices": TopicSubscription.FREQUENCIES,
            "form": PostForm(),
            "is_mod": is_mod,
            "move_targets": Forum.objects.filter(is_category=False).exclude(pk=topic.forum_id)
            if is_mod else [],
        },
    )


@login_required
def react(request, pk):
    """Give, change or take back a reaction. Fetch requests get the updated reaction bar."""
    if request.method != "POST":
        raise PermissionDenied
    post = get_object_or_404(Post.objects.select_related("topic__forum"), pk=pk)
    if not permissions.can(request.user, "read", post.topic.forum) or post.topic.is_hidden:
        raise Http404
    if not reactions.can_react(request.user, post):
        raise PermissionDenied
    reaction = get_object_or_404(Reaction, pk=request.POST.get("reaction") or 0, is_active=True)
    if not reactions.allowed(reaction, post.topic.forum):
        raise PermissionDenied
    if reactions.toggle(post, request.user, reaction):
        reactions.notify_author(post, request.user, reaction)
    if request.headers.get("X-Requested-With") == "fetch":
        reactions.annotate([post], request.user)
        return render(request, "forums/_reactions.html", {"post": post})
    return redirect(post.get_absolute_url())


@login_required
def follow_topic(request, pk):
    """Follow a topic, change how often its replies are emailed, or unfollow it."""
    if request.method != "POST":
        raise PermissionDenied
    topic = get_object_or_404(Topic.objects.select_related("forum"), pk=pk, is_hidden=False)
    if not permissions.can(request.user, "read", topic.forum):
        raise Http404
    frequency = request.POST.get("frequency", "")
    if request.POST.get("action") == "unfollow":
        subscriptions.unfollow(request.user, topic)
        messages.success(request, "You've stopped following this topic.")
    elif frequency in dict(TopicSubscription.FREQUENCIES):
        subscriptions.follow(request.user, topic, frequency)
        label = dict(TopicSubscription.FREQUENCIES)[frequency].lower()
        if not request.user.email:
            messages.warning(request, "You're following this topic, but your profile has no email address to send replies to.")
        else:
            messages.success(request, "You're following this topic. New replies will be emailed to you right away."
                             if frequency == TopicSubscription.IMMEDIATE
                             else f"You're following this topic. New replies will come in your {label}.")
    next_url = request.POST.get("next")
    if next_url == "followed":
        return redirect("forums:followed")
    return redirect(topic)


@login_required
def followed_topics(request):
    if request.method == "POST" and request.POST.get("action") == "unfollow_all":
        TopicSubscription.objects.filter(user=request.user).delete()
        messages.success(request, "You've stopped following all topics.")
        return redirect("forums:followed")
    subs = (
        TopicSubscription.objects.filter(user=request.user)
        .select_related("topic__forum")
        .order_by("-topic__last_post_at")
    )
    page = Paginator(subs, TOPICS_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "forums/followed.html", {
        "page": page,
        "follow_choices": TopicSubscription.FREQUENCIES,
    })


@csrf_exempt  # the signed link is the proof; mail apps' one-click unsubscribe POSTs without a CSRF token
def unsubscribe(request, token):
    """Unfollow from an email link, without signing in."""
    found = subscriptions.read_token(token)
    if found is None:
        raise Http404
    kind, target = found
    done = False
    if request.method == "POST":
        if kind == "topic" and target is not None:
            target.delete()
        elif kind == "all" and target is not None:
            TopicSubscription.objects.filter(user=target).delete()
        done = True
    elif target is None:
        done = True  # already unfollowed
    return render(request, "forums/unsubscribe.html", {
        "kind": kind,
        "subscription": target if kind == "topic" else None,
        "done": done,
    })


def can_reply(user, topic):
    if not user.is_authenticated:
        return False
    if topic.is_locked and not user.is_forum_moderator:
        return False
    return permissions.can(user, "reply", topic.forum)


@login_required
def new_topic(request, pk):
    forum = get_object_or_404(Forum, pk=pk)
    if forum.is_category or not permissions.can(request.user, "start_topics", forum):
        raise PermissionDenied
    form = TopicForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        topic = services.create_topic(
            forum, request.user, form.cleaned_data["title"], form.cleaned_data["content"],
            ip=services.client_ip(request),
        )
        return redirect(topic)
    return render(request, "forums/post_form.html", {"form": form, "forum": forum, "title": "Start a new topic"})


@login_required
def reply(request, pk):
    topic = get_object_or_404(Topic.objects.select_related("forum"), pk=pk, is_hidden=False)
    if not can_reply(request.user, topic):
        raise PermissionDenied
    form = PostForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        post = services.create_reply(
            topic, request.user, form.cleaned_data["content"], ip=services.client_ip(request)
        )
        return redirect(post.get_absolute_url())
    return render(
        request, "forums/post_form.html",
        {"form": form, "forum": topic.forum, "topic": topic, "title": f"Reply to {topic.title}"},
    )


@login_required
def edit_post(request, pk):
    post = get_object_or_404(Post.objects.select_related("topic__forum"), pk=pk)
    if not services.can_edit(request.user, post):
        raise PermissionDenied
    form_class = TopicForm if post.is_first_post else PostForm
    initial = {"content": post.content, "title": post.topic.title}
    form = form_class(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        services.edit_post(post, request.user, form.cleaned_data["content"], form.cleaned_data.get("title"))
        return redirect(post.get_absolute_url())
    return render(
        request, "forums/post_form.html",
        {"form": form, "forum": post.topic.forum, "topic": post.topic, "title": "Edit post"},
    )


def ipb_attachment(request, ipb_id):
    """Old IPB attachment links (attachment.php?id=N) after import."""
    attachment = get_object_or_404(
        Attachment.objects.select_related("post__topic__forum"), ipb_id=ipb_id
    )
    post = attachment.post
    if post is not None and not permissions.can(request.user, "download", post.topic.forum):
        raise Http404
    if not attachment.file:
        raise Http404
    return redirect(attachment.file.url)


def moderator_required(view):
    @login_required
    def wrapper(request, *args, **kwargs):
        if request.method != "POST" or not request.user.is_forum_moderator:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    wrapper.__name__ = view.__name__
    return wrapper


@moderator_required
def moderate_topic(request, pk):
    topic = get_object_or_404(Topic.objects.select_related("forum"), pk=pk)
    action = request.POST.get("action")
    if action not in services.TOPIC_ACTIONS:
        raise PermissionDenied
    target = None
    if action == "move":
        target = Forum.objects.filter(pk=request.POST.get("forum") or 0).first()
    try:
        forum = services.moderate_topic(topic, action, target)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(topic)
    messages.success(request, f"Topic {action_label(action)}.")
    return redirect(forum if action == "delete" else topic)


@moderator_required
def moderate_post(request, pk):
    post = get_object_or_404(Post.objects.select_related("topic__forum"), pk=pk)
    action = request.POST.get("action")
    if action not in services.POST_ACTIONS:
        raise PermissionDenied
    try:
        services.moderate_post(post, action)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Post {action_label(action)}.")
    return redirect(post.topic)


@moderator_required
def add_to_motd(request, pk):
    """Save a post as a message-of-the-day quote, then open it in the admin to trim."""
    post = get_object_or_404(Post.objects.select_related("topic"), pk=pk)
    quote, created = MotdQuote.objects.get_or_create(
        post=post, defaults={"text": motd.excerpt(post.content), "author_name": post.author_name},
    )
    if request.user.is_staff:
        return redirect("admin:pages_motdquote_change", quote.pk)
    messages.success(request, "Added to the messages of the day." if created else "Already a message of the day.")
    return redirect(post.topic)


def action_label(action):
    return {"pin": "pinned", "unpin": "unpinned", "lock": "locked", "unlock": "unlocked",
            "hide": "hidden", "unhide": "made visible", "move": "moved", "delete": "deleted"}[action]


SEARCH_RESULTS_PER_PAGE = 25


def search(request):
    query = (request.GET.get("q") or "").strip()[:200]
    page = None
    if query:
        readable = permissions.forums_where(request.user, "read")
        posts = Post.objects.filter(
            is_hidden=False, topic__is_hidden=False, topic__forum__in=readable
        ).select_related("topic", "topic__forum")
        # Each match is found on its own (so Postgres can use the full-text
        # index) and then combined by id.
        if connection.vendor == "postgresql":
            from django.contrib.postgres.search import SearchQuery, SearchVector

            # Uses the GIN index created in migration 0002_post_search_index.
            content_ids = Post.objects.annotate(
                search=SearchVector("content", config="english")
            ).filter(
                search=SearchQuery(query, config="english", search_type="websearch")
            ).order_by().values("pk")
        else:
            content_ids = Post.objects.filter(content__icontains=query).values("pk")
        title_ids = (
            Post.objects.filter(is_first_post=True, topic__title__icontains=query)
            .order_by().values("pk")
        )
        results = posts.filter(Q(pk__in=content_ids) | Q(pk__in=title_ids)).order_by("-created_at")
        page = Paginator(results, SEARCH_RESULTS_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "forums/search.html", {"query": query, "page": page})
