"""
Camera health and detector accuracy. Pure Python (no Django).

Accuracy here means: of the alerts an operator has decided on, how many were
confirmed. It is the number authorities will ask for, and it is only meaningful
with enough decisions behind it, so every figure carries its sample size.
"""

ONLINE_SECONDS = 5 * 60
STALE_SECONDS = 60 * 60
MIN_DECIDED = 20           # fewer decisions than this: show the figure but call it "too few to judge"
OVERDUE_MINUTES = 5        # a pending alert older than this needs someone's attention


def health(last_seen, now):
    """('online'|'stale'|'offline'|'never', seconds since last contact or None)."""
    if last_seen is None:
        return 'never', None
    age = max(0.0, (now - last_seen).total_seconds())
    if age <= ONLINE_SECONDS:
        return 'online', age
    return ('stale' if age <= STALE_SECONDS else 'offline'), age


def precision(confirmed, dismissed):
    """Share of decided alerts that were real, or None when nothing has been decided."""
    decided = confirmed + dismissed
    return None if decided == 0 else confirmed / decided


def confidence_label(decided):
    return 'enough to judge' if decided >= MIN_DECIDED else 'too few to judge'


def tally(events, key):
    """
    events: [{'camera','kind','status', ...}]. Returns {key_value: {'confirmed','dismissed','pending','linked',
    'decided','precision','sample'}} counting CONFIRMED/DISMISSED/PENDING/LINKED.
    """
    out = {}
    for e in events:
        row = out.setdefault(e[key], {'confirmed': 0, 'dismissed': 0, 'pending': 0, 'linked': 0})
        s = e['status']
        if s == 'CONFIRMED':
            row['confirmed'] += 1
        elif s == 'DISMISSED':
            row['dismissed'] += 1
        elif s == 'PENDING':
            row['pending'] += 1
        elif s == 'LINKED':
            row['linked'] += 1
    for row in out.values():
        row['decided'] = row['confirmed'] + row['dismissed']
        row['precision'] = precision(row['confirmed'], row['dismissed'])
        row['sample'] = confidence_label(row['decided'])
    return out


def median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def review_seconds(events):
    """Seconds from receipt to decision, for decided events."""
    return [(e['reviewed_at'] - e['received_at']).total_seconds()
            for e in events
            if e.get('reviewed_at') and e.get('received_at') and e['reviewed_at'] >= e['received_at']]


def overdue(events, now, minutes=OVERDUE_MINUTES):
    """Pending alerts nobody has looked at for too long, oldest first."""
    rows = [e for e in events if e['status'] == 'PENDING'
            and (now - e['received_at']).total_seconds() > minutes * 60]
    return sorted(rows, key=lambda e: e['received_at'])
