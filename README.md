# BabaFy

## Local setup

Use Python 3.10 or newer. Install dependencies and copy `.env.example` to `.env`:

```sh
python -m pip install -r requirements.txt
```

Set `SECRET_KEY` to a random value before using login sessions. `DB_PATH` and
`AVATAR_UPLOAD_DIR` default to local files in the project directory. Set
`FLASK_DEBUG=1` only for local development.

## Render web service

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app --workers 1 --threads 4 --bind 0.0.0.0:$PORT`

Set these environment variables in Render:

- `SECRET_KEY`: a long, random secret; required at startup on Render.
- `MAIL_API_KEY`: Resend API key.
- `MAIL_FROM`: sender address verified with Resend, for example
  `BabaFy <no-reply@your-verified-domain.example>`.
- `DB_PATH`: optional SQLite file path. It does not make the database durable.
- `AVATAR_UPLOAD_DIR`: optional avatar directory. It does not make uploads durable.
- `FLASK_DEBUG`: leave unset or set to `0` in production.

Render supplies `PORT`; do not set it manually.

`mailer.py` sends with Resend over HTTPS. If `MAIL_API_KEY` is unset, it prints
the OTP to the console for local development. API/configuration failures return
`False` instead of raising a network exception. This repository currently has
no `/verify` route or OTP caller, so the mail helper is not wired into a route.

Render Free's local disk is ephemeral. SQLite data, avatars, and post media can
be lost on redeploy or spin-down; changing `DB_PATH` or `AVATAR_UPLOAD_DIR`
does not prevent that. Use a managed database, object storage such as Cloudflare
R2, and external backups before relying on production data. The app logs this
warning on Render; the current SQLite and local-file adapters are the seams to
replace with those durable services.

## Local Gunicorn smoke test

On Linux or WSL, run:

```sh
gunicorn app:app --workers 1 --threads 4 --bind 127.0.0.1:8000
```

Open `http://127.0.0.1:8000`. Native Windows is not supported by Gunicorn; use
WSL or test locally with `python app.py`.
