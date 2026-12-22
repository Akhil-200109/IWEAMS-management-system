#!/bin/bash
# Sets up or updates IWEAMS on PythonAnywhere. Run it in a PythonAnywhere Bash console.
set -e
umask 077
cd "$(dirname "$0")"
PROJECT="$PWD"
HOST="${1:-$USER.pythonanywhere.com}"
WSGI="/var/www/$(echo "$HOST" | tr '.-' '__')_wsgi.py"

if [ ! -f "$WSGI" ]; then
  echo "First create the web app: Web tab, Add a new web app, Manual configuration, Python 3.13. Then run this again."
  exit 1
fi
if grep -qs '^IWEAMS_ENV=local' .env; then
  echo "This folder has settings and sample accounts from your own computer. Upload a fresh copy of the zip instead."
  exit 1
fi
[ -x .venv/bin/python ] || python3.13 -m venv .venv
.venv/bin/pip install --quiet --no-cache-dir -r requirements.txt
[ -f .env ] || .venv/bin/python setup_env.py "$HOST"
if ! grep -Eq '^SMTP_USER=.+' .env || ! grep -Eq '^SMTP_PASSWORD=.+' .env; then
  echo "Now open .env in the Files tab, fill in SMTP_USER and SMTP_PASSWORD, and run this again."
  exit 0
fi
.venv/bin/python manage.py check --deploy --fail-level ERROR
.venv/bin/python manage.py migrate --verbosity 0
.venv/bin/python manage.py collectstatic --noinput --verbosity 0
chmod 600 .env db.sqlite3
cat > "$WSGI" <<PY
import os
import sys

sys.path.insert(0, "$PROJECT")
os.environ["DJANGO_SETTINGS_MODULE"] = "iweams.settings"

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
PY
echo
echo "Done. On the Web tab:"
echo "  1. Set Virtualenv to $PROJECT/.venv"
echo "  2. Turn on Force HTTPS"
echo "  3. Press Reload"
echo "Then create your main admin account here:  .venv/bin/python manage.py createsuperuser"
echo "Your site: https://$HOST"
