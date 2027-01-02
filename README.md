# BabaFy

BabaFy is a community-focused social networking web app. Members can share
text, photos, and videos, find and follow people, and keep in touch through
replies, likes, reposts, direct messages, and notifications.

## Features

- Create text, photo, and video posts; reply, like, and repost.
- Search for members, view profiles, and follow or unfollow accounts.
- Send private messages and receive activity notifications.
- Responsive interface with light and dark themes.

## Technology

BabaFy uses Python, Flask, Jinja2, and SQLite. PythonAnywhere serves the Flask
app using its WSGI configuration; Gunicorn is not used there.

## Run locally

Use Python 3.10 or newer. In PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Set `SECRET_KEY` in `.env` to a long, random value before using login sessions.
`DB_PATH` and `AVATAR_UPLOAD_DIR` can be changed to choose local storage paths.
Set `FLASK_DEBUG=1` only for local development.

## Deploy to PythonAnywhere

### 1. Upload the project and install dependencies

Create a PythonAnywhere web app with **Manual configuration** and Python 3.12.
In a Bash console, clone the repository into your home directory and install
its requirements in a virtual environment:

```bash
cd ~
git clone https://github.com/mangelievans/baba.git Sociallink
mkvirtualenv --python=/usr/bin/python3.12 babafy-venv
workon babafy-venv
cd ~/Sociallink
pip install -r requirements.txt
```

In the Web tab, set the virtualenv to
`/home/<your-username>/.virtualenvs/babafy-venv`.

### 2. Configure secrets and storage

Create a private `.env` file in `~/Sociallink` (do not commit it). Set at least:

```dotenv
SECRET_KEY=replace-with-a-long-random-secret
DB_PATH=/home/<your-username>/Sociallink/baba.db
AVATAR_UPLOAD_DIR=/home/<your-username>/Sociallink/static/uploads/avatars
FLASK_DEBUG=0
```

If you later connect the email helper to a verification flow, also add
`MAIL_API_KEY` and `MAIL_FROM` to `.env`; do not put the real values in GitHub.

The app stores post media in `~/Sociallink/static/uploads/posts`. Keep the
database and all upload directories under your PythonAnywhere home directory,
not `/tmp`. The home directory persists across web-app reloads, but account
storage is limited: monitor usage and keep backups outside the account.

**Preserve existing data before the first web-app reload.** `baba.db` and most
uploaded files are intentionally not tracked by Git. Back up the local database
and uploads, transfer them to the corresponding paths above, and only then
reload the PythonAnywhere app. If the app starts before the existing database
is uploaded, it will create a new empty database.

### 3. Configure the WSGI file

Open the WSGI configuration file linked from the Web tab. Replace its Flask
example with the following, changing the home path to your PythonAnywhere
username:

```python
import os
import sys
from dotenv import load_dotenv

project_home = "/home/<your-username>/Sociallink"
if project_home not in sys.path:
    sys.path.insert(0, project_home)

load_dotenv(os.path.join(project_home, ".env"))
os.environ["PYTHONANYWHERE"] = "1"

from app import app as application
```

The marker tells BabaFy it is running behind PythonAnywhere HTTPS, enables
secure session cookies, and makes startup fail clearly if `SECRET_KEY` is
missing. PythonAnywhere imports the WSGI variable named `application`; do not
call `app.run()` or start Gunicorn from the WSGI file.

### 4. Map static files and reload

In the Web tab's **Static files** section, add:

| URL | Directory |
| --- | --- |
| `/static/` | `/home/<your-username>/Sociallink/static/` |

This mapping serves CSS, JavaScript, and post media. Profile photos are served
by the Flask `/uploads/avatars/...` route. Save the WSGI file, then use the Web
tab's **Reload** button. Check the error log there if the site does not start.

## Email and external services

`mailer.py` sends verification email through Resend's HTTPS API when
`MAIL_API_KEY` and `MAIL_FROM` are configured. Check that your PythonAnywhere
account can make outbound HTTPS requests to `api.resend.com` before relying on
email delivery; account-level network restrictions may apply. The mail helper
currently is not connected to a `/verify` route or other OTP flow.

## Backups and operations

Back up `baba.db`, avatar uploads, and post uploads regularly to storage outside
the PythonAnywhere account. A persistent home directory is not a backup, and
account storage limits apply. Keep `.env` private and maintain a tested copy of
the database and uploads before deploying changes.

PythonAnywhere references:

- [Flask apps and WSGI configuration](https://help.pythonanywhere.com/pages/Flask/)
- [Environment variables for web apps](https://help.pythonanywhere.com/pages/EnvironmentVariables/)
- [Static files mappings](https://help.pythonanywhere.com/pages/StaticFiles/)
- [Supported Python versions](https://help.pythonanywhere.com/pages/PythonVersions/)
