# BBIT pilot coverage · #24

## Repository baseline

These are independent practice materials based on historical topics. They do not establish current MMU curriculum or official examination status. The counts below come from the three bundled datasets in a fresh, migrated PostgreSQL database. Live inventory and academic approval remain unverified.

| Unit | Draft MCQs | Written | Marks | Minutes | Additional practice work |
| --- | ---: | ---: | ---: | ---: | --- |
| Data Structures and Algorithms | 10 | 2 | 20 | 30 | [#53](https://github.com/Pascal7601/NiCat/issues/53) |
| Internet Application Programming | 10 | 2 | 20 | 30 | [#54](https://github.com/Pascal7601/NiCat/issues/54) |
| E-Commerce | 10 | 2 | 20 | 30 | [#55](https://github.com/Pascal7601/NiCat/issues/55) |

All 30 mock MCQs have explanation text. The practice launcher reserves exam items, including draft items. This leaves **zero** eligible untimed MCQs in the three mock datasets. Explanation usefulness is unmeasured. The separate optional local practice examples are excluded from this baseline.

Drafts count as zero reviewed questions. If staff accept all three mocks, their 36 distinct questions leave 114 of the 150 target outstanding. Plan for 38 more per unit and adjust using the actual inventory.

## Prepare the review

From the project root with Compose running, inspect the current database before changing anything.

```bash
docker compose exec -T backend python manage.py audit_pilot
```

To add missing drafts, run the following once. It is safe to repeat. No reviewer identity is needed for draft preparation.

```bash
docker compose exec -T backend python manage.py audit_pilot --prepare
```

Preparation imports the historical catalogue and three mock datasets in one transaction. It reuses the existing catalogue slug or legacy mock slug. If both exist for a unit, inspect the placements, topics and attached questions before reconciling them. The audit stops on ambiguity and does not merge records. Normal Compose catalogue startup retains existing placements.

Review the stored drafts against [DSA](../data/dsa_pilot_questions.json), [IAP](../data/iap_pilot_questions.json) and [E-Commerce](../data/ecommerce_pilot_questions.json). Check scope, rights, correct answers, distractors, explanations, written marking criteria and instructions. Keep private review notes outside GitHub. Use a new reviewed version for corrections to published content.

### After academic review only

For each approved mock, run its corresponding command with the actual staff reviewer's email. Each command records that staff member as reviewer. Skip any unit still awaiting approval.

```bash
docker compose exec -T backend python manage.py seed_dsa_pilot --publish --reviewer-email "${REVIEWER_EMAIL:?Set the reviewer email}"
docker compose exec -T backend python manage.py seed_subject_pilots --unit iap --publish --reviewer-email "${REVIEWER_EMAIL:?Set the reviewer email}"
docker compose exec -T backend python manage.py seed_subject_pilots --unit ecommerce --publish --reviewer-email "${REVIEWER_EMAIL:?Set the reviewer email}"
```

## Verify coverage and useful explanations

```bash
docker compose exec -T backend python manage.py audit_pilot > pilot-review.local.json
```

The report counts distinct normalized prompts from the current published bank and active published exams with reviewed, active questions. A prompt repeated across units counts once toward 150. Published mocks count distinct active templates. Untimed counts use the launcher's eligibility and reservation checks. Topic names or unit titles alone cannot qualify an unrelated question.

In the private JSON copy, match each UUID under `practice_reviews` to its published question revision in Django admin. Check whether the explanation justifies the correct choice, teaches the relevant concept and is supported by the source or a worked example. Mark useful explanations `true`, inadequate ones `false` and leave unchecked ones `null`. Review each eligible revision because distinct revisions can share a prompt but differ in explanation quality.

```bash
docker compose exec -T backend python manage.py audit_pilot --reviews /dev/stdin < pilot-review.local.json
```

The command rejects changed revision sets. The 95% result stays null for an empty or incomplete review. For a complete review, at least 19 in 20 must be useful. Record only aggregate results on #24. Confirm students can open three distinct published mocks and launch practice in each unit before closing the issue.

## Verification performed

The isolated PostgreSQL tests prepared the three drafts twice, verified 36 questions across three units, simulated publication under a test reviewer and opened all three 12-question mocks as a test student. Tests also cover changed DSA keys, duplicate unit identifiers, exclusion of reserved prompts, stale review sheets and the 95% boundary. No live publication was performed.

```bash
DJANGO_SETTINGS_MODULE=config.settings.test pytest -q backend/tests/test_pilot_coverage.py backend/tests/test_dsa_pilot.py backend/tests/test_subject_pilots.py
```

## E-Commerce untimed practice · #55

The separate private v1 pack contains 38 one-mark MCQs. It includes 8 CRM and ERP questions, 7 on competitive strategy, 8 on digital sales and checkout, 7 on customer data and retention, and 8 on supply chains. The 12 E-Commerce mock items stay reserved.

Keep the private JSON outside the repository. In Bash or WSL set `PACK` to its local path. From the project root, rebuild the updated backend, audit the target database and stage the pack.

```bash
PACK="$HOME/Downloads/NiCat-Ecommerce-Practice-v1.json"
docker compose up -d --build backend
docker compose exec -T backend python manage.py audit_pilot
docker compose exec -T backend python manage.py seed_ecommerce_practice < "$PACK"
```

The default command leaves new revisions in draft. It checks all 38 IDs, unique prompts, four distinct choices, a matching answer and a non-empty explanation. Repeating the import leaves matching records intact. Conflicting stored content stops the transaction. Check existing drafts and reserved exam items before resolving any conflict. Never remove published revisions to rerun an import.

One qualified staff reviewer checks each item for rights, accuracy, distinctness from the mock, plausible distractors and an explanation that teaches the concept. Only after approval, set `REVIEWER_EMAIL` locally to the reviewer's staff email and run the following with the same file.

```bash
docker compose exec -T backend python manage.py seed_ecommerce_practice --publish --reviewer-email "${REVIEWER_EMAIL:?Set the reviewer email}" < "$PACK"
docker compose exec -T backend python manage.py audit_pilot > pilot-review.local.json
```

Publication requires active staff with revision-change permission and rolls back if any pack question fails the practice pool checks. Verify all five topics under Practice and complete the explanation review above. With these 38 as the only eligible revisions, at least 37 useful explanations are required for 95%. Use the actual audit denominator when other questions exist. Post aggregate results only.

### Isolated verification

With the three mock drafts prepared and no other practice content, the E-Commerce practice count went from 0 to 38 after simulated approval. A test student launched the eight-question checkout topic in Chromium and checked an answer. A separate session verified all 38 stored answer mappings and explanations against the private pack. These checks test import integrity. Live review and explanation verdicts remain outstanding.
