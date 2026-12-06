"""Rows for the live map layer: unresolved incidents that have an exact position."""

from django.db.models import Q

from .models import Incident

LIVE_LIMIT = 300
FIELDS = ('id', 'incident_type', 'severity', 'region', 'location_description',
          'latitude', 'longitude', 'reported_at')


def live_rows(limit=LIVE_LIMIT):
    """(rows, without_position): newest unresolved incidents with coordinates, and how many lack them."""
    open_qs = Incident.objects.filter(is_resolved=False)
    missing = open_qs.filter(Q(latitude__isnull=True) | Q(longitude__isnull=True)).count()
    rows = []
    for row in (open_qs.exclude(latitude__isnull=True).exclude(longitude__isnull=True)
                .order_by('-reported_at').values(*FIELDS)[:limit]):
        row['reported_at'] = row['reported_at'].isoformat()
        row['kind'] = 'incident'
        rows.append(row)
    return rows + report_rows(limit), missing


def report_rows(limit=LIVE_LIMIT):
    """Citizen reports still waiting for a decision that have an exact position."""
    from citizens.models import CitizenReport
    rows = []
    qs = (CitizenReport.objects.filter(status__in=['NEW', 'ACKNOWLEDGED'], duplicate_of__isnull=True,
                                       latitude__isnull=False, longitude__isnull=False)
          .order_by('-created_at'))
    for r in qs[:limit]:
        rows.append({
            'id': r.pk, 'kind': 'report', 'incident_type': (r.category or '').upper(),
            'severity': 'CRITICAL' if r.is_emergency else (r.suggested_severity or 'MEDIUM'),
            'region': r.region, 'location_description': r.address_hint or ('Citizen report ' + r.reference),
            'latitude': r.latitude, 'longitude': r.longitude, 'reported_at': r.created_at.isoformat(),
            'corroborations': r.corroboration_count,
        })
    return rows
