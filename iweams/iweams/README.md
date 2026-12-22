# IWEAMS

Institution-Wide Engagement and Activity Management System. Students find and register for college events and keep their certificates. Faculty and admins run the events, mark attendance and issue certificates.

Built with Python, Django, SQLite, HTML, CSS and JavaScript. This is a new build based on the project report, not the original source code.

## Run it on Windows

1. Install Python 3.12 or newer from https://www.python.org/downloads/ and tick **Add python.exe to PATH**.
2. Unzip this folder, then double-click `start.bat`. The first start needs internet and takes a few minutes.
3. Your browser opens http://127.0.0.1:8000. Sample logins are in `demo-logins.txt`.

On a Mac or Linux computer, run `./start.sh`.

While IWEAMS runs on your own computer, emails aren't sent. Read them at http://127.0.0.1:8000/mailbox/ (also linked at the bottom of each public page).

## Put it on the internet with PythonAnywhere

1. Create an account at https://www.pythonanywhere.com.
2. In your Gmail account, turn on 2-step verification and create an app password. The site sends its emails with it.
3. On PythonAnywhere's **Web** tab, add a new web app. Choose **Manual configuration** and **Python 3.13**.
4. On the **Files** tab, upload the original `iweams.zip`. Don't upload the folder you ran on your computer, because it has sample accounts in it.
5. Open a Bash console and run:
   ```
   unzip iweams.zip
   bash iweams/pythonanywhere.sh
   ```
6. In the Files tab, open `iweams/.env` and fill in `SMTP_USER` (your Gmail address) and `SMTP_PASSWORD` (the app password). Set `COLLEGE_NAME` and `SIGNUP_EMAIL_DOMAINS` too. Run `bash iweams/pythonanywhere.sh` again.
7. Follow the last steps it prints, including creating the main admin account.

A free PythonAnywhere site switches off after a month unless you extend it on the Web tab, and has 512 MB of space.

Back up `db.sqlite3` and the `private_uploads` folder regularly. They hold all your data.

## Who can do what

| Role | Can do |
|---|---|
| Student | Sign up, register for events, upload certificates, download certificates issued by the college |
| Faculty, Admin | Create and edit events, see students, mark attendance, issue and add certificates |
| Main admin | All of the above, plus invite staff, turn accounts off, read contact messages, edit courses and trainers |

## Security

- Passwords are hashed with Argon2id, at least 10 characters long, and checked against common ones.
- New accounts must confirm their email and password. Reset links work once, for an hour.
- Login, sign-up, password reset, registration, upload and contact forms limit repeated attempts.
- Every page needs a login unless it is marked public, and each role is checked on the server.
- Uploads are checked by content, limited to 5 MB each and 350 MB in all (`UPLOAD_QUOTA_MB`), and only sent to people allowed to see them.
- The live site only works over HTTPS and sets a strict content policy, secure cookies and anti-framing headers.
- The main admin has a security log of logins, failed logins, blocked pages and account changes, and gets an email when a staff account is attacked.
- Set `SIGNUP_EMAIL_DOMAINS` in `.env` to your college's email domain before launch, so outsiders can't sign up.
- `.env` holds the secret key and mail password. Never share it or add it to Git. If it leaks, replace `SECRET_KEY` (this logs everyone out) and make a new Gmail app password.

## Tests

`.venv\Scripts\python.exe manage.py test` on Windows, or `.venv/bin/python manage.py test` elsewhere.

## Folders

- `iweams/` settings and web addresses
- `ems_accounts/` models, forms, views, tests, styling
- `templates/` pages and emails

## Keeping it up to date

Security fixes come out often for Django and Pillow. Every month or so, raise the versions in `requirements.txt`, run the tests, and start the site again.

When this was built, Pillow 13.0.0 had one open advisory, CVE-2026-137940. It affects ImageMath, which IWEAMS doesn't use. Move to 13.1.0 when it's released.
