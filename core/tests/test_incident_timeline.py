from datetime import datetime, timedelta, timezone

from core import incident_timeline as tl

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)


def ev(kind, minutes, title='x', who=''):
    return {'ts': T0 + timedelta(minutes=minutes), 'kind': kind, 'title': title, 'who': who, 'detail': ''}


def test_events_are_ordered_and_timed_from_the_first_signal():
    t = tl.build([ev('on_scene', 12), ev('report', 0), ev('incident', 3), ev('assigned', 4)])
    assert [e['kind'] for e in t] == ['report', 'incident', 'assigned', 'on_scene']
    assert t[0]['since_start'] == 0 and t[0]['since_prev'] is None
    assert t[3]['since_start'] == 720 and t[3]['since_prev'] == 480


def test_long_gap_is_marked_only_at_or_over_the_limit():
    t = tl.build([ev('report', 0), ev('incident', 9), ev('assigned', 19)])
    assert [e['long_gap'] for e in t] == [False, False, True]
    assert tl.summary(t)['long_gaps'] == 1


def test_same_minute_steps_keep_a_sensible_order():
    t = tl.build([ev('assigned', 5), ev('incident', 5), ev('report', 5)])
    assert [e['kind'] for e in t] == ['report', 'incident', 'assigned']


def test_summary_headlines_and_empty_timeline():
    t = tl.build([ev('report', 0), ev('incident', 2), ev('on_scene', 14), ev('cleared', 40)])
    s = tl.summary(t)
    assert s['to_incident'] == 120 and s['to_first_arrival'] == 840 and s['to_last_step'] == 2400
    assert tl.summary(tl.build([]))['steps'] == 0 and tl.summary([])['to_last_step'] is None


def test_response_events_follow_the_stages_and_mark_a_cancelled_unit():
    r = {'unit': 'POL-1', 'assigned_at': T0, 'assigned_by': 'disp', 'en_route_at': T0 + timedelta(minutes=2), 'on_scene_at': None,
         'cleared_at': T0 + timedelta(minutes=5), 'status': 'CANCELLED', 'updated_by': 'officer', 'note': 'false alarm'}
    kinds = [e['kind'] for e in tl.response_events(r)]
    assert kinds == ['assigned', 'en_route', 'cancelled']
    assert tl.response_events(r)[-1]['detail'] == 'false alarm'


def test_events_without_a_time_are_left_out():
    assert tl.build([{'ts': None, 'kind': 'report', 'title': 'x', 'who': '', 'detail': ''}, ev('incident', 1)])[0]['kind'] == 'incident'
