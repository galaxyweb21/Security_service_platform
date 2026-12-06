"""
Integration tests for citizen registration and reporting. These need Django:

    DJANGO_DEBUG=1 python manage.py test citizens
"""

import re
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from citizens import sms
from citizens.models import CitizenProfile, CitizenReport, PhoneOtp
from core.tests.test_api_security import SecurityTestCase, make_user
from incidents.models import Incident

CARD = 'GHA-123456789-0'
PHONE = '024 123 4567'
PASSWORD = 'a-long-test-password-9'


def last_code():
    return re.search(r'is (\d{6})', sms.outbox[-1][1]).group(1)


@override_settings(SMS_BACKEND='locmem')
class CitizenTestCase(SecurityTestCase):
    def setUp(self):
        super().setUp()
        sms.outbox.clear()

    def register(self, phone=PHONE, card=CARD, **over):
        data = {'full_name': 'Ama Mensah', 'phone': phone, 'id_type': 'GHANA_CARD', 'id_country': '',
                'id_number': card, 'password': PASSWORD, 'password2': PASSWORD, 'consent': 'on'}
        data.update(over)
        return self.client.post('/report/register/', data)

    def make_citizen(self, phone=PHONE, card=CARD):
        """Registered, verified and signed in."""
        self.register(phone, card)
        response = self.client.post('/report/verify/', {'code': last_code()})
        self.assertEqual(response.status_code, 302)
        return CitizenProfile.objects.get(phone='+233' + re.sub(r'\D', '', phone)[-9:])

    def report(self, **over):
        data = {'category': 'FIRE', 'description': 'Market stall is on fire near the taxi rank',
                'location_source': 'PIN', 'latitude': 6.69, 'longitude': -1.62}
        data.update(over)
        return self.client.post('/report/api/reports/', data, format='json')


class RegistrationTests(CitizenTestCase):
    def test_register_verify_and_report(self):
        response = self.register()
        self.assertRedirects(response, '/report/verify/', fetch_redirect_response=False)
        profile = CitizenProfile.objects.get()
        self.assertFalse(profile.user.is_active)                       # cannot sign in yet
        self.assertEqual(profile.phone, '+233241234567')
        self.assertEqual(profile.id_last4, '89-0')
        self.assertNotIn('123456789', profile.id_hash)
        self.assertEqual(profile.id_verification, 'UNVERIFIED')

        self.assertRedirects(self.client.post('/report/verify/', {'code': last_code()}), '/report/new/',
                             fetch_redirect_response=False)
        profile.refresh_from_db()
        self.assertTrue(profile.is_verified and profile.user.is_active)
        self.assertEqual(self.report().status_code, 201)

    def test_the_card_number_is_not_stored_anywhere(self):
        self.register()
        stored = ' '.join(str(v) for v in CitizenProfile.objects.values().first().values())
        self.assertNotIn('123456789', stored)

    def test_same_card_or_phone_cannot_open_a_second_account(self):
        self.make_citizen()
        self.client.logout()
        self.assertEqual(self.register(phone='0551112222').status_code, 200)         # same card
        self.assertIn('already exists', self.register(card='GHA-999999999-9').content.decode())   # same phone
        self.assertEqual(CitizenProfile.objects.count(), 1)

    def test_an_unconfirmed_attempt_does_not_block_the_real_owner(self):
        self.register()                                    # never confirmed
        self.client.logout()
        sms.outbox.clear()
        self.assertEqual(self.register().status_code, 302)
        self.assertEqual(CitizenProfile.objects.count(), 1)

    def test_bad_input_is_explained_and_creates_nothing(self):
        body = self.register(id_number='GHA-12-3', phone='123', password='short', consent='').content.decode()
        for text in ('Ghana Card number must look like', 'Enter a mobile number', 'agree to the privacy notice'):
            self.assertIn(text, body)
        self.assertEqual(CitizenProfile.objects.count(), 0)

    def test_ecowas_card_needs_issuing_country_and_not_ghana(self):
        body = self.register(id_type='ECOWAS_CARD', id_country='GHA', id_number='AB1234567').content.decode()
        self.assertIn('Ghanaian citizens register with their Ghana Card', body)
        self.assertEqual(self.register(id_type='ECOWAS_CARD', id_country='NGA', id_number='AB1234567',
                                       phone='+234 803 123 4567').status_code, 302)

    def test_honeypot_blocks_bots(self):
        self.register(website='http://spam.example')
        self.assertEqual(CitizenProfile.objects.count(), 0)

    @override_settings(SMS_BACKEND='')
    def test_registration_is_off_when_no_sms_backend_is_configured(self):
        self.assertEqual(self.register().status_code, 200)
        self.assertEqual(CitizenProfile.objects.count(), 0)


