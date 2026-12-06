#!/usr/bin/env bash
# Render start step: routine jobs in the background (no cron on the free plan), then the web server (HTTP + WebSockets).
set -o errexit
python manage.py run_housekeeping &
exec daphne -b 0.0.0.0 -p "${PORT:-10000}" ghana_security_platform.asgi:application
