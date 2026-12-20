# Put NeuroLearn on the internet

HTTPS is required for camera and microphone. GitHub Pages / Streamlit Cloud cannot run this app (it needs a Python backend).

1. Push this folder to a private GitHub repo (`.env` is git-ignored; never commit keys).
2. **Render**: New -> Blueprint -> pick the repo (reads `render.yaml`: web service + PostgreSQL). Set `GROQ_API_KEY` and `APP_URL` (your https URL).
   Railway / Fly.io / any Docker host also work. Start command: `uvicorn server.main:app --host 0.0.0.0 --port $PORT`.
3. Use **PostgreSQL** (`DATABASE_URL`) for real users. SQLite is only for local use; on most hosts its file is wiped at every redeploy.
4. Email (verification + password reset): configure either `SMTP_*` or `BREVO_API_KEY` plus `BREVO_SENDER`. Render Free blocks outbound SMTP, so use Brevo's HTTPS API there. Register and verify the sender address with the provider; follow its domain-authentication requirements.
5. Edit `static/legal/privacy.html` and `terms.html` ([BRACKETED] parts) and have a lawyer review them before launch.
6. Admin numbers: set `ADMIN_EMAILS`, sign in with that account, open `/api/admin/stats`.

## Scaling notes
- Rate limits and AI quotas live in memory of one process. With several workers/servers, move them to Redis.
- Each AI call costs money: `AI_DAILY_LIMIT` and the question cache (`QUESTION_CACHE_HIT`) control the bill.
- Back up the database regularly (managed Postgres has backups).

## What is verified, what is not
Tested here: backend suite on SQLite AND PostgreSQL 16 (170 checks), full browser tests in real Chrome (signup, consent, real SMTP verification mail, streaming, formulas,
photo question, mock exam, classes, 7 languages, offline mode, camera, accessibility).
NOT verified: a real deployment, `Dockerfile`/`render.yaml` builds, a real AI key and vision model, real users, real microphone.

7. Owner tools: `python -m server.admin reset-password user@example.com` and `python -m server.admin verify user@example.com` work even without an email server.
