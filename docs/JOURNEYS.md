# Student and staff baseline

Observed on 24 December 2026 at bf7b871, with synthetic records in disposable PostgreSQL 16, Django local settings, the production Next.js build and Chromium 158 on loopback. The DSA pilot was enabled only in the disposable database. Demo mode was off.

## Findings

| Journey | Observed outcome | Follow-up |
| --- | --- | --- |
| Registration and exam | A new student signed in, started a timed exam, saved a choice, reloaded it, submitted and viewed results. The access cookie was HttpOnly. | Preserve this path through #11–#17. |
| Written grading | A student could not open marking. An independent staff account marked question 11. The student saw a pending result before grading and final feedback after reload. The result response excluded the private rationale. | Keep the regression test in #19. |
| Upload | A synthetic TXT submission returned 201 and appeared in history. With no ClamAV daemon, the worker reported scanner_error. A simulated clean scan allowed retry. | #8 must verify a live scanner, actual PDF extraction and recovery. |
| Review | Mock drafts could not be approved. With the scan and generation functions replaced by deterministic test doubles, a review-only staff user published a synthetic MCQ. An administrator saw it in the bank. Student history showed one published question. | #9 and #10 cover queue consolidation and per-question topic correction. |
| Practice | The catalogue still showed only the original exam after approval. This matches current publication rules. | #12 and #13 must make eligible questions directly usable. |
| Role boundaries | Student requests to staff overview returned 403 with a visible explanation. A reviewer with only question-review permission had no bank or marking access. An administrator could open both. | No unexpected grants observed. Keep the distinct permissions. |

## Route inventory

No blank screen or uncaught page error appeared in the 25 role and route checks below. These were navigation checks with a small dataset. They do not cover every action or deployment configuration.

- Student (9) — /dashboard, /exams, /results, /revision, /contribute, /contribute/documents, /staff, /staff/review-questions and /review. The contribution shortcut opened the paste form.
- Administrator (11) — /staff, its review-questions, questions, documents, contributions, sources, generate, past-papers, tutor and followups pages, plus /review. Tutor and follow-ups displayed disabled states.
- Question reviewer (5) — /staff, /staff/review-questions, /staff/questions, /staff/documents and /review.

