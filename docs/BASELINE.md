# NiCat baseline and recovery

## Starting point for issue #4

Use main at `04d95392bff73ec5fd7afec381eb16b66b64b82a` as the historical comparison point. PR #3 merged the simplified review branch. Both tips have tree `a7f91363236652d3f2f000c59f32d4505aa9f944`. Use the reviewed cleanup commit or its merged successor for source packages. The historical baseline contains runtime files and is unsuitable for distribution.

Comparison on 24 December 2026 found 161 byte-identical files and 195 differing only in line endings. No shared source file differed otherwise. The local snapshot also contained 210 compiled Python files, three local configuration files, a SQLite database, coverage data and a patch. Git alone contained two CI workflows, the frontend lockfile, the frontend API contract, a text reference and three runtime uploads. Keep the lockfile and CI. Never share a working-directory ZIP.

See [backend setup and recovery checks](BACKEND_BASELINE.md) for the PostgreSQL drill.

## Working agreement

Use main for integration. Start one small branch per issue, for example `chore/NIC-1-baseline-recovery` or `fix/issue-42-short-description`. Reference the GitHub issue and any existing Linear ID in the PR. Record tests, review permissions and migrations, document rollback and merge after review. Close only after verifying the acceptance criteria.

GitHub issues track execution. Linear tracks milestones. Review progress weekly and use one active issue at a time.

| Milestone | GitHub issues | Exit check |
| --- | --- | --- |
| M0 Recovery | #4–#7 | Reproduce both builds and record journey failures |
| M1 Upload and review | #8–#10 | One independent reviewer publishes correctly classified questions |
| M2 Practice sessions | #11–#13 | Start untimed practice from eligible questions |
| M3 Interactive practice | #14–#17 | Check answers, review feedback and retry mistakes |
| M4 Exams | #18–#20 | Publish and grade a timed mock |
| M5 Revision | #21–#23 | Resume work and review topic performance |
| M6 Private beta | #24–#27 | Verify core journeys and collect pilot feedback |

## Source backup and restore

Run from the repository root on a reviewed revision containing these safeguards. Choose a new destination outside the checkout. Keep the result private until verification and content review succeed.

```bash
set -eu
umask 077
ref=$(git rev-parse HEAD)
out=$(mktemp -d)
git archive --format=zip --output="$out/source.zip" "$ref"
python scripts/verify_source_restore.py "$out/source.zip" "$ref"
printf 'Verified source in %s at %s\n' "$out" "$ref"
```

The verifier restores each file into a temporary directory and compares its bytes with Git. It rejects unexpected paths and local data. This is a source snapshot only. Uncommitted edits, database rows, private uploads, environment values and Git history need separate handling. Keep real configuration and permitted data in access-controlled backups. Review example files before distribution. Never commit a backup.

## Recovery and rollback

1. Preserve local edits and stop writes before restoring state. Keep uploads outside the checkout using NICAT_DOCUMENT_PRIVATE_ROOT. Back up existing uploads before pulling a change that stops tracking them, since Git may remove the working copies. Verify the external copy and service access before switching.
2. For a source rollback, use a separate worktree at a previously verified clean revision. Run the backend and frontend checks there. Revert the offending change on a review branch and merge via PR. Avoid reverting the upload exclusions or reintroducing archived files.
3. The isolated SQLite backup drill passed integrity and foreign key checks. It does not validate PostgreSQL. For PostgreSQL use the existing backup script with the intended environment, protect the dump and restore into an empty disposable database on an isolated server with compatible versions. Verify migrations, record counts and application reads before any cutover. Keep the previous database available until verification succeeds.
4. If checks fail, leave the live service unchanged and record the failure without private data. Deleting files from a new revision does not remove historical copies.
