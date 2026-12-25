# NiCat on Docker Desktop or Docker Engine

Use a current Docker Compose v2 or later installation with Linux containers. On Windows, run commands in PowerShell or a Docker Desktop integrated WSL shell from the folder containing `compose.yaml`. Allow several GB of free memory for the scanner, app build and database. First startup requires internet access for images, packages and scanner signatures.

## Everyday use

Run `docker compose up --build` and open [http://localhost:3000](http://localhost:3000). Use **localhost** consistently for the browser origin. The local development server is bound to the loopback interface. For detached operation add `-d`. Rebuild after changing the source because the code is copied into the images.

- `docker compose ps -a` shows service health. The one-shot `migrate` container applies pending migrations and runs the repeatable historical catalogue seed. Its expected outcome is **Exited (0)**.
- `docker compose logs -f migrate backend frontend scanner worker` follows startup and upload processing. Keep logs private.
- `docker compose down` stops the stack. Reuse the same directory and Compose project name to reconnect to the existing `pgdata`, `uploads` and `signatures` volumes. Avoid volume removal. It deletes local data.
- If 3000 is busy, set `NICAT_WEB_PORT=3010` in a local, untracked `.env`, rerun startup and visit `http://localhost:3010`. The browser origin follows that port.

The app uses `frontend → backend:8000 → db:5432`. The worker and API share private files at `/var/lib/nicat/uploads` under the same non-root account. Only the worker needs to contact `scanner:3310`. These services need no host ports. Next.js proxies browser requests and holds the session in HTTP-only cookies. This local configuration is for development. Use the separate production configuration for deployment.

## First use

Register a student from the web app. In a second terminal, create a staff account once if you need to review uploads or try the optional samples:

```bash
docker compose exec backend python manage.py createsuperuser
```

The practice bank starts empty on a fresh database. Review the two independently authored [sample questions](../backend/apps/academics/management/commands/seed_local_practice.py) first. To publish these local examples under your reviewer account, replace the email below with that account's email:

```bash
docker compose exec backend python manage.py seed_local_practice --reviewer-email reviewer@example.test
```

Repeating this command skips existing examples. Open **Practice → Data Structures and Algorithms → Stacks and queues**. Save a choice and resume after a restart.

## Upload checks and AI settings

Upload original test notes containing at least 100 readable characters as TXT, digital PDF or a clear scanned PDF. Sign in as a different authorised reviewer to check **Review questions**. The worker scans files, uses Tesseract for image-only PDFs and prepares synthetic drafts by default. Mock drafts cannot be published. No API key is needed for this path.

If you explicitly choose remote drafting, configure the untracked root `.env` before uploading. Set `NICAT_QUESTION_AI_PROVIDER=gemini`, `NICAT_QUESTION_AI_REMOTE_ENABLED=true`, `GEMINI_MODEL` to a supported model and `GEMINI_API_KEY` to the credential. For OpenAI use `openai`, `OPENAI_API_KEY` and the same existing model setting `GEMINI_MODEL` with the appropriate model name. Rerun Compose. Only the worker receives provider keys. Only use documents with permission and consent for the configured provider. Calls may incur charges. Keep the output of `docker compose config` private because it can contain credentials. Use `docker compose config --quiet` for validation.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Database login fails after reconfiguration | Restore the original database name, user and password in the root environment. PostgreSQL initialises credentials on first creation. Keep the volume. |
| API or frontend waits during startup | Check `docker compose logs db migrate backend`. Resolve the first error, then rerun startup. |
| Scanner is starting or unhealthy | Check `docker compose logs scanner`, available RAM and signature download access. The worker waits for scanner readiness. When a running scanner fails, pending scans retry after recovery. Never bypass scanning. |
| Worker exited or files are unreadable | Check `docker compose logs worker` and `docker compose exec worker tesseract --list-langs`. See [upload recovery](BACKEND_BASELINE.md#recover-an-upload) for extraction and provider retries. |
| Host Django needs a database port | Stop the app stack and run `docker compose -f compose.yaml -f compose.db.yaml up -d db` or `make db`. This publishes PostgreSQL on loopback using `POSTGRES_PORT` (default 5432). Use the same project name and database credentials. |

The [Compose integration check](../.github/workflows/compose-ci.yml) uses a disposable project. It checks a fresh start, login, practice, TXT and PDF processing, a scanner outage, a full restart, OCR recovery, saved answers, private originals and draft counts. Its final volume cleanup belongs only to the disposable CI project.

## Production follow-up

Track production worker deployment, scanner signatures, storage backups and restore verification under #26. This development stack does not change `compose.prod.yaml`, configure public TLS or provide production secrets.

## BBIT mock exams and coverage

See [Pilot coverage](PILOT_COVERAGE.md) for the read-only audit, optional draft preparation and staff review steps. Normal startup does not publish mocks.
