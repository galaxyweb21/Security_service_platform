"""
Face cases: identify a person captured at a serious crime, then (only with a second person's approval) follow their later sightings.

    POST /api/face-sightings/                       camera -> platform (X-Camera-Key): {"camera","embedding":[128 numbers],"detected_at"}
    POST /api/face-cases/                           open a case: {"case_ref","reason","embedding":[...] or "sighting_id", "incident": id?}
    GET  /api/face-cases/                           your cases (approvers see cases waiting for approval)
    GET  /api/face-cases/<id>/                      one case. Candidates are masked until an officer confirms one.
    POST /api/face-cases/<id>/confirm/              {"person_id","note","saw_footage":true,"saw_registry":true} -> full registry record
    POST /api/face-cases/<id>/request-track/        {"reason"}
    POST /api/face-cases/<id>/approve-track/        a supervisor who is NOT the requester or the case opener; the track ends by itself
    POST /api/face-cases/<id>/decline-track/        {"reason"}
    GET  /api/face-cases/<id>/track/                the sightings of the confirmed person's face, in time order, while approved
    POST /api/face-cases/<id>/close/

Every call is audited. Nothing here acts on a person; it only informs a human who must decide. Whole feature is off unless
settings.FACE_TRACKING_ENABLED (on in demo environments only by default).
"""

import hashlib
import json
from datetime import timedelta, timezone as dt_timezone

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core import face_tracking as ft
from core.audit import clean, log_access
from core.net import mask_pin
from core.permissions import CanApproveFaceTracking, CanOpenFaceCases
from core.regions import REGION_NAMES
from core.throttles import FaceQueryThrottle
from identities.models import FaceEmbedding, Person
from incidents.camera_views import _camera_from

from .models import FaceCase, FaceSighting, Incident

NOTICE = ('Possible matches only. A score is not a probability. A person must compare the images and decide. '
          'This demo uses synthetic embeddings; real use needs NIA authorisation (L.I. 2523), a data protection impact assessment '
          'and an independent accuracy and bias test.')
SIGHTINGS_PER_MINUTE = 120


def _enabled():
    if not getattr(settings, 'FACE_TRACKING_ENABLED', False):
        raise Http404()


def _err(message, status=400):
    return Response({'error': message}, status=status)


def _case(pk):
    case = FaceCase.objects.select_related('created_by', 'confirmed_person', 'track_requested_by').filter(pk=pk).first()
    if case is None:
        raise Http404()
    return case


def _embedding_hash(embedding):
    return hashlib.sha256(json.dumps([round(float(x), 6) for x in embedding]).encode()).hexdigest()


def _masked(person, cand):
    return {'person_id': person.id, 'ghana_card': mask_pin(person.ghana_card_pin), 'gender': person.gender,
            'region': REGION_NAMES.get(person.region, person.region), 'score': cand['score'], 'band': cand['band']}


def _profile(person):
    detail = getattr(person, 'registry_detail', None)
    out = {'person_id': person.id, 'ghana_card': person.ghana_card_pin, 'name': person.full_name,
           'date_of_birth': person.date_of_birth.isoformat(), 'gender': person.gender,
           'region': REGION_NAMES.get(person.region, person.region), 'hometown': person.hometown, 'is_wanted': person.is_wanted}
    if detail is not None:
        out.update(house_address=detail.house_address, digital_address=detail.digital_address, district=detail.district,
                   home_latitude=detail.latitude, home_longitude=detail.longitude, phone=detail.phone,
                   occupation=detail.occupation, next_of_kin=detail.next_of_kin,
                   fingerprint_on_file=bool(detail.fingerprint_ref), photo_on_file=bool(detail.photo_ref), synthetic=detail.is_synthetic)
    return out


def _summary(case, request):
    """Case facts without any candidate or person details (what an approver or a list needs)."""
    return {'id': case.id, 'case_ref': case.case_ref, 'reason': case.reason, 'status': case.status,
            'incident': case.incident_id, 'opened_by': case.created_by.username, 'opened_at': case.created_at,
            'confirmed': case.confirmed_person_id is not None,
            'confirmed_ghana_card': mask_pin(case.confirmed_person.ghana_card_pin) if case.confirmed_person_id else None,
            'confirm_note': case.confirm_note, 'track_requested_by': case.track_requested_by.username if case.track_requested_by_id else None,
            'track_reason': case.track_reason, 'track_until': case.track_until}