class OtpTests(CitizenTestCase):
    def test_wrong_codes_run_out_then_a_new_code_is_needed(self):
        self.register()
        for _ in range(5):
            self.client.post('/report/verify/', {'code': '000000'})
        body = self.client.post('/report/verify/', {'code': last_code()}).content.decode()
        self.assertIn('Too many wrong attempts', body)
        self.assertFalse(CitizenProfile.objects.get().is_verified)

    def test_expired_code_is_refused(self):
        self.register()
        PhoneOtp.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertIn('expired', self.client.post('/report/verify/', {'code': last_code()}).content.decode())

    def test_resend_is_rate_limited_and_old_codes_stop_working(self):
        self.register()
        first = last_code()
        self.assertIn('wait', self.client.post('/report/verify/', {'resend': '1'}).content.decode())
        PhoneOtp.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        self.client.post('/report/verify/', {'resend': '1'})
        self.assertEqual(len(sms.outbox), 2)
        if first != last_code():
            self.assertIn('Wrong code', self.client.post('/report/verify/', {'code': first}).content.decode())

    def test_the_code_is_never_stored_in_clear(self):
        self.register()
        self.assertNotIn(last_code(), PhoneOtp.objects.get().code_hash)


class SignInTests(CitizenTestCase):
    def test_sign_in_with_phone_and_password(self):
        self.make_citizen()
        self.client.post('/report/logout/')
        self.assertEqual(self.client.post('/report/login/', {'phone': '0241234567', 'password': PASSWORD}).status_code, 302)
        self.assertEqual(self.client.get('/report/new/').status_code, 200)

    def test_wrong_password_and_lockout(self):
        self.make_citizen()
        self.client.post('/report/logout/')
        for _ in range(5):
            self.assertEqual(self.client.post('/report/login/', {'phone': '0241234567', 'password': 'nope'}).status_code, 200)
        locked = self.client.post('/report/login/', {'phone': '0241234567', 'password': PASSWORD})
        self.assertEqual(locked.status_code, 200)                       # right password still refused while locked

    def test_unknown_numbers_get_the_same_answer(self):
        known = self.client.post('/report/login/', {'phone': '0501112222', 'password': 'x'}).content.decode()
        self.assertIn('Wrong number or password', known)

    def test_login_redirect_cannot_leave_the_citizen_area(self):
        self.make_citizen()
        self.client.post('/report/logout/')
        response = self.client.post('/report/login/?next=https://evil.example/', {'phone': '0241234567', 'password': PASSWORD})
        self.assertEqual(response['Location'], '/report/new/')

    def test_suspended_citizens_cannot_report(self):
        profile = self.make_citizen()
        profile.status = 'SUSPENDED'
        profile.save()
        self.assertEqual(self.client.get('/report/new/').status_code, 302)
        self.assertIn(self.report().status_code, (302, 401, 403))


