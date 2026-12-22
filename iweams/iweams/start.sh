#!/bin/sh
# Runs IWEAMS on a Mac or Linux computer.
set -e
cd "$(dirname "$0")"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || { echo "IWEAMS needs Python 3.12 or newer."; exit 1; }
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
[ -f .env ] || .venv/bin/python setup_env.py
.venv/bin/python manage.py migrate --verbosity 0
.venv/bin/python manage.py seed_demo
echo "IWEAMS is at http://127.0.0.1:8000. Press Ctrl+C to stop."
exec .venv/bin/python manage.py runserver 127.0.0.1:8000 --noreload


