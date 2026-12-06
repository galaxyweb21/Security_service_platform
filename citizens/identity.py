"""
Identity verification hook.

Today nothing checks a card number against the issuer, so every citizen account is
UNVERIFIED and is labelled that way to responders. To change that, implement a verifier
(for example one that calls the NIA's verification service, under whatever agreement
and data-protection terms NIA requires) and point settings.CITIZEN_ID_VERIFIER at it:

    class MyVerifier:
        def verify(self, id_type, country, number, full_name, phone):
            return 'VERIFIED' | 'UNVERIFIED'      # or raise ValueError('why') to refuse

The verifier receives the card number only for the duration of the call; the platform
itself never stores it.
"""

from django.conf import settings
from django.utils.module_loading import import_string


def verify(id_type, country, number, full_name, phone):
    path = getattr(settings, 'CITIZEN_ID_VERIFIER', '')
    if not path:
        return 'UNVERIFIED'
    return import_string(path)().verify(id_type, country, number, full_name, phone)