class ReportTests(CitizenTestCase):
    def test_anonymous_visitors_cannot_report(self):
        self.assertEqual(self.report().status_code, 401)

    def test_validation_errors_come_back_per_field(self):
        self.make_citizen()
        body = self.report(category='', description='x', latitude=51.5, longitude=-0.12).json()['errors']
        self.assertTrue({'category', 'description', 'location'} <= set(body))
        self.assertEqual(CitizenReport.objects.count(), 0)

    def test_report_stores_location_triage_and_reference(self):
        self.make_citizen()
        body = self.report(location_source='GPS', accuracy_m=12.4, is_emergency=True).json()
        report = CitizenReport.objects.get(reference=body['reference'])
        self.assertEqual((report.region, report.accuracy_m, report.suggested_severity), ('AS', 12.4, 'HIGH'))
        self.assertEqual(report.triage['incident_type'], 'FIRE')
        self.assertEqual(report.status, 'NEW')

    def test_retry_with_the_same_token_does_not_duplicate(self):
        self.make_citizen()
        first = self.report(client_token='abc-123')
        second = self.report(client_token='abc-123')
        self.assertEqual((first.status_code, second.status_code), (201, 200))
        self.assertEqual(first.json()['reference'], second.json()['reference'])
        self.assertEqual(CitizenReport.objects.count(), 1)

    def test_rate_limit_per_hour(self):
        self.make_citizen()
        for i in range(5):
            self.assertEqual(self.report(latitude=6.69 + i * 0.1).status_code, 201)
        response = self.report(latitude=8.0)
        self.assertEqual(response.status_code, 429)
        self.assertIn('112', response.json()['errors']['detail'])

    def test_nearby_reports_of_the_same_event_are_linked(self):
        self.make_citizen()
        first = self.report().json()['reference']
        second = self.report(latitude=6.6905, longitude=-1.6205).json()['reference']
        primary = CitizenReport.objects.get(reference=first)
        linked = CitizenReport.objects.get(reference=second)
        primary.refresh_from_db()
        self.assertEqual(linked.duplicate_of_id, primary.pk)
        self.assertEqual(primary.corroboration_count, 1)

    def test_address_only_report_works(self):
        self.make_citizen()
        response = self.report(location_source='ADDRESS', region='NR', address_hint='Near Tamale Central Mosque',
                               latitude=None, longitude=None)
        self.assertEqual(response.status_code, 201)

    def test_citizens_only_see_their_own_reports(self):
        self.make_citizen()
        mine = self.report().json()['reference']
        self.client.post('/report/logout/')
        self.make_citizen(phone='0551112222', card='GHA-555555555-5')
        self.assertNotIn(mine, self.client.get('/report/mine/').content.decode())

    def test_closing_an_account_erases_personal_data_but_keeps_the_report(self):
        profile = self.make_citizen()
        ref = self.report().json()['reference']
        self.client.post('/report/close-account/')
        profile.refresh_from_db()
        self.assertEqual((profile.phone, profile.id_hash, profile.full_name, profile.status), (None, None, 'Closed account', 'CLOSED'))
        self.assertFalse(profile.user.is_active)
        self.assertTrue(CitizenReport.objects.filter(reference=ref).exists())


class CitizensAreNotStaffTests(CitizenTestCase):
    def test_a_citizen_session_opens_no_staff_door(self):
        self.make_citizen()
        for url in ('/api/incidents/', '/api/persons/', '/api/vehicles/', '/api/units/', '/api/audit/',
                    '/api/flag-requests/', '/api/citizen-reports/'):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.get('/dashboard/').status_code, 403)
        self.assertEqual(self.client.get('/admin/').status_code, 302)               # sent to the admin login

    def test_staff_are_sent_away_from_the_citizen_form(self):
        self.login('Police')
        self.assertRedirects(self.client.get('/report/new/'), '/dashboard/', fetch_redirect_response=False)


