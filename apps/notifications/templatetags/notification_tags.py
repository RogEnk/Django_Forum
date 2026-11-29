from django import template
from django.utils.timesince import timesince

register = template.Library()


@register.filter
def ago(value):
    """ "5 minutes ago", "2 hours ago": the largest unit only."""
    return f"{timesince(value, depth=1)} ago" if value else ""
