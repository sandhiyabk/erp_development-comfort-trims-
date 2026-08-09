"""Template tag that preserves the current query string while replacing a key
(used by the pagination partial so search/filter params survive paging)."""

from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def url_replace(context, **kwargs):
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        query[key] = value
    return query.urlencode()