def _expire_if_needed(case):
    if case.status == 'TRACKING' and case.track_until and timezone.now() > case.track_until:
        case.status, case.closed_at = 'CLOSED', timezone.now()
        case.save(update_fields=['status', 'closed_at'])
    return case


# ---- camera side -------------------------------------------------------------------------------------------------------------

@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def sighting_ingest(request):
    _enabled()
    camera, data = _camera_from(request)
    if camera is None:
        return _err('Camera not recognised.', 401)
    key = 'face-ingest:' + camera.code
    cache.add(key, 0, 60)
    try:
        if cache.incr(key) > SIGHTINGS_PER_MINUTE:
            return _err('Too many sightings from this camera.', 429)
    except ValueError:
        cache.set(key, 1, 60)
    emb = data.get('embedding')
    if not ft.valid_embedding(emb):
        return _err('embedding must be %d finite numbers.' % ft.EMBEDDING_SIZE)
    now = timezone.now()
    when = parse_datetime(str(data.get('detected_at', ''))) if data.get('detected_at') else now
    if when is None:
        return _err('detected_at is not a valid time.')
    if timezone.is_naive(when):
        when = timezone.make_aware(when, dt_timezone.utc)
    if when > now + timedelta(seconds=60) or when < now - timedelta(hours=ft.SIGHTING_RETENTION_HOURS):
        return _err('detected_at is outside the accepted window.')
    FaceSighting.objects.create(camera=camera, detected_at=when, embedding=[float(x) for x in emb])
    return Response({'stored': True}, status=201)


@api_view(['POST'])
@permission_classes([CanOpenFaceCases])
def demo_escape(request):
    """
    DEMO ONLY. Same as `manage.py face_demo_sighting`, for a host with no shell: simulated sightings of one synthetic person along the
    registered cameras. Refused unless DEMO_ENVIRONMENT is on. Creates nothing but made-up sightings.
    """
    _enabled()
    if not getattr(settings, 'DEMO_ENVIRONMENT', False):
        return _err('Simulated sightings are only available in a demo environment.', 403)
    from io import StringIO
    from django.core.management import call_command
    from django.core.management.base import CommandError
    out = StringIO()
    try:
        call_command('face_demo_sighting', stdout=out)
    except CommandError as exc:
        return _err(str(exc))
    log_access(request, 'FaceDemoEscape', 'demo')
    return Response({'created': True, 'detail': 'Simulated sightings created (synthetic).'}, status=201)


# ---- officer side ------------------------------------------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([CanOpenFaceCases])
def recent_sightings(request):
    """Faces cameras saw in the last 24 hours, to pick the crime-scene face from. No embedding, no name, no image."""
    _enabled()
    since = timezone.now() - timedelta(hours=ft.SIGHTING_RETENTION_HOURS)
    rows = FaceSighting.objects.select_related('camera').filter(detected_at__gte=since).order_by('-detected_at')[:60]
    log_access(request, 'FaceSightingList', 'recent', shown=len(rows))
    return Response({'results': [{'id': s.id, 'camera': s.camera.code, 'camera_name': s.camera.name, 'detected_at': s.detected_at} for s in rows]})


@api_view(['GET', 'POST'])
@permission_classes([CanOpenFaceCases])
@throttle_classes([FaceQueryThrottle])
def case_collection(request):
    _enabled()
    if request.method == 'GET':
        qs = FaceCase.objects.select_related('created_by', 'confirmed_person', 'track_requested_by')
        rows = [_summary(c, request) for c in qs.filter(created_by=request.user)[:100]]
        return Response({'results': rows})
    d = request.data if isinstance(request.data, dict) else {}
    problem = ft.check_case_text(str(d.get('case_ref', '')), str(d.get('reason', '')))
    if problem:
        return _err(problem)
    probe = d.get('embedding')
    if probe is None and d.get('sighting_id'):
        s = FaceSighting.objects.filter(pk=d.get('sighting_id')).first() if str(d.get('sighting_id')).isdigit() else None
        probe = s.embedding if s else None
    if not ft.valid_embedding(probe):
        return _err('Give a face as embedding (%d numbers) or a sighting_id.' % ft.EMBEDDING_SIZE)
    incident = None
    if d.get('incident'):
        incident = Incident.objects.filter(pk=d.get('incident')).first() if str(d.get('incident')).isdigit() else None
        if incident is None:
            return _err('That incident does not exist.')
    registry = [{'id': e.person_id, 'embedding': e.embedding} for e in FaceEmbedding.objects.all()]
    found = ft.rank_candidates([float(x) for x in probe], registry)
    case = FaceCase.objects.create(case_ref=str(d['case_ref']).strip()[:60], reason=str(d['reason']).strip()[:300], incident=incident,
                                   created_by=request.user, probe_hash=_embedding_hash(probe), probe_embedding=[float(x) for x in probe],
                                   candidates=found)
    log_access(request, 'FaceCaseOpen', case.id, case_ref=case.case_ref, reason=case.reason, probe_sha256=case.probe_hash,
               candidates=len(found))
    people = {p.id: p for p in Person.objects.filter(id__in=[c['id'] for c in found])}
    return Response({'case': _summary(case, request), 'notice': NOTICE,
                     'candidates': [_masked(people[c['id']], c) for c in found if c['id'] in people]}, status=201)


