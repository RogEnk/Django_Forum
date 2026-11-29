from django import template

from .. import services
from ..models import Poll

register = template.Library()


@register.inclusion_tag("polls/_poll.html", takes_context=True)
def topic_poll(context, topic):
    """The topic's poll: the voting form, or the results once voted, closed or asked for."""
    request = context["request"]
    user = request.user
    poll = Poll.objects.filter(topic=topic).first()
    if poll is None:
        return {"topic": topic, "poll": None, "can_add": services.can_add(user, topic)}
    poll.topic = topic
    can_vote = services.can_vote(user, poll)
    data = services.results(poll, user)
    show_results = not can_vote or data["has_voted"] or request.GET.get("results") == "1"
    return {
        "topic": topic,
        "poll": poll,
        "user": user,
        "request": request,
        "csrf_token": context.get("csrf_token"),
        "questions": data["questions"],
        "voter_count": data["voter_count"],
        "has_voted": data["has_voted"],
        "can_vote": can_vote and not data["has_voted"],
        "can_withdraw": can_vote and data["has_voted"],
        "show_results": show_results,
        "can_manage": services.can_manage(user, topic),
    }
