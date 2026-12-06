#!/usr/bin/env bash
# Render build step: install, collect static files, migrate, prepare the demo (does nothing if it already exists).
set -o errexit
pip install --upgrade pip
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py bootstrap_demo
