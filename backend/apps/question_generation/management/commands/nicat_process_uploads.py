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
            self.stdout.write(f"{pk} {process_job(pk)}")
            return

        self.stdout.write("Watching for uploads. Press Ctrl+C to stop.")
        while True:
            if not options["once"]:
                close_old_connections()
            pending = DocumentSubmission.objects.filter(
                state__in=["pending_scan", "processing_error"], scan_state__in=["pending", "error"]
            ).exclude(ai_consent_provider="").order_by("updated_at")
            for pk in list(pending.values_list("pk", flat=True)[:5]):
                result = process_one(pk)
                self.stdout.write(f"Scan {pk} {result}")
                if result == "scanner_error":
                    self.stderr.write("Check ClamAV. The upload will be retried.")
                    break
            queued = jobs.filter(state="queued").order_by("created_at")
            for pk in list(queued.values_list("pk", flat=True)[:5]):
                self.stdout.write(f"Questions {pk} {process_job(pk)}")
            if options["once"]:
                return
            sleep(5)
