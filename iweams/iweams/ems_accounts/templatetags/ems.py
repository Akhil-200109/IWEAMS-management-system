from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def here(context, *names):
    """Marks the current page's link for screen readers and styling."""
    match = context["request"].resolver_match
    return ' aria-current=page' if match and match.url_name in names else ""


@register.simple_tag(takes_context=True)
def page_link(context, number):
    query = context["request"].GET.copy()
    query["page"] = number
    return "?" + query.urlencode()
