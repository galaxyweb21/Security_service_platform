from django import template

from core.regions import REGION_NAMES

register = template.Library()


@register.filter
def region_name(code):
    """'AS' -> 'Ashanti'. An unknown code is shown as it is, never hidden."""
    return REGION_NAMES.get(code, code)
