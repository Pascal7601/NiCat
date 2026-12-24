"""Single-process worker for the student upload queue."""
from time import sleep
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.document_intake.models import DocumentSubmission
from apps.document_intake.services import process_one, upload_provider
from apps.question_generation.models import QuestionGenerationJob
from apps.question_generation.services import process_job


class Command(BaseCommand):
    help = "Scan new uploads and prepare questions. Run one copy alongside Django."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one batch, then exit.")
        parser.add_argument("--retry", type=UUID, help="Retry a failed generation job by ID.")

    def run_job(self, pk, document_id):
        result = process_job(pk)
        self.stdout.write(f"Questions job={pk} document={document_id} {result}")
        if result == "failed":
            self.stderr.write(f"After resolving the failure, run nicat_process_uploads --retry {pk}")

    def handle(self, *args, **options):
        if not settings.NICAT_DOCUMENT_INTAKE_ENABLED or not upload_provider():
            raise CommandError("Enable document intake and configure question generation first.")
        jobs = QuestionGenerationJob.objects.filter(document__state=DocumentSubmission.State.QUESTIONS)
        if options["retry"]:
            pk = options["retry"]
            changed = jobs.filter(pk=pk, state__in=["failed", "blocked"]).update(
                state="queued", failure_code="", finished_at=None
            )
            if not changed:
                raise CommandError("No failed or blocked upload job with that ID.")
            document_id = QuestionGenerationJob.objects.values_list("document_id", flat=True).get(pk=pk)
            self.run_job(pk, document_id)
            return

        self.stdout.write("Watching for uploads. Press Ctrl+C to stop.")
        while True:
            if not options["once"]:
                close_old_connections()
            pending = DocumentSubmission.objects.filter(
                state__in=["pending_scan", "processing_error"], scan_state__in=["pending", "error"]
            ).exclude(ai_consent_provider="").order_by("updated_at")
            for pk, file_type in list(pending.values_list("pk", "file_type")[:5]):
                result = process_one(pk)
                self.stdout.write(f"Scan document={pk} {result}")
                if result == "extraction_error" and file_type == "pdf":
                    self.stderr.write(f"Check OCR, then dry-run nicat_retry_document_extraction {pk}")
                if result == "scanner_error":
                    self.stderr.write("Check ClamAV. The upload will be retried.")
                    break
            queued = jobs.filter(state="queued").order_by("created_at")
            for pk, document_id in list(queued.values_list("pk", "document_id")[:5]):
                self.run_job(pk, document_id)
            if options["once"]:
                return
            sleep(5)
