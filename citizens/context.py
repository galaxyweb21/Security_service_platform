from django.conf import settings

from . import translations

COOKIE = 'gsp_lang'


def enabled():
    return translations.enabled_languages(getattr(settings, 'CITIZEN_LANGUAGES', ''))


def citizen_language(request):
    """Adds the visitor's language and the list of languages to every template."""
    codes = enabled()
    lang = translations.normalise(request.COOKIES.get(COOKIE), codes)
    return {
        'cz_lang': lang,
        'cz_languages': [(c, translations.LANGUAGES[c]) for c in codes],
    }