The documents, contributions, generate and past-papers staff bookmarks redirect to the same active queue. Four additional archive checks used ?archive=1. Documents, contributions and generation exposed the older tools. The disabled past-paper archive misreported a role restriction (#32). Keep historical records reachable while simplifying navigation (#9 and #21).

## Repeat the tests

Use a fresh disposable database with the DSA pilot, staff workspace enabled and an independent test marker with attempts.review_written_answers. Do not use production credentials. Configure NICAT_E2E_REVIEWER_EMAIL and NICAT_E2E_REVIEWER_PASSWORD privately in the test shell. The new test expects the pilot's question 11 to be written. It uses a unique synthetic answer to select the intended review card. Keep traces local because they may include credentials.

With Django running, from frontend run npm ci, npx playwright install chromium and then:

```bash
NICAT_E2E_DATABASE_ISOLATED=yes npm run test:e2e
```

Four browser tests passed, including the automated login accessibility scan and mobile overflow check. This run used a temporary Playwright configuration pointing at an already running build and an available Chromium executable. The route sweep and upload steps above were separate exploratory checks. The 44 focused backend tests passed using config.settings.test and PostgreSQL:

```bash
DJANGO_SETTINGS_MODULE=config.settings.test pytest -q backend/tests/test_{upload_review,workspace_navigation,reviewer_workflow,document_intake,past_papers,question_generation,staff_workspace}.py
```

## Release decision and estimates

Proceed to M1. Hold off on inviting beta students until live upload processing and recovery (#8), usable practice (#12–#17), pilot coverage (#24) and release checks (#25–#26) pass. No live AI calls, live malware scan, production files or production database were used. The OpenAPI gaps in #29 remain open.

Budget 13–20 hours for M1 including 1–2 hours for #32. M2–M6 retain 70–103 hours combined. That leaves 83–123 engineering hours, about 9–16 weeks at 8–10 hours per week. Revisit the estimate after live processing tests. Content preparation, external service availability and participant scheduling are separate.

## Student upload review (#9)

Open `/staff/review-questions` as an independent staff member with `question_generation.review_question_candidate`. The dashboard count and queue cover the same pending student drafts. Old generation bookmarks redirect here. Explicit archive links preserve earlier manual jobs and their separate permissions.

- Use Previous and Next to browse 20 drafts at a time. Finish or cancel an edit before changing pages. After the last decision on a page the queue falls back to the last remaining page.
- Save corrections, check the amended draft, then approve to publish in one transaction. Rejecting removes the draft without creating a bank entry. Mock drafts can only be rejected.
- Refresh if another reviewer has decided a draft or the student withdrew the source. The API checks permissions, reviewer independence, job completion and source state on each action.

Run `DJANGO_SETTINGS_MODULE=config.settings.test pytest -q backend/tests/test_upload_review.py` against a disposable database. Check the 21-draft case, withdrawn and self-submitted uploads, and the edit, approval, import and rejection events. The frontend route tests run with `npm run test:contract` in `frontend`.

### Confirm each question before publication (#10)

On a student draft, read the source details and permission evidence. Check the suggested answer and explanation against the source. For multiple choice, inspect all four options and the correct choice. For written questions, inspect the rubric and marks. Edit mistakes or reject the draft if permission or accuracy cannot be established.

Choose the question's topic within its unit. A single available topic is preselected. Changing the topic clears confirmation. Confirm the checks and publish. The bank stores the topic on that question only. The generation job and sibling drafts retain their original topic. The approval event records the selected topic and reviewer confirmation.

Upload approvals now require `topic_id`, `review_confirmed: true` and the current inbox item's `review_version` in the candidate action request. Deploy the API and review page together. Refresh an older open tab before approving. If the draft or its permission details changed, inspect the new version before confirming again. Existing manual generation jobs keep their previous approval process.

The regression test `test_one_upload_publishes_each_answer_under_its_own_topic` submits one synthetic upload and verifies two bank revisions under Queues and Stacks, including the correct options, explanations and approval events.

## Timed exams and untimed practice (#11)

Attempt detail and history return `mode` and the existing display field `exam_title`. A timed exam has mode `exam`, an exam version and a required deadline. The exam start endpoint always starts a timed exam. An untimed session has mode `practice`, a unit and a null deadline. The database rejects mixed records.

The internal `start_practice(student=..., unit=..., revisions=...)` service accepts an ordered set of distinct published single-choice questions selected by trusted server code. It freezes the prompt, options, marks, topic, answer and explanation. The student cannot supply revision IDs to a public start route. Bank eligibility and selection belong to #12 and the student launcher to #13.

Both modes use the existing owner-only detail, save, submit, result and history routes. The active attempt page shows a timer only for exams. Practice releases frozen explanations on final submission. Exams retain their own release policy. An expired exam still accepts submission of previously saved answers.

### Migration and verification

Back up the database before deployment. Apply `python backend/manage.py migrate` before serving the updated application. Migration `attempts.0003_practice_sessions` classifies existing records as exams without changing their IDs or deadlines. Before any practice data exists, reverse with `python backend/manage.py migrate attempts 0002`. Once practice exists, preserve the expanded schema and roll forward. The old schema requires exam versions and deadlines on every row.

Run `DJANGO_SETTINGS_MODULE=config.settings.test pytest -q backend/tests/test_practice_sessions.py backend/tests/test_api.py` against disposable PostgreSQL. The migration test inserts an exam under the previous schema, migrates forward and checks the same owner, version, start time and deadline. The lifecycle tests simulate later bank changes and verify frozen grading after resume.

## Bank selection (#12)

The authenticated practice launcher can use these Django routes. The Next.js proxy exposes the same paths under `/api/nicat/` instead of `/api/v1/`.

- `GET /api/v1/practice/catalogue/` returns `max_count` and available `units`. Each unit includes its ID, title, distinct question count and topics with their own IDs, titles and counts. A repeated prompt across topics counts once in the unit total. Empty units are omitted.
- `POST /api/v1/practice/sessions/` accepts `unit_id`, optional `topic_id` and an integer `count` from 1 to 50. A topic selects that exact topic. On success the API returns 201 and the normal untimed attempt payload. Use its ID to resume through the existing attempt routes.
- A mismatched topic, invalid count or extra field returns 400. A 409 with `empty_pool` or `insufficient_questions` reports `available` and creates no attempt. Offer a smaller count or another filter. On `attempt_conflict`, refresh availability.

Only the latest published revision of an active question can enter practice. It must be a reviewed single-choice question with positive marks, a prompt, an explanation, distinct nonempty options and exactly one correct answer. Referenced materials require allowed rights. Imported questions require a completed non-mock job and a clean, active, permitted upload. Withdrawing an upload excludes it from new sessions. Existing attempts retain their frozen records.

Until there is an explicit sharing policy, linking a question to any exam reserves the entire question for exams, including draft exams. Practice also excludes copies of exam prompts after case and whitespace normalization. A unit populated only by exam questions can therefore have zero practice questions. Review and publish separate bank questions to populate it.

Run `DJANGO_SETTINGS_MODULE=config.settings.test pytest -q backend/tests/test_practice_bank.py backend/tests/test_upload_review.py backend/tests/test_practice_sessions.py` with disposable PostgreSQL. The tests cover selection, withdrawal, answer privacy, empty pools, changed availability and resume.

## Student practice launcher (#13)

Open **Practice** from the student menu or **Untimed practice** from the dashboard. Signing in from `/practice` returns to the launcher. Select a unit, choose all topics or one topic, then type a question count or adjust it with the minus and plus buttons. The default is 10, capped by the available questions and the server limit.

**Start practice** opens the existing untimed attempt screen. After saving an answer, leave the page and choose **Resume practice** on the launcher. This opens the most recent unfinished practice session in the last 50 attempts. **My results** lists other recent attempts, including timed exams. Practice requires an authenticated account and a populated bank.

If the catalogue is unavailable, saved sessions remain accessible through history. When availability changes during a start request, the launcher refreshes the counts and waits for a new selection or confirmation. After an uncertain network response, check the refreshed history before starting again.

### Verification

- From `frontend`, run `npm run test:e2e -- practice-launcher.spec.ts` with Playwright Chromium installed. These browser tests simulate an unavailable catalogue, a changed pool and an interrupted start.
- For a full local check, point Next.js at disposable Django and PostgreSQL services. Create a student and reviewed practice MCQs with explanations across two topics outside any exam. Sign in through `/practice`, select three questions from one topic and confirm the returned questions match. Save a choice and reopen the same attempt at mobile width. Verify the choice is still selected and there is no countdown.

## Focused practice screen (#15)

Open a single-choice practice session. The bar tracks your question position. The saved count changes only when the server confirms your selection. Tap an answer or use Tab, Space and the arrow keys. Choose **Skip** to leave a question unanswered, **Previous** to go back or **All questions** to jump to another question. A check mark in the list means saved, regardless of correctness.

Refreshing preserves the position through the URL fragment and restores answers from the server. **Exit practice** returns to the launcher. If a save fails, the screen shows the last confirmed selection and pauses navigation and submission. **Retry save** sends the failed choice again. **Reload session** retrieves the server's latest answers, including changes made in another tab. **Submit practice** asks for confirmation and reports the unanswered count.

From `frontend`, run `npm run test:e2e -- practice-screen.spec.ts practice-launcher.spec.ts` with Chromium installed. The screen tests cover keyboard controls, skip and jump navigation, a failed replacement and retry, refresh and touch input at 360px. For integration verification, start a two-question session against a disposable database, save the first choice, advance, reload and go back. Confirm the choice is still selected, then submit and verify the results page opens.

## Check Your Answer (#16)

In untimed practice, select an option and wait for it to save. **Check Your Answer** is optional. Checking locks the saved choice for this session, even when incorrect. To keep it editable, move to the next question without checking.

The feedback panel receives keyboard focus and identifies the result and your choice in text. For a mistake, it also shows the correct answer. The explanation comes from the saved question snapshot. Missing or blank explanations display an explicit notice. Returning to a checked question or refreshing restores feedback and the lock. A timed exam has no check control.

If the connection drops during checking, select **Reload session** before continuing. The server might already have locked the answer. Reloading also resolves a conflict if another tab changed the saved choice.

Run `npm run test:e2e -- practice-screen.spec.ts` from `frontend` to verify keyboard checking, feedback, failed checks, restored locks, missing explanations and timed exam isolation. For a live check, use two seeded questions. Check a wrong answer, reload, check a correct answer on the next question and reload again. Verify both selections are locked and submit to reach results.

## Review practice and retry missed questions (#17)

After submitting practice, open the result from **My results**. The percentage uses marks. The three counts describe questions, so a skipped question appears only under unanswered. The review shows the saved choice, correct answer and explanation from that session.

**Retry missed questions** starts a separate untimed session containing eligible wrong and unanswered questions in their original order. Each starts blank and unlocked. The original grade remains in history. A withdrawn, superseded or exam-reserved question can still be reviewed in the original result but cannot enter the retry. A perfect score or empty eligible set has no retry button. If the request is interrupted, check history before launching another session.

For a local check, submit two seeded questions with one wrong answer and one right answer. Retry the single missed question, answer it correctly and verify that the new score is 100% while the first result remains 50%. Run `pytest -q backend/tests/test_practice_bank.py` against disposable PostgreSQL and `npm run test:e2e -- practice-result.spec.ts` from `frontend` for withdrawal, skip, ownership, stale availability and perfect-score coverage.

## Staff exam builder (#18)

Enable the staff workspace and give an active staff member the five Django permissions listed in [the API contract](API_CONTRACT_V1.md#staff-exam-publication). A question reviewer or marker does not automatically receive publishing access.

1. Open **Staff workspace → Create exam**. Enter a title and duration, select the unit, and add any instructions. Explanations and correct answers stay hidden by default. Enabling release makes them available after final grading.
2. Search by topic or prompt. Add reviewed questions, check the running marks and use the arrow buttons to order the exam. Changing units clears the selection after confirmation.
3. Choose **Review exam**. Check the settings, order, prompts and choices. **Edit draft** returns to the form. The draft exists only in this browser page. Reloading or leaving before publication discards it.
4. Choose **Publish exam** once. Publication is immediate. If the confirmation is interrupted, check the catalogue before trying again. Each publication creates a separate exam. Published versions cannot be edited.
5. Sign in as a student. Open **Browse exams**, using the page controls if necessary. Check the instructions and duration, start the exam and verify the order and timer. Practice checking is unavailable during exams.

Publishing reserves these questions for exams and excludes matching prompts from new practice sessions. Previously started sessions retain their snapshots. Students may have seen questions in practice before publication. Use fresh material for assessments that require unseen questions.

For verification, run `pytest -q backend/tests/test_exam_builder.py` against disposable PostgreSQL. From `frontend`, run `npm run test:e2e -- exam-builder.spec.ts` with Playwright Chromium. The browser tests use simulated responses. For a live rehearsal use the two local sample questions and a disposable database because publishing removes them from new practice sessions.

## Timed attempts, recovery and marking (#19)

- A written response saves after 1.5 seconds of inactivity. If a save fails, keep the tab open. The current response stays in memory. Edit or retry it, or reconnect before the deadline to retry the unchanged draft. Reloading discards unconfirmed edits.
- A failed choice keeps the previous confirmed selection visible and identifies the unconfirmed option. Retry it, choose again, or reload the server's saved answers before navigating or submitting.
- The server enforces the deadline. At zero, use **Submit saved answers**. Reconnecting after expiry cannot extend the attempt. There is no automatic submission at zero.
- If a submission response is lost, the page reads the attempt status. A submitted attempt opens results. If the status is also unavailable, reconnect and choose **Check submission status**. This reloads the attempt without posting another submission.
- A written response awaiting marking keeps the final percentage, answer keys, explanations and public reviewer comments hidden. Once every written answer is marked, the student sees the final percentage and public feedback. Answer keys and explanations follow the exam's release setting. The private rationale and rubric stay private.

### Regression checks

Run `pytest -q backend/tests/test_exam_builder.py backend/tests/test_concurrency_postgres.py` against a disposable PostgreSQL instance. The mixed exam awards one objective mark and three of four written marks. It must finish at 80% under either release setting. Verify that late writes and duplicate reviews are rejected, repeated submission preserves a single grade, and practice cannot check or retry timed items. The catalogue must also exclude copies of reserved prompts.

From `frontend`, run `npm run test:e2e -- timed-recovery.spec.ts` with Chromium. These tests simulate network failures and advance the browser clock. The separate `exam-flow` and `written-review` tests require an isolated backend with a test exam and a separate marker. Use the disposable E2E configuration described above. Never run write tests on student data.

## Mixed CAT from staff publication to student results (#20)

The isolated Chromium run used a production Next.js build, Django behind Gunicorn and a fresh PostgreSQL database. It used synthetic academic content, separate browser contexts and live API calls. The fixture creates an ordinary lecturer with exam assembly and marking permissions. The lecturer account has no superuser access. A student registers through the UI.

| Stage | Verified outcome |
| --- | --- |
| Publish | The lecturer selects two reviewed questions, reorders them, sets 30 minutes, enables release after grading and publishes through the preview. |
| Sit the CAT | The student finds the named exam, selects Pop, explains FIFO without giving an example and reloads. Both responses are saved. Practice checking is absent. |
| Submit | The objective question earns 2/2. The other three marks await review. The student receives no final percentage, correct answers, explanations or reviewer feedback. |
| Mark | The lecturer finds the same attempt, reads the rubric and awards 2/3 for the correct removal order. The missing example costs one mark. |
| Reopen | The student opens the original attempt from My results. The result shows 4/5 (80%), the released solution and public feedback. The result payload excludes the rubric and private rationale. |

The initial run on 4764098 reproduced [#48](https://github.com/Pascal7601/NiCat/issues/48). Both result states showed a generic Practice CAT heading. After the fix, the pending and final headings matched the title chosen by the lecturer.

### Repeat in a disposable local stack

Use a fresh Compose project, a free local port and a machine with Node, Playwright Chromium and Docker Compose. Run the following from the repository root in Bash. The test fixture refuses an existing user database. Keep the isolation flag and temporary credential scoped to this shell. No uploaded content, AI provider or separate pilot seed is needed.

```bash
(
  set -eu
  export COMPOSE_PROJECT_NAME="nicat-mock-$(openssl rand -hex 6)"
  export NICAT_WEB_PORT=3220
  export NICAT_E2E_ORIGIN="http://localhost:${NICAT_WEB_PORT}"
  export NICAT_E2E_DATABASE_ISOLATED=yes
  export NICAT_E2E_MOCK_PASSWORD="$(openssl rand -hex 24)"
  docker compose up -d --build --wait frontend
  trap 'docker compose down' EXIT
  docker compose exec -T -e NICAT_E2E_DATABASE_ISOLATED -e NICAT_E2E_MOCK_PASSWORD backend \
    python manage.py shell -c 'from tests.seed_mixed_mock import seed; seed()'
  (cd frontend && npm ci && npm run test:e2e -- mixed-mock.spec.ts)
)
```

Expect one passing test. A skipped test means the isolation flag or temporary credential was missing. The test writes synthetic exam preview, pending and final screenshots under `frontend/test-results/`. It disables traces, video and automatic failure screenshots. The stack stops on exit and retains the disposable project volumes.

## M5 onboarding and navigation (#21)

A student can open Contribute while signed out, create an account, sign in and return to the programme and unit selectors. Registration only carries approved student paths. Programme selection belongs to the submission. It does not enrol the student or restrict practice. The BBIT pilot uses an unverified historical catalogue.

The dashboard prioritises resuming an attempt. Otherwise it offers untimed Practice and timed Exams. Performance opens results and marking status. Contribute is visible with uploads or historical notes enabled. Staff navigation puts Review questions and Question bank immediately after Overview when permitted. Old documents, generation, past papers and contributions bookmarks redirect to review. Explicit archive links still require the corresponding permission.

### Repeat the browser checks

Use a disposable, migrated PostgreSQL database. Run `python backend/manage.py seed_pilot_catalogue` and start Django with staff workspace, document intake and question generation enabled and `NICAT_QUESTION_AI_PROVIDER=mock`. Point a non-demo Next.js build at this API. From the frontend directory run the following against that instance, adjusting the origin as needed.

```bash
NICAT_E2E_DATABASE_ISOLATED=yes NICAT_E2E_ONBOARDING=yes NICAT_E2E_ORIGIN=http://localhost:3000 npm run test:e2e -- onboarding
```

The student test creates a synthetic account, selects each of the three BBIT units, checks dashboard destinations and verifies staff access is denied. The staff test uses a simulated overview to check menu order and archive restrictions, with real Next.js redirects for all four bookmarks.

## M5 dashboard and targeted practice (#23)

The dashboard prioritises the most recent open session in the latest 50 attempts. Recent activity shows the first three entries and links to the longer history. A pending grade has no percentage. A final zero displays as 0%.

Performance shows all-time marks by mode. Topics below the study coach threshold of 75% are sorted by lowest score, with larger samples first on ties. Up to three are shown, prioritising topics with available practice questions. One or two scored questions get a small sample label. The sample counts scored questions, including retries, rather than distinct questions in the bank.

A topic link opens the practice form with the matching unit and topic selected. The student can change the count before starting. The form checks the current catalogue again. If the selection disappeared, the student must reset it or choose another available selection. An empty bank shows the normal empty state. An unavailable performance service leaves history and resume actions accessible.

Run `npm run test:e2e -- dashboard practice-launcher` from the frontend directory with Chromium installed. These browser tests simulate API responses for new accounts, a one-question sample, a zero score, the 75% boundary, unavailable topics, a changed catalogue and a failed performance request.
