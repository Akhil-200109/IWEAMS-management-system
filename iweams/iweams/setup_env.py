"""Creates the .env settings file. Usage: python setup_env.py [your-site-address]"""
import secrets
import sys
from pathlib import Path

path = Path(__file__).resolve().parent / ".env"
if path.exists():
    print(".env already exists, so nothing was changed.")
    sys.exit()

key = secrets.token_urlsafe(50)
if len(sys.argv) > 1:
    host = sys.argv[1].removeprefix("https://").strip("/")
    path.write_text(
        f"""IWEAMS_ENV=production
SECRET_KEY={key}
ALLOWED_HOSTS={host}
COLLEGE_NAME=ABC College
CONTACT_EMAIL=

# Optional: only let these email domains sign up, for example college.ac.in
SIGNUP_EMAIL_DOMAINS=

# Gmail: turn on 2-step verification, then create an app password for this site.
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
""",
        encoding="utf-8",
    )
    print(f"Created .env for https://{host}. Fill in SMTP_USER and SMTP_PASSWORD before you start the site.")
else:
    path.write_text(f"IWEAMS_ENV=local\nSECRET_KEY={key}\nCOLLEGE_NAME=ABC College\n", encoding="utf-8")
    print("Created .env for running on this computer.")
path.chmod(0o600)
