"""Pure-Python tests for the citizen-portal translations (no Django needed)."""

import re
from pathlib import Path

from citizens import translations as t

TEMPLATES = Path(__file__).resolve().parents[2] / 'templates' / 'citizens'
TAG = re.compile(r'\{%\s*tr\s+"([^"]+)"\s*%\}')


def used_strings():
    found = set()
    for path in list(TEMPLATES.glob('*.html')) + [TEMPLATES.parent / 'portal.html']:
        found.update(TAG.findall(path.read_text(encoding='utf-8')))
    return found


def test_english_and_unknown_text_pass_through():
    assert t.translate('Sign in', 'en') == 'Sign in'
    assert t.translate('Sign in', 'xx') == 'Sign in'
    assert t.translate('Not in any dictionary', 'tw') == 'Not in any dictionary'
    assert t.translate('', 'tw') == ''


def test_known_text_is_translated():
    assert t.translate('Sign in', 'ha') == 'Shiga'
    assert t.translate('Sign in', 'tw') != 'Sign in'


def test_every_translation_key_is_used_by_a_template():
    """Catches typos: a key that matches no template string would silently never show."""
    used = used_strings()
    assert len(used) >= 25
    for lang, table in t.TRANSLATIONS.items():
        unused = [k for k in table if k not in used and k not in CATEGORY_LABELS]
        assert not unused, (lang, unused)


CATEGORY_LABELS = {'Fire', 'Medical emergency', 'Road accident', 'Crime', 'Suspicious activity'}


def test_emergency_numbers_survive_translation():
    for lang, table in t.TRANSLATIONS.items():
        for english, translated in table.items():
            for number in re.findall(r'\b1[19]\d\b|\b112\b', english):
                assert number in translated, (lang, english)


def test_no_empty_or_identical_translations():
    for lang, table in t.TRANSLATIONS.items():
        for english, translated in table.items():
            assert translated.strip(), (lang, english)
            assert translated != english, (lang, english)


def test_enabled_languages_parsing():
    assert t.enabled_languages('') == ['en', 'tw', 'ha']
    assert t.enabled_languages('tw,ee') == ['en', 'tw', 'ee']
    assert t.enabled_languages('xx,yy') == ['en', 'tw', 'ha']
    assert t.enabled_languages('en,ha')[0] == 'en'


def test_normalise_only_accepts_enabled_languages():
    enabled = ['en', 'tw']
    assert t.normalise('TW', enabled) == 'tw'
    assert t.normalise('ha', enabled) == 'en'
    assert t.normalise(None, enabled) == 'en'
    assert t.normalise('../../x', enabled) == 'en'