@api_view(['GET'])
@permission_classes([CanOpenFaceCases])
def case_detail(request, pk):
    _enabled()
    case = _expire_if_needed(_case(pk))
    if case.created_by_id != request.user.id:
        return _err('This case belongs to another officer.', 403)
    out = {'case': _summary(case, request), 'notice': NOTICE}
    if case.confirmed_person_id:
        out['person'] = _profile(case.confirmed_person)
    else:
        people = {p.id: p for p in Person.objects.filter(id__in=[c['id'] for c in case.candidates])}
        out['candidates'] = [_masked(people[c['id']], c) for c in case.candidates if c['id'] in people]
    log_access(request, 'FaceCaseView', case.id, status=case.status)
    return Response(out)


@api_view(['GET'])
@permission_classes([CanApproveFaceTracking])
def waiting_for_approval(request):
    """What a supervisor decides on: the case, who asked, why, and which masked card was confirmed. No face, no name."""
    _enabled()
    qs = FaceCase.objects.select_related('created_by', 'confirmed_person', 'track_requested_by').filter(status='TRACK_REQUESTED')
    log_access(request, 'FaceApprovalQueueView', 'queue', waiting=qs.count())
    return Response({'results': [_summary(c, request) for c in qs[:100]],
                     'track_hours': ft.TRACK_HOURS})


@api_view(['POST'])
@permission_classes([CanOpenFaceCases])
def case_confirm(request, pk):
    _enabled()
    d = request.data if isinstance(request.data, dict) else {}
    with transaction.atomic():
        case = FaceCase.objects.select_for_update().filter(pk=pk).first()
        if case is None:
            raise Http404()
        if case.created_by_id != request.user.id:
            return _err('This case belongs to another officer.', 403)
        if case.status != 'OPEN':
            return _err('This case is already %s.' % case.status.lower(), 409)
        problem = ft.check_confirmation(str(d.get('note', '')), d.get('saw_footage') is True, d.get('saw_registry') is True)
        if problem:
            return _err(problem)
        pid = d.get('person_id')
        if not any(str(c['id']) == str(pid) for c in case.candidates):
            return _err('That person is not among this case\'s candidates.')
        person = Person.objects.select_related('registry_detail').get(pk=int(pid))
        case.status, case.confirmed_person = 'CONFIRMED', person
        case.confirmed_by, case.confirmed_at = request.user, timezone.now()
        case.confirm_note = clean(d['note'], 300)
        case.save()
    log_access(request, 'FaceCaseConfirm', case.id, ghana_card=mask_pin(person.ghana_card_pin), note=case.confirm_note)
    return Response({'case': _summary(case, request), 'person': _profile(person), 'notice': NOTICE})


@api_view(['POST'])
@permission_classes([CanOpenFaceCases])
def case_request_track(request, pk):
    _enabled()
    d = request.data if isinstance(request.data, dict) else {}
    with transaction.atomic():
        case = FaceCase.objects.select_for_update().filter(pk=pk).first()
        if case is None:
            raise Http404()
        if case.created_by_id != request.user.id:
            return _err('This case belongs to another officer.', 403)
        if case.status != 'CONFIRMED':
            return _err('Tracking can only be requested after an officer confirms a person (status is %s).' % case.status, 409)
        reason = str(d.get('reason', '')).strip()
        if len(reason) < ft.MIN_REASON:
            return _err('Say why tracking is needed (at least %d characters).' % ft.MIN_REASON)
        case.status, case.track_requested_by, case.track_reason = 'TRACK_REQUESTED', request.user, clean(reason, 300)
        case.save()
    log_access(request, 'FaceTrackRequest', case.id, reason=case.track_reason)
    return Response({'case': _summary(case, request)})


