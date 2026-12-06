"""
Integration tests for check requests (a unit sent to look at an unconfirmed alert). Need Django:

    python manage.py test incidents.tests.test_check_requests
"""

from datetime import timedelta
from unittest import mock

from auditlog.models import LogEntry
from django.contrib.auth.models import User
from django.utils import timezone

from citizens.models import CitizenReport
from core.tests.test_api_security import SecurityTestCase, make_user
from core.tests.test_units import make_unit
from incidents import camera_rules as rules
from incidents.models import Camera, CameraEvent, CheckRequest, Incident, ResponseUnit, UnitLocation


class CheckRequestTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.cam = Camera.objects.create(code='CAM-C1', name='Makola Junction', region='GA', latitude=5.5500, longitude=-0.2100,
                                         key_hash=rules.hash_key('k'))
        self.event = CameraEvent.objects.create(camera=self.cam, kind='VIOLENCE_SUSPECTED', confidence=0.8, detected_at=timezone.now())
        self.near = make_unit('POL-GA-NEAR', lat=5.5520, lon=-0.2110)
        self.far = make_unit('POL-GA-FAR', lat=5.70, lon=-0.10)
        self.fire = make_unit('GNFS-GA-1', agency='GNFS', lat=5.5510, lon=-0.2100)
        self.busy = make_unit('POL-GA-BUSY', lat=5.5500, lon=-0.2100, status='BUSY')

    def send(self, unit='POL-GA-NEAR', **extra):
        body = {'camera_event': self.event.pk, 'unit': unit}
        body.update(extra)
        return self.client.post('/api/check-requests/', body, format='json')

    # ---- who may do what ----
    def test_only_dispatchers_find_and_send(self):
        self.client.logout()
        self.assertIn(self.client.get('/api/check-requests/nearest/?camera_event=%d' % self.event.pk).status_code, (401, 403))
        for role in ('NADMO', 'Oversight', 'Police_Supervisor'):
            self.login(role)
            self.assertEqual(self.client.get('/api/check-requests/nearest/?camera_event=%d' % self.event.pk).status_code, 403, role)
            self.assertEqual(self.send().status_code, 403, role)
            self.assertEqual(self.client.get('/checks/').status_code, 403, role)

    # ---- nearest ----
    def test_nearest_lists_available_police_units_closest_first_and_is_audited(self):
        self.login('Police')
        r = self.client.get('/api/check-requests/nearest/?camera_event=%d' % self.event.pk)
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body['agency'], 'POLICE')
        self.assertEqual([u['code'] for u in body['units']], ['POL-GA-NEAR', 'POL-GA-FAR'])
        self.assertEqual(body['skipped_not_available'], 1)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='CheckNearest[').exists())

    def test_agency_follows_the_kind_of_alert_and_can_be_overridden(self):
        fire_event = CameraEvent.objects.create(camera=self.cam, kind='FIRE_SMOKE', confidence=0.9, detected_at=timezone.now())
        self.login('Police')
        r = self.client.get('/api/check-requests/nearest/?camera_event=%d' % fire_event.pk)
        self.assertEqual([u['code'] for u in r.json()['units']], ['GNFS-GA-1'])
        r = self.client.get('/api/check-requests/nearest/?camera_event=%d&agency=POLICE' % fire_event.pk)
        self.assertEqual(r.json()['agency'], 'POLICE')

    def test_a_fresh_live_position_beats_the_station(self):
        UnitLocation.objects.create(unit=self.far, latitude=5.5501, longitude=-0.2101, reported_at=timezone.now(), reported_by=make_user('lp', 'Police'))
        self.login('Police')
        r = self.client.get('/api/check-requests/nearest/?camera_event=%d' % self.event.pk)
        self.assertEqual(r.json()['units'][0]['code'], 'POL-GA-FAR')
        self.assertEqual(r.json()['units'][0]['basis'], 'live')

    def test_a_citizen_report_without_a_position_cannot_be_checked(self):
        rep = CitizenReport.objects.create(reference='GSP-NOPOS1', category='CRIME', description='noise', location_source='ADDRESS', region='GA')
        self.login('Police')
        self.assertEqual(self.client.get('/api/check-requests/nearest/?citizen_report=%d' % rep.pk).status_code, 409)

    # ---- sending ----
    def test_sending_makes_the_unit_busy_and_does_not_open_an_incident(self):
        self.login('Police')
        r = self.send(note='Look from the road first')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['status'], 'SENT')
        self.near.refresh_from_db()
        self.assertEqual(self.near.status, 'BUSY')
        self.assertEqual(Incident.objects.count(), 0)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, 'PENDING')
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='CheckSend[').exists())

    def test_busy_unit_and_decided_alert_are_refused_and_each_alert_has_a_cap(self):
        self.login('Police')
        self.assertEqual(self.send(unit='POL-GA-BUSY').status_code, 409)
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send().status_code, 409)                       # same unit is now busy
        for n in (2, 3):
            make_unit('POL-GA-X%d' % n, lat=5.55, lon=-0.21)
            self.assertEqual(self.send(unit='POL-GA-X%d' % n).status_code, 201)
        make_unit('POL-GA-X4', lat=5.55, lon=-0.21)
        self.assertEqual(self.send(unit='POL-GA-X4').status_code, 409)       # cap of 3 per alert
        self.event.status = 'DISMISSED'
        self.event.save()
        self.assertEqual(self.send(unit='POL-GA-FAR').status_code, 409)      # already decided

    # ---- the unit's side ----
    def sent(self):
        self.login('Police')
        return self.send().json()['id']

    def test_unit_crew_walks_it_through_and_reports_back(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup', 'Police_Supervisor'))
        url = '/api/check-requests/%d/advance/' % cid
        self.assertEqual(self.client.post(url, {'status': 'REPORTED', 'outcome': 'REAL', 'note': 'long enough note'}, format='json').status_code, 409)  # cannot skip
        self.assertEqual(self.client.post(url, {'status': 'EN_ROUTE'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(url, {'status': 'AT_PLACE'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(url, {'status': 'REPORTED', 'outcome': 'REAL', 'note': 'short'}, format='json').status_code, 400)
        r = self.client.post(url, {'status': 'REPORTED', 'outcome': 'REAL', 'note': 'Two men fighting, one injured, crowd gathering.'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['outcome'], 'REAL')
        self.near.refresh_from_db()
        self.assertEqual(self.near.status, 'AVAILABLE')
        self.assertEqual(Incident.objects.count(), 0)                         # the officer reports, a person still decides
        self.assertEqual(self.client.post(url, {'status': 'CANCELLED'}, format='json').status_code, 409)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='CheckAdvance[').exists())

    def test_an_update_sent_late_keeps_the_time_of_the_tap_and_is_audited(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup', 'Police_Supervisor'))
        url = '/api/check-requests/%d/advance/' % cid
        tapped = timezone.now() - timedelta(minutes=20)
        CheckRequest.objects.filter(pk=cid).update(sent_at=tapped - timedelta(minutes=5))
        r = self.client.post(url, {'status': 'EN_ROUTE', 'happened_at': tapped.isoformat()}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        check = CheckRequest.objects.get(pk=cid)
        self.assertLess(abs((check.en_route_at - tapped).total_seconds()), 1)
        entry = LogEntry.objects.filter(object_repr__startswith='CheckAdvance[').latest('timestamp')
        text = ' '.join(str(getattr(entry, a, '')) for a in ('changes', 'changes_text', 'additional_data'))
        self.assertIn('sent_late_seconds=', text)
        self.assertNotIn('sent_late_seconds=0', text)

    def test_a_tap_time_we_cannot_believe_is_replaced_by_server_time(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup', 'Police_Supervisor'))
        url = '/api/check-requests/%d/advance/' % cid
        before = timezone.now()
        future = (before + timedelta(hours=2)).isoformat()
        self.assertEqual(self.client.post(url, {'status': 'EN_ROUTE', 'happened_at': future}, format='json').status_code, 200)
        self.assertLess(CheckRequest.objects.get(pk=cid).en_route_at, before + timedelta(minutes=1))
        # older than six hours, and a time before the check was even sent, are both ignored
        ancient = (before - timedelta(hours=9)).isoformat()
        self.assertEqual(self.client.post(url, {'status': 'AT_PLACE', 'happened_at': ancient}, format='json').status_code, 200)
        self.assertGreater(CheckRequest.objects.get(pk=cid).at_place_at, before - timedelta(minutes=1))

    def test_a_bad_tap_time_is_a_clear_error_and_changes_nothing(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup', 'Police_Supervisor'))
        url = '/api/check-requests/%d/advance/' % cid
        for bad in ('yesterday', '2026-12-06T10:00:00'):                     # not a date / no time zone
            self.assertEqual(self.client.post(url, {'status': 'EN_ROUTE', 'happened_at': bad}, format='json').status_code, 400, bad)
        self.assertEqual(CheckRequest.objects.get(pk=cid).status, 'SENT')

    def test_a_replayed_queue_in_order_records_each_stage_at_its_own_time(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup', 'Police_Supervisor'))
        url = '/api/check-requests/%d/advance/' % cid
        t = timezone.now() - timedelta(minutes=30)
        CheckRequest.objects.filter(pk=cid).update(sent_at=t - timedelta(minutes=5))
        for status, minutes, extra in (('EN_ROUTE', 0, {}), ('AT_PLACE', 10, {}),
                                       ('REPORTED', 15, {'outcome': 'FALSE_ALARM', 'note': 'Only a bonfire behind the shop.'})):
            body = {'status': status, 'happened_at': (t + timedelta(minutes=minutes)).isoformat()}
            body.update(extra)
            self.assertEqual(self.client.post(url, body, format='json').status_code, 200, status)
        c = CheckRequest.objects.get(pk=cid)
        self.assertLess(abs((c.at_place_at - c.en_route_at).total_seconds() - 600), 2)
        self.assertLess(abs((c.reported_at - c.at_place_at).total_seconds() - 300), 2)
        self.near.refresh_from_db()
        self.assertEqual(self.near.status, 'AVAILABLE')

    def test_a_replay_of_something_already_done_is_a_conflict_the_page_treats_as_done(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup', 'Police_Supervisor'))
        url = '/api/check-requests/%d/advance/' % cid
        stamp = timezone.now().isoformat()
        self.assertEqual(self.client.post(url, {'status': 'EN_ROUTE', 'happened_at': stamp}, format='json').status_code, 200)
        r = self.client.post(url, {'status': 'EN_ROUTE', 'happened_at': stamp}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()['error'].startswith('Already '))              # unit_tracker.html relies on this wording

    def test_a_real_report_raises_an_alert_the_pop_up_can_recognise_and_a_false_alarm_does_not(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup', 'Police_Supervisor'))
        url = '/api/check-requests/%d/advance/' % cid
        self.client.post(url, {'status': 'EN_ROUTE'}, format='json')
        self.client.post(url, {'status': 'AT_PLACE'}, format='json')
        with mock.patch('incidents.check_service.broadcast_alert') as sent:
            self.client.post(url, {'status': 'REPORTED', 'outcome': 'REAL', 'note': 'Two men fighting, one injured.'}, format='json')
        args = sent.call_args[0]
        self.assertEqual((args[0], args[1]), ('incident', 'warn'))
        self.assertEqual(args[4]['outcome'], 'REAL')
        self.assertEqual(args[4]['check_id'], cid)                       # check_alert.js needs both
        self.assertIsInstance(args[4]['check_id'], int)

    def test_the_pop_up_script_is_on_the_dashboard_and_checks_page_for_dispatchers_only(self):
        self.login('Police')
        self.assertContains(self.client.get('/dashboard/'), '/static/core/check_alert.js')
        self.assertContains(self.client.get('/checks/'), '/static/core/check_alert.js')
        for role in ('Police_Supervisor', 'NADMO'):                       # may read incidents, cannot decide checks
            self.client.force_login(make_user('pop_' + role.lower(), role))
            dash = self.client.get('/dashboard/')
            if dash.status_code == 200:
                self.assertNotContains(dash, '/static/core/check_alert.js', msg_prefix=role)

    def test_the_list_the_pop_up_checks_is_refused_for_roles_that_cannot_decide(self):
        self.sent()
        self.login('NADMO')
        self.assertEqual(self.client.get('/api/check-requests/').status_code, 403)        # so the pop-up stays quiet for them

    def test_roles_with_no_dispatch_or_unit_role_cannot_see_or_update_and_cancel_frees_the_unit(self):
        cid = self.sent()
        self.login('NADMO')
        self.assertEqual(self.client.post('/api/check-requests/%d/advance/' % cid, {'status': 'EN_ROUTE'}, format='json').status_code, 403)
        self.assertEqual(self.client.get('/api/check-requests/?open=1').status_code, 403)
        self.client.force_login(User.objects.get(username='police_test'))        # same dispatcher as sent(): login() would clash on the name
        r = self.client.post('/api/check-requests/%d/advance/' % cid, {'status': 'CANCELLED', 'note': 'Cancelled by dispatcher'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.near.refresh_from_db()
        self.assertEqual(self.near.status, 'AVAILABLE')

    def test_unit_crew_sees_its_agencys_open_checks(self):
        cid = self.sent()
        self.client.force_login(make_user('crew_sup2', 'Police_Supervisor'))
        rows = self.client.get('/api/check-requests/?open=1').json()['results']
        self.assertEqual([r['id'] for r in rows], [cid])
        self.assertEqual(rows[0]['unit_code'], 'POL-GA-NEAR')

    # ---- pages ----
    def test_page_for_dispatchers_and_dashboard_link(self):
        self.login('Police')
        self.assertContains(self.client.get('/checks/'), 'does not open an incident')
        self.assertContains(self.client.get('/dashboard/'), '/checks/')
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='CheckPageView[').exists())

    def test_tracker_page_has_the_check_block(self):
        make_unit('POL-TR-1')
        self.login('Police')
        self.assertContains(self.client.get('/unit/track/'), 'id="check"')


class CheckDecisionTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.cam = Camera.objects.create(code='CAM-D1', name='Kaneshie', region='GA', latitude=5.5600, longitude=-0.2300, key_hash=rules.hash_key('k'))
        self.event = CameraEvent.objects.create(camera=self.cam, kind='VIOLENCE_SUSPECTED', confidence=0.8, detected_at=timezone.now())
        self.u1 = make_unit('POL-D-1', lat=5.5610, lon=-0.2300)
        self.u2 = make_unit('POL-D-2', lat=5.5620, lon=-0.2300)
        self.login('Police')
        self.dispatcher = User.objects.get(username='police_test')
        self.c1 = self.send('POL-D-1')
        self.c2 = self.send('POL-D-2')

    def send(self, unit):
        return self.client.post('/api/check-requests/', {'camera_event': self.event.pk, 'unit': unit}, format='json').json()['id']

    def report(self, cid, outcome='REAL', note='Two men fighting, one hurt.'):
        crew = make_user('crew_%d' % cid, 'Police_Supervisor')
        self.client.force_login(crew)
        for st in ('EN_ROUTE', 'AT_PLACE'):
            self.client.post('/api/check-requests/%d/advance/' % cid, {'status': st}, format='json')
        r = self.client.post('/api/check-requests/%d/advance/' % cid, {'status': 'REPORTED', 'outcome': outcome, 'note': note}, format='json')
        self.client.force_login(self.dispatcher)
        return r

    def decide(self, cid, decision):
        return self.client.post('/api/check-requests/%d/decide/' % cid, {'decision': decision}, format='json')

    def test_cannot_decide_before_the_unit_reports(self):
        self.assertEqual(self.decide(self.c1, 'CONFIRM').status_code, 409)

    def test_confirm_opens_the_incident_links_it_and_stands_down_other_units(self):
        self.report(self.c1)
        r = self.decide(self.c1, 'CONFIRM')
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body['decision'], 'CONFIRM')
        self.assertEqual(Incident.objects.count(), 1)
        self.assertEqual(body['incident'], Incident.objects.get().pk)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, 'CONFIRMED')
        other = CheckRequest.objects.get(pk=self.c2)
        self.assertEqual(other.status, 'CANCELLED')
        self.u2.refresh_from_db()
        self.assertEqual(self.u2.status, 'AVAILABLE')
        self.assertEqual(self.decide(self.c1, 'CONFIRM').status_code, 409)           # only once
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='CheckDecision[').exists())

    def test_dismiss_closes_the_alert_with_the_units_words_and_opens_no_incident(self):
        self.report(self.c1, outcome='FALSE_ALARM', note='Street theatre rehearsal, no danger.')
        self.assertEqual(self.decide(self.c1, 'DISMISS').status_code, 200)
        self.assertEqual(Incident.objects.count(), 0)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, 'DISMISSED')
        self.assertIn('Street theatre', self.event.review_note)

    def test_dispatcher_may_overrule_the_unit_and_only_dispatchers_decide(self):
        self.report(self.c1, outcome='REAL')
        self.client.force_login(make_user('crew_try', 'Police_Supervisor'))
        self.assertEqual(self.decide(self.c1, 'DISMISS').status_code, 403)
        self.client.force_login(self.dispatcher)
        self.assertEqual(self.decide(self.c1, 'DISMISS').status_code, 200)
        self.assertEqual(self.decide(self.c2, 'nonsense').status_code, 400)

    def test_citizen_report_decisions_and_the_citizen_never_sees_the_officers_words(self):
        rep = CitizenReport.objects.create(reference='GSP-DEC001', category='CRIME', description='shouting', location_source='PIN',
                                           region='GA', latitude=5.5600, longitude=-0.2300)
        make_unit('POL-D-3', lat=5.5605, lon=-0.2300)
        cid = self.client.post('/api/check-requests/', {'citizen_report': rep.pk, 'unit': 'POL-D-3'}, format='json').json()['id']
        self.report(cid, outcome='FALSE_ALARM', note='Neighbours arguing loudly, nobody hurt.')
        self.assertEqual(self.decide(cid, 'DISMISS').status_code, 200)
        rep.refresh_from_db()
        self.assertEqual(rep.status, 'REJECTED')
        self.assertNotIn('Neighbours', rep.public_note)

    def test_timeline_shows_the_check_steps(self):
        self.report(self.c1)
        self.decide(self.c1, 'CONFIRM')
        pk = Incident.objects.get().pk
        page = self.client.get('/incidents/%d/timeline/' % pk)
        self.assertContains(page, 'sent to check before the incident was opened')
        self.assertContains(page, 'reported: real')


class CheckPerformanceTests(SecurityTestCase):
    def test_report_shows_check_figures_and_counts_stuck_ones(self):
        cam = Camera.objects.create(code='CAM-P2', name='Perf Junction', region='GA', latitude=5.55, longitude=-0.21, key_hash=rules.hash_key('k'))
        ev = CameraEvent.objects.create(camera=cam, kind='CROWD', confidence=0.7, detected_at=timezone.now() - timedelta(minutes=50))
        unit = make_unit('POL-PF-1')
        now = timezone.now()
        old = CheckRequest.objects.create(source_kind='CAMERA', source_id=ev.pk, place_label='Perf Junction', latitude=5.55, longitude=-0.21, unit=unit)
        CheckRequest.objects.filter(pk=old.pk).update(sent_at=now - timedelta(minutes=45))          # open for 45 minutes: stuck
        done = CheckRequest.objects.create(source_kind='CAMERA', source_id=ev.pk, place_label='Perf Junction', latitude=5.55, longitude=-0.21,
                                           unit=unit, status='REPORTED', outcome='FALSE_ALARM', at_place_at=now - timedelta(minutes=5),
                                           reported_at=now - timedelta(minutes=3))
        self.login('Police')
        r = self.client.get('/reports/performance/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Checks: units sent to look at unconfirmed alerts')
        self.assertContains(r, '2 sent')
        self.assertContains(r, 'open for more than 30 minutes')
        self.assertContains(r, 'not any officer')
