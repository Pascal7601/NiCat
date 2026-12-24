# NiCat

NiCat helps MMU BBIT students prepare for exams using reviewed questions. Django and PostgreSQL handle academic content and grading. The Next.js interface supports document contributions, staff review, timed exams and results.

[Current plan](docs/BASELINE.md) · [Journey checks and estimates](docs/JOURNEYS.md) · [GitHub issues](https://github.com/Pascal7601/NiCat/issues) · [Historical plans](docs/archive/roadmaps/)

## Current scope

One independent reviewer can publish an eligible question to the bank. Students can launch untimed practice from the bank or take published timed exams. This is a development pilot.

## Local startup with Docker Compose

Start Docker Desktop with Linux containers or Docker Engine with Compose v2. From the checkout root, run:

```bash
docker compose up --build
```

Open [localhost:3000](http://localhost:3000) and register. Keep this terminal open. Compose starts PostgreSQL, applies migrations, loads the historical unit catalogue and runs Django, Next.js, ClamAV and the upload worker. The scanner may need several minutes on first start. No host Python, Node, PostgreSQL or AI key is needed.

For background startup use `docker compose up --build -d`. Check `docker compose ps -a`. The migration service should exit with code 0. To stop, use `docker compose down` and keep the volumes. For staff access, optional sample questions and troubleshooting see the [local Compose guide](docs/LOCAL_COMPOSE.md).

## Alternative development setup without app containers

1. Follow the [backend setup and PostgreSQL restore guide](docs/BACKEND_BASELINE.md). Use the committed migrations. For development keep the local database running, select config.settings.local and run the commands below from the repository root in the configured shell.
2. Use a private upload directory outside the checkout. Consult the backend guide for worker settings, ClamAV and OCR. Keep credentials and real academic materials out of Git.
3. Start the frontend in another shell using Node 22 and the committed npm lockfile.

```bash
export DJANGO_SETTINGS_MODULE=config.settings.local
python backend/manage.py migrate --noinput
python backend/manage.py createsuperuser
python backend/manage.py seed_dsa_pilot
python backend/manage.py runserver 127.0.0.1:8000
```

The seed creates a draft. Follow the [DSA pilot guide](docs/DSA_PILOT.md) before publishing reviewed content.

```bash
cd frontend
npm ci
export NICAT_API_URL=http://127.0.0.1:8000/api/v1
export NICAT_APP_ORIGIN=http://localhost:3000
npm run dev
```

Open [NiCat](http://localhost:3000) at the configured origin. Check [API health](http://127.0.0.1:8000/health/) and [API docs](http://127.0.0.1:8000/api/v1/docs/). Schema coverage is tracked in [#29](https://github.com/Pascal7601/NiCat/issues/29).

## JWT API usage

```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"student@example.com","password":"YOUR_PASSWORD"}'
# Returns access, refresh and user. Replace $ACCESS with the returned access value:
curl http://127.0.0.1:8000/api/v1/exams/ \
  -H "Authorization: Bearer $ACCESS"
```

**Security:** do not store refresh JWTs in browser localStorage. See [JWT_AUTH](docs/JWT_AUTH.md) for the recommended Next.js server-side BFF design. Login/logout passwords and tokens must never enter analytics or logs.

## Navigation

- [HTTP contract](docs/API_CONTRACT_V1.md) · [TypeScript SDK](frontend-contract/nicat-api.ts)
- [DSA pilot](docs/DSA_PILOT.md) · [Source data](data/dsa_pilot_questions.json)
- [Migration/test gate](docs/MIGRATIONS_AND_TESTS.md) · [Quality/security](docs/QUALITY_AND_SECURITY.md)
- [Architecture](docs/ARCHITECTURE.md) · [Engineering decisions](docs/DECISIONS.md) · [Changelog](CHANGELOG.md)
- [Phase 1 baseline](docs/phase1_baseline/) and [Sprint 02 baseline](docs/PHASE2_SPRINT02_REPORT.md)

### Working policy

- Archived academic documents are not an officially verified 2026 curriculum. Track source provenance.
- Do not distribute copyrighted original notes/papers until rights are cleared.
- For written assessments, no provisional percentage is presented as final.
- No published question edits in place; create a new revision when a verified correction is needed.
- Database-level immutability, MFA, password reset, Redis throttling, monitoring and deployment security hardening remain release gates.