def _decision(request, pk, approve):
    _enabled()
    d = request.data if isinstance(request.data, dict) else {}
    with transaction.atomic():
        case = FaceCase.objects.select_for_update().filter(pk=pk).first()
        if case is None:
            raise Http404()
        if case.status != 'TRACK_REQUESTED':
            return _err('There is no request waiting for a decision.', 409)
        if request.user.id in (case.track_requested_by_id, case.created_by_id):
            return _err('A different person must decide. You opened or requested this.', 403)
        if approve:
            now = timezone.now()
            case.status, case.track_approved_by, case.track_approved_at = 'TRACKING', request.user, now
            case.track_until = now + timedelta(hours=ft.TRACK_HOURS)
        else:
            reason = str(d.get('reason', '')).strip()
            if len(reason) < ft.MIN_NOTE:
                return _err('Say why (at least %d characters).' % ft.MIN_NOTE)
            case.status, case.track_requested_by, case.track_reason = 'CONFIRMED', None, ''
        case.save()
    log_access(request, 'FaceTrackApprove' if approve else 'FaceTrackDecline', case.id,
               until=case.track_until or '', reason=clean(d.get('reason', ''), 200))
    return Response({'case': _summary(case, request)})


@api_view(['POST'])
@permission_classes([CanApproveFaceTracking])
def case_approve_track(request, pk):
    return _decision(request, pk, True)


@api_view(['POST'])
@permission_classes([CanApproveFaceTracking])
def case_decline_track(request, pk):
    return _decision(request, pk, False)


@api_view(['GET'])
@permission_classes([CanOpenFaceCases])
def case_track(request, pk):
    _enabled()
    case = _expire_if_needed(_case(pk))
    if case.created_by_id != request.user.id:
        return _err('This case belongs to another officer.', 403)
    if case.status != 'TRACKING':
        return _err('Tracking is not approved for this case, or its time has ended.', 409)
    now = timezone.now()
    since = case.created_at - timedelta(minutes=ft.LOOKBACK_MINUTES)
    until = min(now, case.track_until)
    rows = FaceSighting.objects.select_related('camera').filter(detected_at__gte=since, detected_at__lte=until)[:5000]
    sightings = [{'id': s.id, 'camera': s.camera.code, 'name': s.camera.name, 'lat': s.camera.latitude, 'lon': s.camera.longitude,
                  'at': s.detected_at, 'embedding': s.embedding} for s in rows]
    subject = FaceEmbedding.objects.filter(person_id=case.confirmed_person_id).first()
    points, summary = ft.build_track(subject.embedding if subject else [], sightings, since, until)
    log_access(request, 'FaceTrackView', case.id, points=summary['points'], cameras=summary['cameras'])
    return Response({'case': _summary(case, request), 'points': points, 'summary': summary, 'ends_at': case.track_until,
                     'notice': NOTICE + ' A step marked implausible cannot be one person, so one of the two sightings is a different face.'})


@api_view(['POST'])
@permission_classes([CanOpenFaceCases])
def case_close(request, pk):
    _enabled()
    case = _case(pk)
    if case.created_by_id != request.user.id:
        return _err('This case belongs to another officer.', 403)
    if case.status != 'CLOSED':
        case.status, case.closed_at = 'CLOSED', timezone.now()
        case.save(update_fields=['status', 'closed_at'])
        log_access(request, 'FaceCaseClose', case.id)
    return Response({'case': _summary(case, request)})


# ---- the page ----------------------------------------------------------------------------------------------------------------

from django.contrib.auth.decorators import login_required  # noqa: E402
from django.core.exceptions import PermissionDenied  # noqa: E402
from django.shortcuts import render  # noqa: E402


@login_required
def page(request):
    from core import policy
    _enabled()
    can_open = policy.has_any_role(request.user, policy.FACE_CASE_ROLES)
    can_approve = policy.has_any_role(request.user, policy.FACE_TRACK_APPROVE_ROLES)
    if not (can_open or can_approve):
        raise PermissionDenied('Your role cannot use face cases.')
    log_access(request, 'FaceCasePageView', 'page')
    return render(request, 'core/face_cases.html', {'can_open': can_open, 'can_approve': can_approve, 'notice': NOTICE,
                                                    'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True), 'track_hours': ft.TRACK_HOURS})
