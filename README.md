# NaijaPocket
Your Money. Your Control. Your Future.

A starter project for a Nigerian personal-finance tracker:
- Web: responsive HTML, CSS and JavaScript
- Backend: Django REST API
- Database/authentication: Supabase PostgreSQL + Supabase Auth
- Transactional email: Brevo
- File storage: Cloudflare R2
- Future mobile app: Expo / React Native

This starter records user-entered financial information. It does not hold, transfer, lend, or invest users' money.

## Run locally

### 1. Supabase
1. Create a Supabase project.
2. Run `supabase/schema.sql` in the Supabase SQL Editor.
3. Run `supabase/seed.sql`.
4. Enable email/password authentication.
5. Copy the project URL, anon key and service-role key.

### 2. Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill in Supabase values in .env
python manage.py runserver 8000
```
Health check: http://127.0.0.1:8000/api/health/

### 3. Website
Edit `web/config.js` and add the Supabase project URL and anon key.
From the project root:
```bash
python -m http.server 5500 --directory web
```
Open http://127.0.0.1:5500

### 4. Mobile starter
```bash
cd mobile
npm install
cp .env.example .env
npx expo start
```
For a physical phone, set the API URL to your computer's LAN IP, not 127.0.0.1.

## Integrations
- Supabase Auth is used by the browser/mobile clients; they pass the access token to Django.
- Django verifies the token with Supabase Auth and scopes database queries by user UUID.
- Brevo is used by the authenticated `POST /api/email/test/` endpoint.
- R2 upload URLs are created by authenticated `POST /api/files/presign/`.

Keep service-role, Brevo and R2 secrets in `backend/.env` only. Never place them in browser or mobile code.

## Before production
Set DEBUG=False, use HTTPS, restrict CORS, review and test RLS, add rate limiting/logging/backups, validate uploads, and obtain appropriate legal advice before adding payments, stored value, lending, bank aggregation or investment services.
