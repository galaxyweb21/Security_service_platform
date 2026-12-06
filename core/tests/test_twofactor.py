"""
Two-factor sign-in tests (need Django):

    python manage.py test core.tests.test_twofactor
"""

from io import StringIO

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from core import totp, policy
from core.models import TotpDevice
from core.tests.test_api_security import make_user

ON = dict(TWOFACTOR_REQUIRED=True)


def enrol(user):
    return TotpDevice.objects.create(user=user, secret=totp.new_secret(), confirmed=True,
                                     backup_hashes=[totp.hash_backup('ABCDE-FGHJK')])


class TwoFactorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.sup = make_user('sup', policy.SUPERVISOR)
        self.cop = make_user('cop', policy.POLICE)

    def test_off_by_default(self):
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get('/api/units/').status_code, 200)

    @override_settings(**ON)
    def test_api_blocked_until_verified(self):
        self.client.force_login(self.sup)
        r = self.client.get('/api/units/')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['code'], '2fa_required')

    @override_settings(**ON)
    def test_page_redirects_to_setup_then_verify(self):
        self.client.force_login(self.sup)
        r = self.client.get('/dashboard/')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/security/2fa/?next=/dashboard/'))
        enrol(self.sup)
        r = self.client.get('/dashboard/')
        self.assertTrue(r['Location'].startswith('/security/2fa/verify/'))

    @override_settings(**ON)
    def test_other_roles_unaffected_but_superuser_is_covered(self):
        self.client.force_login(self.cop)
        self.assertEqual(self.client.get('/api/units/').status_code, 200)
        root = User.objects.create_superuser('root', 'r@x.gh', 'pw-for-tests-123')
        self.client.force_login(root)
        self.assertEqual(self.client.get('/api/units/').status_code, 403)

    @override_settings(**ON)
    def test_setup_flow(self):
        self.client.force_login(self.sup)
        r = self.client.get('/security/2fa/')
        self.assertContains(r, 'Set up two-factor')
        device = TotpDevice.objects.get(user=self.sup)
        self.assertFalse(device.confirmed)

        bad = self.client.post('/security/2fa/', {'code': '000000'})
        self.assertContains(bad, 'not right')
        device.refresh_from_db()
        self.assertFalse(device.confirmed)

        good = self.client.post('/security/2fa/', {'code': totp.totp_at(device.secret)})
        self.assertContains(good, 'backup codes')
        device.refresh_from_db()
        self.assertTrue(device.confirmed)
        self.assertEqual(len(device.backup_hashes), 8)
        self.assertNotIn(device.backup_hashes[0], good.content.decode())   # only plain codes shown, once
        self.assertEqual(self.client.get('/api/units/').status_code, 200)  # verified this session
        # a second visit does not reveal the secret again
        again = self.client.get('/security/2fa/')
        self.assertNotContains(again, device.secret)

    @override_settings(**ON)
    def test_verify_and_replay(self):
        device = enrol(self.sup)
        self.client.force_login(self.sup)
        code = totp.totp_at(device.secret)
        r = self.client.post('/security/2fa/verify/', {'code': code, 'next': '/dashboard/'})
        self.assertRedirects(r, '/dashboard/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/api/units/').status_code, 200)

        self.client.logout()
        self.client.force_login(self.sup)
        r = self.client.post('/security/2fa/verify/', {'code': code})
        self.assertContains(r, 'already used')
        self.assertEqual(self.client.get('/api/units/').status_code, 403)

    @override_settings(**ON)
    def test_backup_code_works_once(self):
        device = enrol(self.sup)
        self.client.force_login(self.sup)
        r = self.client.post('/security/2fa/verify/', {'code': 'abcde-fghjk'})
        self.assertEqual(r.status_code, 302)
        device.refresh_from_db()
        self.assertEqual(device.backup_hashes, [])
        self.client.logout()
        self.client.force_login(self.sup)
        r = self.client.post('/security/2fa/verify/', {'code': 'ABCDE-FGHJK'})
        self.assertEqual(r.status_code, 200)

    @override_settings(**ON, LOGIN_FAILURE_LIMIT=3)
    def test_lockout_after_failures(self):
        device = enrol(self.sup)
        self.client.force_login(self.sup)
        for _ in range(3):
            self.client.post('/security/2fa/verify/', {'code': '111111'})
        r = self.client.post('/security/2fa/verify/', {'code': totp.totp_at(device.secret)})
        self.assertContains(r, 'Too many')
        self.assertEqual(self.client.get('/api/units/').status_code, 403)

    @override_settings(**ON)
    def test_next_is_not_an_open_redirect(self):
        device = enrol(self.sup)
        self.client.force_login(self.sup)
        r = self.client.post('/security/2fa/verify/', {
            'code': totp.totp_at(device.secret), 'next': 'https://evil.example/'})
        self.assertEqual(r['Location'], '/dashboard/')

    @override_settings(**ON)
    def test_verification_is_audited(self):
        from auditlog.models import LogEntry
        device = enrol(self.sup)
        self.client.force_login(self.sup)
        self.client.post('/security/2fa/verify/', {'code': totp.totp_at(device.secret)})
        reprs = list(LogEntry.objects.values_list('object_repr', flat=True))
        self.assertTrue(any('TwoFactorVerified' in x for x in reprs), reprs)

    @override_settings(**ON, TWOFACTOR_SESSION_HOURS=1)
    def test_session_proof_expires(self):
        device = enrol(self.sup)
        self.client.force_login(self.sup)
        self.client.post('/security/2fa/verify/', {'code': totp.totp_at(device.secret)})
        s = self.client.session
        s['gsp_2fa_at'] = s['gsp_2fa_at'] - 2 * 3600
        s.save()
        self.assertEqual(self.client.get('/api/units/').status_code, 403)

    def test_reset_command(self):
        enrol(self.sup)
        out = StringIO()
        call_command('reset_2fa', 'sup', stdout=out)
        self.assertFalse(TotpDevice.objects.filter(user=self.sup).exists())


class LoginPageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.sup = make_user('sup', policy.SUPERVISOR)
        self.sup.set_password('Correct-horse-1')
        self.sup.save()

    def test_page_renders_on_both_urls(self):
        for url in ('/login/', '/api-auth/login/'):
            r = self.client.get(url)
            self.assertContains(r, 'Staff sign in')
            self.assertContains(r, 'name="password"')
            self.assertContains(r, 'csrfmiddlewaretoken')

    def test_wrong_password_shows_error(self):
        r = self.client.post('/login/', {'username': 'sup', 'password': 'nope'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Check your username')   # generic: does not say which part was wrong

    def test_login_redirects_to_next(self):
        r = self.client.post('/login/', {'username': 'sup', 'password': 'Correct-horse-1', 'next': '/dashboard/'})
        self.assertRedirects(r, '/dashboard/', fetch_redirect_response=False)

    def test_external_next_ignored(self):
        r = self.client.post('/login/', {'username': 'sup', 'password': 'Correct-horse-1',
                                         'next': 'https://evil.example/'})
        self.assertNotIn('evil.example', r['Location'])

    @override_settings(**ON)
    def test_full_two_step_flow(self):
        device = enrol(self.sup)
        r = self.client.post('/login/', {'username': 'sup', 'password': 'Correct-horse-1', 'next': '/dashboard/'})
        self.assertEqual(r.status_code, 302)
        r = self.client.get(r['Location'], follow=False)           # dashboard -> 2FA page
        self.assertEqual(r.status_code, 302)
        self.assertIn('/security/2fa/verify/', r['Location'])
        page = self.client.get(r['Location'])
        self.assertContains(page, 'Enter your code')
        done = self.client.post('/security/2fa/verify/',
                                {'code': totp.totp_at(device.secret), 'next': '/dashboard/'})
        self.assertRedirects(done, '/dashboard/', fetch_redirect_response=False)

    @override_settings(**ON)
    def test_login_page_itself_is_reachable_under_enforcement(self):
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get('/login/').status_code, 302)   # already signed in -> forwarded on
