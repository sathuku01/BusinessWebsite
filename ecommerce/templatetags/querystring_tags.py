"""Helpers for preserving filters while replacing pagination parameters."""
from django import template


register = template.Library()


@register.simple_tag(takes_context=True)
def querystring(context, **overrides):
    request = context['request']
    parameters = request.GET.copy()
    for key, value in overrides.items():
        if value is None:
            parameters.pop(key, None)
        else:
            parameters[key] = value
    encoded = parameters.urlencode()
    return f'?{encoded}' if encoded else '?'
