"""The console SMS backend must stay refused on a real deployment. Plain Django tests."""

from django.test import SimpleTestCase, override_settings

from citizens import sms


class ConsoleBackendTests(SimpleTestCase):
    @override_settings(SMS_BACKEND='console', DEBUG=True)
    def test_allowed_in_development(self):
        self.assertTrue(sms.is_configured())

    @override_settings(SMS_BACKEND='console', DEBUG=False, SMS_ALLOW_CONSOLE=False, DEMO_ENVIRONMENT=True)
    def test_refused_when_not_debug_and_not_opted_in(self):
        self.assertFalse(sms.is_configured())

    @override_settings(SMS_BACKEND='console', DEBUG=False, SMS_ALLOW_CONSOLE=True, DEMO_ENVIRONMENT=True)
    def test_allowed_on_an_opted_in_hosted_demo(self):
        self.assertTrue(sms.is_configured())

    @override_settings(SMS_BACKEND='console', DEBUG=False, SMS_ALLOW_CONSOLE=True, DEMO_ENVIRONMENT=False)
    def test_never_on_a_deployment_marked_real(self):
        self.assertFalse(sms.is_configured())

    @override_settings(SMS_BACKEND='', DEBUG=False, SMS_ALLOW_CONSOLE=True, DEMO_ENVIRONMENT=True)
    def test_nothing_configured_stays_off(self):
        self.assertFalse(sms.is_configured())
