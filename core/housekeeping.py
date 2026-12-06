"""
Which routine jobs are due. Pure Python, so it can be tested without Django.

A hosted free instance has no cron. `manage.py run_housekeeping` keeps these jobs going in a loop instead (one process next to the web server).
Every job here is something the README already says to schedule.
"""

from datetime import timedelta

# (name, management command, arguments, how often)
TASKS = (
    ('escalate camera alerts', 'escalate_camera_alerts', (), timedelta(minutes=1)),
    ('delete old face sightings', 'prune_face_sightings', (), timedelta(hours=1)),
    ('delete old unit positions', 'prune_unit_positions', (), timedelta(hours=1)),
    ('clear lapsed flags', 'lapse_flags', (), timedelta(hours=1)),
    ('trim live-alert replay', 'prune_alert_events', (), timedelta(hours=6)),
    ('delete old camera detections', 'prune_camera_events', (), timedelta(hours=6)),
)


def due(last_run, now, tasks=TASKS):
    """last_run: {command: datetime}. A job that has never run is due now. Returns the tasks to run, in order."""
    out = []
    for task in tasks:
        last = last_run.get(task[1])
        if last is None or now - last >= task[3]:
            out.append(task)
    return out
