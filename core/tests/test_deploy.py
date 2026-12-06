"""Hosted-deployment helpers. Plain unittest, so both the Django runner and pytest collect it."""

import unittest
from datetime import datetime, timedelta, timezone

from core import housekeeping
from core.demo_bootstrap import plan
from ghana_security_platform.deploy_env import host_settings, parse_database_url


class DatabaseUrlTests(unittest.TestCase):
    def test_a_render_style_url_becomes_a_django_entry(self):
        d = parse_database_url('postgresql://gsp:p%40ss@dpg-abc-a/ghana_security_services')
        self.assertEqual((d['NAME'], d['USER'], d['PASSWORD'], d['HOST'], d['PORT']), ('ghana_security_services', 'gsp', 'p@ss', 'dpg-abc-a', '5432'))
        self.assertEqual(d['ENGINE'], 'django.db.backends.postgresql')

    def test_port_is_kept(self):
        self.assertEqual(parse_database_url('postgres://u:p@h:6543/db')['PORT'], '6543')

    def test_empty_or_other_databases_are_ignored(self):
        for bad in (None, '', '   ', 'mysql://u:p@h/db', 'postgres://u:p@h/', 'not a url'):
            self.assertIsNone(parse_database_url(bad), bad)


class HostTests(unittest.TestCase):
    def test_the_platform_host_is_allowed_with_its_https_origin(self):
        self.assertEqual(host_settings('Ghana-App.onrender.com'), (['ghana-app.onrender.com'], ['https://ghana-app.onrender.com']))

    def test_nothing_unusual_is_let_in(self):
        for bad in (None, '', ' ', 'a.com/path', 'a b.com'):
            self.assertEqual(host_settings(bad), ([], []), bad)


class BootstrapPlanTests(unittest.TestCase):
    GOOD = 'a-long-demo-password'

    def test_refuses_on_anything_that_is_not_a_demo(self):
        with self.assertRaises(ValueError):
            plan(False, self.GOOD, False)
        with self.assertRaises(ValueError):                  # even when the demo already exists: the guard comes first
            plan(False, self.GOOD, True)

    def test_needs_a_long_password(self):
        for bad in ('', None, 'short'):
            with self.assertRaises(ValueError):
                plan(True, bad, False)

    def test_does_nothing_when_already_prepared(self):
        self.assertEqual(plan(True, '', True), [])

    def test_a_fresh_demo_gets_every_step_in_order(self):
        self.assertEqual(plan(True, self.GOOD, False), ['users', 'data', 'registry', 'units', 'cameras'])


class HousekeepingTests(unittest.TestCase):
    NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    def test_everything_is_due_the_first_time(self):
        self.assertEqual(len(housekeeping.due({}, self.NOW)), len(housekeeping.TASKS))

    def test_only_jobs_past_their_interval_are_due(self):
        last = {t[1]: self.NOW - timedelta(seconds=30) for t in housekeeping.TASKS}
        self.assertEqual(housekeeping.due(last, self.NOW), [])
        last['escalate_camera_alerts'] = self.NOW - timedelta(minutes=2)
        self.assertEqual([t[1] for t in housekeeping.due(last, self.NOW)], ['escalate_camera_alerts'])

    def test_face_data_cleanup_is_scheduled_at_least_hourly(self):
        t = [t for t in housekeeping.TASKS if t[1] == 'prune_face_sightings'][0]
        self.assertLessEqual(t[3], timedelta(hours=1))

    def test_every_job_names_a_real_command_file(self):
        import os
        root = os.path.dirname(os.path.dirname(__file__))
        found = set()
        for dirpath, _, files in os.walk(os.path.dirname(root)):
            if dirpath.endswith(os.path.join('management', 'commands')):
                found.update(f[:-3] for f in files if f.endswith('.py'))
        for t in housekeeping.TASKS:
            self.assertIn(t[1], found, t[1])


if __name__ == '__main__':
    unittest.main()