class StaffSideTests(CitizenTestCase):
    def send_report(self, **over):
        self.make_citizen()
        ref = self.report(**over).json()['reference']
        self.client.post('/report/logout/')
        return CitizenReport.objects.get(reference=ref)

    def test_reading_roles_see_reports_but_only_acting_roles_see_contact(self):
        report = self.send_report()
        self.login('NADMO')
        row = self.client.get('/api/citizen-reports/').json()['results'][0]
        self.assertEqual(row['reference'], report.reference)
        self.assertEqual(row['reporter'], {'hidden': True})
        self.client.logout()
        self.client.force_login(make_user('police_two', 'Police'))
        reporter = self.client.get(f'/api/citizen-reports/{report.pk}/').json()['reporter']
        self.assertEqual(reporter['phone'], '+233241234567')
        self.assertEqual(reporter['id'], 'GHA-*****89-0')
        self.assertIn('not verified', reporter['id_check'])
        self.assertNotIn('123456789', str(reporter))

    def test_anonymous_reports_hide_the_reporter_from_everyone_on_the_staff_side(self):
        report = self.send_report(anonymous_to_responders=True)
        self.login('Police')
        self.assertEqual(self.client.get(f'/api/citizen-reports/{report.pk}/').json()['reporter'], {'anonymous': True})

    def test_roles_without_incident_access_get_nothing(self):
        self.send_report()
        self.login('NIA_Operator')
        self.assertEqual(self.client.get('/api/citizen-reports/').status_code, 403)

    def test_promote_creates_an_incident_and_closes_linked_reports(self):
        first = self.send_report(is_emergency=True)
        self.client.post('/report/logout/')
        self.make_citizen(phone='0551112222', card='GHA-555555555-5')
        second = CitizenReport.objects.get(reference=self.report(latitude=6.6905, longitude=-1.6205).json()['reference'])
        self.client.post('/report/logout/')
        self.login('Police')
        response = self.client.post(f'/api/citizen-reports/{first.pk}/promote/', {}, format='json')
        self.assertEqual(response.status_code, 200)
        incident = Incident.objects.get()
        self.assertEqual((incident.incident_type, incident.severity, incident.region), ('FIRE', 'HIGH', 'AS'))
        self.assertIn(first.reference, incident.description)
        second.refresh_from_db()
        self.assertEqual((second.status, second.incident_id), ('PROMOTED', incident.pk))
        again = self.client.post(f'/api/citizen-reports/{first.pk}/promote/', {}, format='json')
        self.assertEqual(again.status_code, 409)                                   # no double incident
        self.assertEqual(Incident.objects.count(), 1)

    def test_reject_needs_a_reason_the_citizen_can_read(self):
        report = self.send_report()
        self.login('Police')
        self.assertEqual(self.client.post(f'/api/citizen-reports/{report.pk}/reject/', {}, format='json').status_code, 400)
        ok = self.client.post(f'/api/citizen-reports/{report.pk}/reject/', {'note': 'Checked: no fire at that address.'}, format='json')
        self.assertEqual(ok.status_code, 200)
        report.refresh_from_db()
        self.assertEqual((report.status, report.public_note), ('REJECTED', 'Checked: no fire at that address.'))

    def test_read_only_roles_cannot_act(self):
        report = self.send_report()
        self.login('NADMO')
        for verb in ('acknowledge', 'reject', 'promote'):
            self.assertEqual(self.client.post(f'/api/citizen-reports/{report.pk}/{verb}/', {'note': 'xxxxxx'}, format='json').status_code, 403)
        report.refresh_from_db()
        self.assertEqual(report.status, 'NEW')

    def test_dashboard_shows_the_panel_and_hides_it_from_roles_without_incident_access(self):
        self.login('Police')
        self.assertIn('id="citizenPanel"', self.client.get('/dashboard/').content.decode())
        self.client.logout()
        self.login('Oversight')
        self.assertNotIn('id="citizenPanel"', self.client.get('/dashboard/').content.decode())

    def test_emergency_report_raises_an_alert_without_personal_data(self):
        from core.models import AlertEvent
        with self.captureOnCommitCallbacks(execute=True):
            self.make_citizen()
            self.report(is_emergency=True)
        alert = AlertEvent.objects.filter(title__startswith='Citizen report').first()
        self.assertIsNotNone(alert)
        self.assertEqual(alert.severity, 'critical')
        self.assertNotIn('Ama', alert.detail + str(alert.metadata))
        self.assertNotIn('+233', alert.detail + str(alert.metadata))


