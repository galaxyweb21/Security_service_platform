"""Oversight review page: usage patterns from the audit trail, with findings for a human reviewer to check."""

from datetime import timedelta

from auditlog.models import LogEntry
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from . import csv_export, oversight, policy
from .audit import log_access

MAX_ROWS = 20000


@login_required
def oversight_review(request):
    if not policy.has_any_role(request.user, policy.AUDIT_READ_ROLES):
        raise PermissionDenied('Your role cannot read the oversight review.')
    days = oversight.clean_days(request.GET.get('days'))
    now = timezone.now()
    qs = (LogEntry.objects.filter(timestamp__gte=now - timedelta(days=days))
          .order_by('-timestamp').values('timestamp', 'object_repr', 'actor__username')[:MAX_ROWS])
    entries = [{'ts': r['timestamp'], 'kind': oversight.kind_of(r['object_repr']), 'user': r['actor__username']} for r in qs]
    s = oversight.summarise(entries, now, days)
    part = request.GET.get('part', 'findings')
    if request.GET.get('download') == 'csv':
        tables = {
            'findings': (['Level', 'Person', 'What was seen', 'Detail'], [[f['level'], f['user'], f['title'], f['detail']] for f in s['findings']]),
            'people': (['Person', 'All entries', 'Sensitive', 'Busiest hour', 'Refused', 'Exports'],
                       [[p['user'], p['total'], p['sensitive'], p['peak_hour'], p['denied'], p['exports']] for p in s['people']]),
            'daily': (['Day', 'Entries'], [[d.isoformat(), n] for d, n in s['daily']]),
            'kinds': (['Kind of entry', 'Count'], [[k, n] for k, n in s['by_kind']]),
        }
        if part not in tables:
            part = 'findings'
        log_access(request, 'OversightExport', '%s-%dd' % (part, days))
        resp = HttpResponse(csv_export.to_csv(*tables[part]), content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = 'attachment; filename="oversight-%s-%dd.csv"' % (part, days)
        return resp
    top = max([n for _d, n in s['daily']] + [1])
    daily = [{'day': d, 'n': n, 'bar': int(100 * n / top)} for d, n in s['daily']]
    chain = None
    try:
        from .audit_seals import verify_trail
        chain = verify_trail()
    except Exception:                       # the page must still open if the seal check cannot run
        chain = None
    log_access(request, 'OversightReview', '%dd' % days)
    return render(request, 'core/oversight_review.html', {
        'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True), 'days': days, 'choices': oversight.ALLOWED_DAYS,
        'now': now, 's': s, 'daily': daily, 'chain': chain, 'truncated': len(entries) >= MAX_ROWS,
    })
