from django import template

from apps.accounts import members

register = template.Library()


@register.filter
def can_view_members(user):
    """{% if user|can_view_members %}: may open the Members page."""
    return members.can_view(user)
