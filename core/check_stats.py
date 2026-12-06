"""
How "send a unit to check" is working: how long units take to arrive and report, how often alerts turn out to be false, and how
often a dispatcher decides differently from the unit. Pure Python (no Django).

Slow or stuck checks are counted, not hidden: a check still open after STALE_MINUTES is shown as "not finished", because leaving
it out would flatter the numbers. STALE_MINUTES is a PLACEHOLDER for the agencies to set. The figures describe the system's work,
not any officer's performance.
"""

from .shift_summary import median, percentile

STALE_MINUTES = 30
OPEN = ('SENT', 'EN_ROUTE', 'AT_PLACE')


def _secs(a, b):
    if a is None or b is None or b < a:
        return None
    return (b - a).total_seconds()


def summarise(rows, now, stale_minutes=STALE_MINUTES):
    """
    rows: dicts with source_kind, status, outcome, decision, alert_at (when the camera saw it / the citizen reported it, or None),
    sent_at, at_place_at, reported_at. Returns counts and median / 90th-percentile times in seconds.
    """
    to_send = [s for s in (_secs(r.get('alert_at'), r['sent_at']) for r in rows) if s is not None]
    to_place = [s for s in (_secs(r['sent_at'], r.get('at_place_at')) for r in rows) if s is not None]
    to_report = [s for s in (_secs(r['sent_at'], r.get('reported_at')) for r in rows if r['status'] == 'REPORTED') if s is not None]
    reported = [r for r in rows if r['status'] == 'REPORTED']
    outcomes = {k: sum(1 for r in reported if r.get('outcome') == k) for k in ('REAL', 'FALSE_ALARM', 'UNCLEAR')}
    decided = [r for r in reported if r.get('decision')]
    overruled = sum(1 for r in decided if (r['decision'] == 'DISMISS' and r['outcome'] == 'REAL') or (r['decision'] == 'CONFIRM' and r['outcome'] == 'FALSE_ALARM'))
    stuck = sum(1 for r in rows if r['status'] in OPEN and (_secs(r['sent_at'], now) or 0) > stale_minutes * 60)
    return {
        'sent': len(rows), 'cancelled': sum(1 for r in rows if r['status'] == 'CANCELLED'), 'reported': len(reported),
        'open': sum(1 for r in rows if r['status'] in OPEN), 'stuck': stuck,
        'alert_to_sent_median': median(to_send), 'alert_to_sent_p90': percentile(to_send, 90),
        'to_place_median': median(to_place), 'to_place_p90': percentile(to_place, 90),
        'to_report_median': median(to_report), 'to_report_p90': percentile(to_report, 90),
        'outcomes': outcomes, 'false_alarm_pct': round(100.0 * outcomes['FALSE_ALARM'] / len(reported)) if reported else None,
        'decided': len(decided), 'confirmed': sum(1 for r in decided if r['decision'] == 'CONFIRM'),
        'dismissed': sum(1 for r in decided if r['decision'] == 'DISMISS'), 'overruled': overruled,
        'by_kind': {k: sum(1 for r in rows if r['source_kind'] == k) for k in ('CAMERA', 'REPORT')},
        'stale_minutes': stale_minutes,
    }
