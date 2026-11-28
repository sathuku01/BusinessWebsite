from django import template
from django.urls import resolve, reverse
from django.urls.exceptions import Resolver404

register = template.Library()


@register.simple_tag(takes_context=True)
def is_active(context, *url_names):
    """
    Check if current URL matches any of the given URL names.
    Usage: {% is_active 'url_name1' 'url_name2' as active %}
    Then use: class="{% if active %}active{% endif %}"
    """
    request = context.get('request')
    if not request:
        return ''
    
    try:
        current_url_name = resolve(request.path_info).url_name
        return 'active' if current_url_name in url_names else ''
    except Resolver404:
        return ''


@register.simple_tag(takes_context=True)
def is_active_prefix(context, *url_prefixes):
    """
    Check if current URL path starts with any of the given prefixes.
    Usage: {% is_active_prefix '/admin-dashboard/' as active %}
    """
    request = context.get('request')
    if not request:
        return ''
    
    for prefix in url_prefixes:
        if request.path_info.startswith(prefix):
            return 'active'
    return ''