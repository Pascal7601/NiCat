# Backend setup and recovery check

Run from the repository root with Python 3.13, PostgreSQL 16 client tools, Docker and Bash. Use a fresh shell without production settings. The following example starts a disposable loopback-only database on port 55432. Pick another port if it is occupied. The test role needs permission to create databases.

```bash
set -e
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export DJANGO_SETTINGS_MODULE=config.settings.test
export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 POSTGRES_USER=nicat POSTGRES_DB=nicat
export POSTGRES_PASSWORD="$(python -c 'import secrets; print(secrets.token_hex(24))')"
export PGHOST="$POSTGRES_HOST" PGPORT="$POSTGRES_PORT" PGUSER="$POSTGRES_USER"
export PGDATABASE="$POSTGRES_DB" PGPASSWORD="$POSTGRES_PASSWORD"
docker run --rm -d --name nicat-baseline-db -p "127.0.0.1:$PGPORT:5432" \
  -e POSTGRES_USER -e POSTGRES_DB -e POSTGRES_PASSWORD postgres:16
for attempt in {1..30}; do
  pg_isready -q && break
  sleep 1
done
pg_isready
python -m compileall -q backend
python -m unittest discover -s backend/tests -p test_domain_standalone.py
python backend/manage.py makemigrations --check --dry-run
python backend/manage.py migrate --noinput
python backend/manage.py migrate --check
python backend/manage.py check
pytest -q --cov=apps --cov-report=term-missing
ruff check backend
python -m pip check
```

## Restore drill

Use the same shell and the disposable cluster only. Compare both pairs of counts and check that Django recognises every migration in the restored copy. This exercises schema recovery on a fresh database. It does not prove production data or uploaded document recovery.

```bash
umask 077
scratch=$(mktemp -d)
pg_dump -Fc --no-owner -f "$scratch/nicat.dump"
createdb nicat_restore
pg_restore --exit-on-error --no-owner -d nicat_restore "$scratch/nicat.dump"
for db in nicat nicat_restore; do
  psql -X -v ON_ERROR_STOP=1 -d "$db" -c "SELECT count(*) FROM django_migrations" \
    -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
done
POSTGRES_DB=nicat_restore python backend/manage.py migrate --check
docker stop nicat-baseline-db
python backend/manage.py spectacular --file "$scratch/openapi.yaml" --validate
python -m pip_audit -r requirements.txt
```

Inspect the schema generation summary even if validation exits successfully. Record missing serializers separately from migration drift. If pip-audit cannot create a temporary environment, install the matching Python venv package or run `python -m pip_audit --local` in the fresh environment to inspect installed versions, including development packages. Keep the CI audit enabled.

## Optional upload worker

Use a separate disposable local database with `config.settings.local` and the same database variables in the web and worker shells. Set the following in both shells before starting Django. The document directory must be private, outside Git and outside served media or static directories.

```bash
export DJANGO_SETTINGS_MODULE=config.settings.local
export NICAT_DOCUMENT_PRIVATE_ROOT="$HOME/.nicat-dev/uploads"
export NICAT_DOCUMENT_INTAKE_ENABLED=true NICAT_STAFF_WORKSPACE_ENABLED=true
export NICAT_QUESTION_GENERATION_ENABLED=true NICAT_QUESTION_AI_PROVIDER=mock
export NICAT_QUESTION_AI_REMOTE_ENABLED=false
```

Start ClamAV with current signatures on localhost port 3310. For scanned PDFs install Tesseract with English data and set `NICAT_DOCUMENT_OCR_ENABLED=true`. Run migrations, then `python backend/manage.py runserver` in one shell and `python backend/manage.py nicat_process_uploads --once` in the other. Omit `--once` for continuous processing. Mock drafts cannot be published. Use synthetic files for smoke tests.

### Recover an upload

Match the student's upload reference to `document=` in worker output. A generation job has its own `job=` ID. Use the same database, private storage and environment as the worker.

- **Scanner error** — Check `NICAT_CLAMAV_HOST` and `NICAT_CLAMAV_PORT` from the worker. The continuous worker retries after service returns. With a one-shot worker, run another batch. A blocked file stays rejected.
- **PDF extraction error** — Check the original is readable and the worker has Tesseract, the configured language pack and OCR enabled. Run `python backend/manage.py nicat_retry_document_extraction DOCUMENT_UUID` to check eligibility. Repeat with `--confirm` to verify the file hash and scan again, then run the upload worker to generate drafts.
- **Failed generation** — Resolve the provider or content issue, then run `python backend/manage.py nicat_process_uploads --retry JOB_UUID`. Check the student history for one set of drafts awaiting review. Respect consent and withdrawal if processing is blocked.

Run `pytest -q backend/tests/test_upload_pipeline.py backend/tests/test_upload_review.py` on a disposable test database. The pipeline tests use synthetic files, a local mock provider and a simulated clean scan by default. Install Tesseract with English data to include OCR. To exercise the scanner socket, point the tests at an isolated test clamd with the following additional local signature in a .ndb file and set `NICAT_TEST_CLAMD=1`. Never replace production signatures with this test marker.

```text
NiCatSyntheticMarker:0:*:4e6943617453796e7468657469634d61726b6572
```

## First baseline run

Ruff reported 176 findings. Automatic import cleanup removed fixture registrations, causing 24 setup errors. Explicitly named shared fixtures preserve pytest discovery. Run the full suite after import changes. The source and rollback process is in [BASELINE.md](BASELINE.md). No migration is required for this cleanup.
