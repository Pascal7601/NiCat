# NiCat API contract v1 — Next.js integration

**Base URL:** `${NICAT_API_URL}/api/v1` (development: `http://127.0.0.1:8000/api/v1`). JSON over HTTPS in production. Authentication on protected endpoints: `Authorization: Bearer <access_jwt>`. No cookie session or CSRF handshake is required for direct bearer-authenticated Django API requests; **Next.js cookie-authenticated BFF endpoints must enforce CSRF defenses**.

**Status:** implemented route/serializer shape and reviewed static contract, **not yet verified by a running Django/PostgreSQL integration suite**. Machine-readable draft: `docs/openapi.contract.yaml` (hand-maintained). An authoritative generated schema will be produced by `python manage.py spectacular --file docs/reports/openapi.generated.yaml --validate` once Django can run.

## Authentication

| Method | Path | Authorization | Request | Success |
|---|---|---|---|---|
| POST | `/auth/register/` | public | `{email,password}` | `201 UserProfile` |
| POST | `/auth/login/` | public | `{email,password}` | `200 {access,refresh,user}` |
| POST | `/auth/refresh/` | public (refresh token) | `{refresh}` | `200 {access,refresh}` (old refresh revoked) |
| POST | `/auth/logout/` | Bearer | `{refresh}` | `204` (refresh revoked, access valid to expiry) |
| GET | `/me/` | Bearer | — | `200 UserProfile` |

Passwords are validated by Django. `UserProfile` includes `id`, `email`, `date_joined` only. Login credentials are rejected with 401. Invalid/expired bearer token is 401. Unauthorized staff actions are 403.

## Academic and exam catalogue

| Method | Path | Authorization | Success |
|---|---|---|---|
| GET | `/programmes/` | Public | paginated `Programme[]` |
| GET | `/programmes/{programme_id}/curricula/` | Bearer | paginated `Curriculum[]` |
| GET | `/curricula/{curriculum_id}/units/` | Bearer | paginated `CurriculumUnit[]` |
| GET | `/units/{unit_id}/topics/` | Bearer | paginated `Topic[]` |
| GET | `/exams/?unit_id={uuid}` | Bearer | paginated `Exam[]` |
| GET | `/exams/{exam_id}/` | Bearer | `Exam` |

Pagination follows DRF `{count,next,previous,results}` with default page size 20. Exam list shows **only published active exams**. Exam responses include `id, title, unit_id, duration_seconds, instructions`, **never** question answers or answer rubrics. `Curriculum.is_officially_verified` remains false for archival material.

## Staff exam publication

The workspace must be enabled. Each route requires an authenticated active staff account with all of `questions.view_questionrevision`, `exams.add_examtemplate`, `exams.add_examversion`, `exams.add_examquestion` and `exams.change_examversion`. The overview exposes `permissions.exams`. Missing permission returns 403 and a disabled workspace returns 404.

| Method | Path | Response |
|---|---|---|
| GET | `/staff/exams/units/` | Units with published bank entries, each with ID and title |
| GET | `/staff/exams/units/{unit_id}/` | Usable revisions with ID, topic, kind, prompt, marks and option texts. Keys and rubrics are omitted. |
| POST | `/staff/exams/publish/` | 201 with the public exam detail. Invalid drafts return 400 without saving a partial exam. |

Send `title` (1–255 characters), `unit_id`, whole `duration_minutes` (1–1440), optional `instructions`, boolean `show_explanations_after_submit` and an ordered, nonempty `revision_ids` array. Publication rechecks current rights, active reviewed revisions, unit membership, answer keys, rubrics and duplicate prompts. Each POST creates a new template and publishes version 1 atomically. No draft is persisted before this request.

The student proxy accepts either a positive `page` number or a `unit_id` UUID on the exam list. Page controls construct local URLs without following backend pagination links.

## Attempts and results

| Method | Path | Authorization | Purpose |
|---|---|---|---|
| POST | `/exams/{exam_id}/attempts/` | Bearer | Start attempt, returns question snapshots and `deadline_at`, 201 |
| GET | `/attempts/{attempt_id}/` | Bearer, owner | Read saved attempt and remaining questions |
| PUT | `/attempts/{attempt_id}/responses/{question_id}/` | Bearer, owner | Save `{selected_option_id:uuid|null}` **or** `{text_answer:string}`; 200 `{saved_at}` |
| POST | `/attempts/{attempt_id}/responses/{question_id}/check/` | Bearer, owner | Check and lock a saved practice choice with `{"selected_option_id":"<uuid>"}`. Returns feedback (200). |
| POST | `/attempts/{attempt_id}/submit/` | Bearer, owner | Idempotent finalization; returns `{id,status,result_url}` |
| POST | `/attempts/{attempt_id}/retry/` | Bearer, owner | Empty body. Create a new untimed practice session for eligible misses (201). |
| GET | `/attempts/{attempt_id}/result/` | Bearer, owner | Grade summary, item results, explanations if final and enabled |
| GET | `/me/attempts/` | Bearer | Up to 50 recent attempts with mode and nullable final_percentage |
| GET | `/me/performance/` | Bearer | All-time practice and timed exam scores with topic samples |

### Student performance

Both endpoints use the authenticated student. History includes unfinished and pending attempts with a null score. Performance returns separate `practice` and `exam` objects. Each has `attempts`, `awarded_marks`, `possible_marks`, `percentage` and `topics`. Only final attempts with a finalized grade, a percentage, valid marks and no outstanding marks count. A retry counts as another attempt.