@override_settings(CITIZEN_LANGUAGES='en,tw,ha')
class LanguageTests(SecurityTestCase):
    def test_language_cookie_translates_the_login_page(self):
        response = self.client.get('/report/lang/ha/?next=/report/login/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/report/login/')
        page = self.client.get('/report/login/').content.decode()
        self.assertIn('Lambar wayar hannu', page)
        self.assertIn('lang="ha"', page)
        self.assertIn('tel:112', page)                      # emergency numbers are never translated

    def test_default_is_english_and_unknown_codes_are_ignored(self):
        self.assertIn('Mobile number', self.client.get('/report/login/').content.decode())
        self.client.get('/report/lang/xx/')
        self.assertIn('Mobile number', self.client.get('/report/login/').content.decode())

    def test_next_cannot_redirect_off_site(self):
        response = self.client.get('/report/lang/tw/?next=https://evil.example/')
        self.assertEqual(response['Location'], '/report/')

    def test_disabled_language_is_not_accepted(self):
        self.client.get('/report/lang/ee/')                  # Eʋegbe is not enabled here
        self.assertIn('Mobile number', self.client.get('/report/login/').content.decode())


class PhotoTests(CitizenTestCase):
    """Photos: owner only, max three, cleaned, and every staff view audited."""

    def _jpeg(self):
        import io

        from PIL import Image
        out = io.BytesIO()
        Image.new('RGB', (64, 48), (10, 120, 10)).save(out, 'JPEG')
        return out.getvalue()

    def _upload(self, ref, data=None, name='p.jpg'):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post('/report/api/reports/%s/photos/' % ref,
                                {'photo': SimpleUploadedFile(name, data or self._jpeg(), 'image/jpeg')})

    def test_limits_cleaning_and_owner_only(self):
        self.make_citizen()
        ref = self.report().json()['reference']
        for _ in range(3):
            self.assertEqual(self._upload(ref).status_code, 201)
        self.assertEqual(self._upload(ref).status_code, 409)
        self.assertEqual(CitizenReport.objects.get(reference=ref).photos.count(), 3)
        other = CitizenReport.objects.get(reference=ref)
        other.photos.all().delete()
        self.assertEqual(self._upload(ref, b'<html>not a photo</html>').status_code, 400)
        self.client.logout()
        self.assertEqual(self._upload(ref).status_code, 401)

    def test_staff_view_is_role_limited_and_safe(self):
        self.make_citizen()
        ref = self.report().json()['reference']
        self._upload(ref)
        report = CitizenReport.objects.get(reference=ref)
        pid = report.photos.first().pk
        url = '/api/citizen-reports/%d/photo/%d/' % (report.pk, pid)
        self.client.logout()
        self.client.force_login(make_user('nia_photo', 'NIA_Operator'))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(make_user('police_photo', 'Police'))
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'image/jpeg')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        self.assertIn(pid, self.client.get('/api/citizen-reports/%d/' % report.pk).json()['photos'])


class OfflineTests(CitizenTestCase):
    def test_pwa_files_are_public_and_scoped(self):
        r = self.client.get('/report/sw.js')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Service-Worker-Allowed'], '/report/')
        self.assertIn('/report/new/', r.content.decode())
        m = self.client.get('/report/manifest.webmanifest').json()
        self.assertEqual(m['scope'], '/report/')

    def test_late_report_records_written_time_but_ignores_bad_ones(self):
        self.make_citizen()
        written = (timezone.now() - timedelta(minutes=45)).isoformat()
        ref = self.report(written_at=written, client_token='late-1').json()['reference']
        self.assertIn('written_at', CitizenReport.objects.get(reference=ref).triage)
        ref2 = self.report(written_at='2001-01-01T00:00:00Z', client_token='late-2').json()['reference']
        self.assertNotIn('written_at', CitizenReport.objects.get(reference=ref2).triage)
