"""Exercise the student endpoint and worker with synthetic files and local drafts."""
import os
import shutil
from unittest.mock import Mock

import pytest
from apps.document_intake import services
from apps.question_generation.models import GeneratedQuestionCandidate, QuestionGenerationJob
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from .synthetic_documents import make_image_only_pdf, make_text_pdf
from .test_document_intake import URL, as_user, intake_fixture  # noqa: F401

LIVE_SCAN = os.getenv("NICAT_TEST_CLAMD") == "1"
TEXT = b"Describe the three main benefits of cloud computing for university research teams. " * 3


@pytest.fixture
def pipeline(intake, settings, monkeypatch):
    owner, _, _, _, _, _, data, directory = intake
    settings.NICAT_DOCUMENT_PRIVATE_ROOT = directory
    settings.NICAT_DOCUMENT_INTAKE_ENABLED = settings.NICAT_QUESTION_GENERATION_ENABLED = True
    settings.NICAT_QUESTION_AI_PROVIDER = "mock"
    settings.NICAT_QUESTION_AI_REMOTE_ENABLED = False
    settings.NICAT_DOCUMENT_OCR_ENABLED = False
    scanner = Mock(wraps=services.scan_with_clamav) if LIVE_SCAN else Mock(return_value="clean")
    monkeypatch.setattr(services, "scan_with_clamav", scanner)
    student = as_user(owner)

    def submit(filename, content):
        fields = {**data, "ai_consent_provider": "mock", "file": SimpleUploadedFile(filename, content)}
        response = student.post(URL, fields, format="multipart")
        assert response.status_code == 201, response.data
        return response.data["id"]

    return student, submit, scanner


@pytest.mark.parametrize("kind", ["txt", "pdf", "scan"])
def test_file_to_drafts(pipeline, kind, tmp_path, settings):
    student, submit, scanner = pipeline
    if kind == "scan":
        if not shutil.which("tesseract"):
            pytest.skip("requires Tesseract")
        pk = submit("scan.pdf", make_image_only_pdf(tmp_path / "scan.pdf").read_bytes())
        call_command("nicat_process_uploads", once=True)
        assert student.get(URL).data["items"][0]["extraction_state"] == "error"
        settings.NICAT_DOCUMENT_OCR_ENABLED = True
        call_command("nicat_retry_document_extraction", str(pk))
        assert not QuestionGenerationJob.objects.exists()
        scanner.assert_called_once()
        call_command("nicat_retry_document_extraction", str(pk), confirm=True)
    elif kind == "pdf":
        submit("notes.pdf", make_text_pdf())
    else:
        submit("notes.txt", TEXT)

    call_command("nicat_process_uploads", once=True)
    call_command("nicat_process_uploads", once=True)
    assert scanner.call_count == (2 if kind == "scan" else 1)
    history = student.get(URL).data["items"][0]
    assert history["scan_state"] == "clean"
    assert history["question_status"] == "review"
    assert QuestionGenerationJob.objects.count() == 1
    assert GeneratedQuestionCandidate.objects.filter(state="draft").count() == 5


@pytest.mark.skipif(not LIVE_SCAN, reason="requires isolated clamd with the synthetic marker signature")
def test_scanner_blocks_synthetic_marker(pipeline):
    student, submit, _ = pipeline
    submit("marker.txt", b"NiCatSyntheticMarker " + TEXT)
    call_command("nicat_process_uploads", once=True)
    assert student.get(URL).data["items"][0]["scan_state"] == "blocked"
    assert not QuestionGenerationJob.objects.exists()
