from django import template

from citizens import translations

register = template.Library()


@register.simple_tag(takes_context=True)
def tr(context, text):
    """{% tr "English text" %}: the text in the visitor's language, else English."""
    return translations.translate(text, context.get('cz_lang', translations.DEFAULT_LANGUAGE))