Percentages use the sum of earned marks divided by the sum of possible marks, rounded half up to two places. Marks and percentages are decimal strings. For example, 2/2 and 0/1 yield `"66.67"`. With no eligible grades, the count and marks are zero, the percentage is null and topics are empty.

Topics include `topic_id`, `unit_id`, `topic`, `questions` and the same marks and percentage fields. They use the linked question's topic and valid final grade items. Missing or invalid items contribute neither marks nor questions. Official grade totals remain authoritative even when item details are incomplete.

The optional study coach ranks up to five mode/topic pairs from the last 20 eligible attempts across both modes. Its numeric percentage and mode identify each recommendation. All questions in those attempts are considered.

**Attempt states:** `in_progress -> grading_pending -> graded_final`, or `in_progress -> graded_final` if no pending written answers. `expired` reserved; current implementation rejects late writes but permits submission of autosaved answers after the deadline. **Auto-submit at deadline is not yet implemented.** Repeated submission returns the same finalized attempt without a second grade row. Cross-user attempt IDs yield 404.

**Question snapshots:** `id`, `position`, `kind`, `prompt`, `marks` (decimal string), `topic`, `provenance`, `options:[{id,text}]` and optional saved `response`. Before submission, timed exams and unchecked practice questions omit correct answers and explanations. Rubrics remain private. Checked practice questions include `feedback` on reload. A submitted result includes `exam_title` (the same display title as the attempt and history), `scored_marks`, `scored_possible_marks`, `ungraded_possible_marks`, `final_percentage` (`null` while written review pending), and per-item `awarded`, `possible`, `status`, `correct_answer`/`explanation` (only after finalization if release setting allows).

### Practice results and retries

Final practice results add `practice_summary` with `title`, `correct`, `incorrect`, `unanswered` and `retry_count`. Each item adds the frozen `prompt`, `selected_answer` (text or null) and `outcome` (correct, incorrect or unanswered). Existing marks and percentages are unchanged. Exam results omit these additions.

Retry uses the original missed revisions, including unanswered items. The server checks current practice eligibility again at launch. Availability may decrease between GET and POST. A successful POST returns a fresh attempt with independent question IDs, no saved answers and no feedback. Each POST starts a separate session. Check history before repeating a request with an unknown outcome.

- **400** for supplied selection parameters in the request body.
- **404** for an unknown or unowned attempt.
- **409** for a timed exam, unfinished session or no eligible misses.

### Checking a practice answer

In an active untimed practice session, wait for PUT to succeed before sending the same option ID to POST check. The server compares the saved choice with the answer frozen when the session began. Checking locks that question even if the choice was wrong. The student can continue answering other questions and submit normally.

The response contains `checked_at`, `selected_option_id`, `is_correct`, `correct_option_id`, `correct_answer` (text) and `explanation` (text or null). Retrying the same check during the session returns the original feedback and timestamp.

- **400** for a missing or invalid option ID or one outside the question.
- **404** for an unknown attempt, another student's attempt or a question outside the attempt.
- **409** for exams, completed attempts, written questions, missing or stale saved choices, or edits to locked answers. Reload the attempt before retrying a stale choice.

Apply `python backend/manage.py migrate` before serving the new API. Reversing attempts migration 0004 drops the timestamps that enforce locks. Preserve them when rolling forward.


**Written marking:** requires a reviewer. The student is shown `grading_pending` until all written questions are marked. There is no automatic AI grading of essays in the MVP.

## Staff-only grading

| Method | Path | Permission | Request |
|---|---|---|---|
| GET | `/review/pending/?limit=20` | `attempts.review_written_answers` + active staff | — |
| POST | `/review/grade-items/{item_id}/mark/` | `attempts.review_written_answers` + active staff | `{marks_awarded: "4.00", rationale: "..."}` |
| POST | `/review/grade-items/{item_id}/correct/` | `attempts.correct_final_grades` + active staff | `{marks_awarded: "4.50", reason: "..."}` |

Marking is row-locked, bounded by the question's maximum, and audited. The reviewer queue contains frozen rubric criteria; it is never returned to student endpoints.

## Errors

- `400` — validation errors (serializer field messages or `{code:"validation_error",message:"..."}`).
- `401` — unauthenticated / invalid JWT.
- `403` — forbidden reviewer action.
- `404` — object not found or owned by another user.
- `409` — attempt is no longer editable, result not submitted, or grading transition invalid.
- `429` — throttle exceeded.

Handle `error.detail`, `error.code`, and DRF field-error objects. Do **not** assume all failures share a single error shape; the BFF wrapper should normalize them.

## End-to-end request sequence (conceptual)

1. `POST /auth/login/` gets access/refresh; store refresh securely in Next.js server-side session or HttpOnly cookie design.
2. `GET /programmes/`, `GET /programmes/{id}/curricula/`, `GET /curricula/{id}/units/` to choose an academic unit.
3. `GET /exams/?unit_id={unitId}` lists available mock exams.
4. `POST /exams/{examId}/attempts/` starts the server-timed attempt.
5. `PUT /attempts/{id}/responses/{questionId}/` autosaves each changed answer; timer display is client-side advisory only.
6. `POST /attempts/{id}/submit/` finalizes the attempt, then `GET /attempts/{id}/result/` gets grade status.
7. If `grading_pending`, display pending state; reviewers complete their queue. Later results become final.

## Compatibility policy

Keep `/api/v1/` stable. Changes to existing response fields require a contract review and migration plan. New optional fields may be added without a new version. Use schema generation and TypeScript type check in CI once dependencies are installed. See `frontend-contract/nicat-api.ts`.
