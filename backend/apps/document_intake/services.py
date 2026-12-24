"""Private intake. New opt-in uploads go directly from scanning to AI drafting."""
import hashlib
import os
import re
import socket
import struct
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps.academics.models import CurriculumUnit, CurriculumVersion, Unit

from .models import DocumentReviewEvent, DocumentSubmission
from .storage import private_path, save_original


def upload_provider():
    provider = settings.NICAT_QUESTION_AI_PROVIDER
    if not settings.NICAT_QUESTION_GENERATION_ENABLED:
        return ""
    if provider == "mock":
        return provider
    if provider in ("gemini", "openai") and settings.NICAT_QUESTION_AI_REMOTE_ENABLED and settings.NICAT_AI_MODEL:
        return provider
    return ""


class IntakeConflict(Exception):
    pass


class IntakeQuotaExceeded(Exception):
    pass


def _require_reviewer(actor, perm):
    if not actor.is_active or not actor.is_staff or not actor.has_perm(perm):
        raise PermissionDenied("Academic document review permission required")


def _mapping_exists(programme, unit):
    return CurriculumUnit.objects.filter(curriculum_version__programme=programme, unit=unit).exists()


def _audit(entry, actor, action, rationale):
    DocumentReviewEvent.objects.create(document=entry, actor=actor, action=action, rationale=rationale)


@transaction.atomic
def submit_document(*, student, file, validated):
    """Quarantine a document; do NOT scan or publish in the HTTP request."""
    type(student).objects.select_for_update().get(pk=student.pk)
    daily = max(0, int(getattr(settings, "NICAT_DOCUMENT_DAILY_LIMIT", 3)))
    if DocumentSubmission.objects.filter(student=student, created_at__date=timezone.localdate()).count() >= daily:
        raise IntakeQuotaExceeded("Daily document submission limit reached")
    programme = validated["programme"]
    unit = validated.get("unit")
    if unit and not _mapping_exists(programme, unit):
        raise IntakeConflict("Selected unit is not associated with this programme. Request a missing unit instead.")
    if not unit and not validated.get("suggested_unit_title", "").strip():
        raise IntakeConflict("Select a unit or request a missing unit")
    if not validated.get("permit_question_generation"):
        raise IntakeConflict("Explicit permission for question drafting is required for this submission route")
    original_name = os.path.basename((file.name or "document").replace("\\", "/"))[:180]
    suffix = Path(original_name).suffix.lower()
    if suffix not in (".pdf", ".txt"):
        raise IntakeConflict("Only PDF and TXT documents are accepted")
    file_type = suffix[1:]
    key = f"{uuid.uuid4().hex}{suffix}"
    try:
        size, sha = save_original(file, key, file_type)
        provider = validated.get("ai_consent_provider", "")
        duplicates = DocumentSubmission.objects.filter(sha256=sha)
        if provider:
            # Scanner outages are temporary. The worker retries these uploads automatically.
            duplicate = duplicates.filter(
                student=student, unit=unit, ai_consent_provider=provider,
            ).filter(
                Q(state__in=["pending_scan", "questions"])
                | Q(state="processing_error", scan_state__in=["error", "processing"]),
            ).exclude(question_generation_jobs__state__in=["failed", "blocked"]).exists()
            if duplicate:
                raise IntakeConflict("You already uploaded this file for this unit. Check your uploads below.")
        else:
            duplicate = duplicates.exists()
        entry = DocumentSubmission(
            student=student, programme=programme, unit=unit,
            suggested_unit_title=validated.get("suggested_unit_title", ""),
            suggested_unit_code=validated.get("suggested_unit_code", ""),
            year_number=validated.get("year_number"), semester_number=validated.get("semester_number"),
            title=validated["title"], description=validated.get("description", ""),
            suggested_topics=validated.get("suggested_topics", ""),
            document_type=validated["document_type"], rights_basis=validated["rights_basis"],
            rights_evidence=validated.get("rights_evidence", ""),
            author_or_owner=validated["author_or_owner"],
            ai_consent_provider=provider, permit_question_generation=True,
            permit_resource_display=validated.get("permit_resource_display", False),
            permit_tutor_use=validated.get("permit_tutor_use", False),
            original_filename=original_name, stored_key=key, file_type=file_type,
            size_bytes=size, sha256=sha, possible_duplicate=duplicate,
        )
        entry.full_clean()
        entry.save()
        if provider:
            _audit(entry, student, "ai_consent", f"Uploader permitted {provider} processing and reviewed question publication.")
        return entry
    except Exception:
        # Database/save failure must not leave an untracked file behind.
        private_path(key).unlink(missing_ok=True)
        raise


@transaction.atomic
def withdraw_document(*, document_id, student):
    try:
        entry = DocumentSubmission.objects.select_for_update().get(pk=document_id, student=student)
    except DocumentSubmission.DoesNotExist:
        raise PermissionDenied("Document not found")
    if entry.state != DocumentSubmission.State.WITHDRAWN:
        entry.state = DocumentSubmission.State.WITHDRAWN
        entry.save(update_fields=["state", "updated_at"])
        _audit(entry, student, "withdrawn", "Contributor withdrew this document")
    # The private original remains isolated for retention review; never expose it.
    return entry


def scan_with_clamav(path):
    """
    Scan a private document using ClamAV's INSTREAM protocol.

    Returns:
        clean   - ClamAV confirms the file is clean.
        blocked - ClamAV detects malware.
        error   - Scanner unavailable, protocol error, or scan failure.

    Fail closed: errors never count as clean.
    """
    host = getattr(settings, "NICAT_CLAMAV_HOST", "127.0.0.1")
    port = int(getattr(settings, "NICAT_CLAMAV_PORT", 3310))

    try:
        path = Path(path)

        if not path.is_file():
            return "error"

        with socket.create_connection((host, port), timeout=10) as connection:
            connection.settimeout(45)

            # Start ClamAV INSTREAM scan.
            connection.sendall(b"zINSTREAM\0")

            with path.open("rb") as document:
                while chunk := document.read(64 * 1024):
                    connection.sendall(struct.pack("!I", len(chunk)))
                    connection.sendall(chunk)

            # Zero-length chunk marks the end of the file.
            connection.sendall(struct.pack("!I", 0))

            response = bytearray()

            while len(response) < 4096:
                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if b"\0" in chunk:
                    break

            result = response.decode("utf-8", errors="replace").strip("\0\r\n")

            if result == "stream: OK":
                return "clean"

            if result.startswith("stream: ") and result.endswith(" FOUND"):
                return "blocked"

            return "error"

    except (OSError, ValueError, OverflowError):
        return "error"


def extract_text(path, file_type):
    """Extract bounded text; OCR only after an already-clean malware scan.

    process_one() is the only normal caller. Never call this on unscanned uploads.
    """
    if file_type == "txt":
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
        pages = 1
    else:
        from pypdf import PdfReader
        reader = PdfReader(str(path), strict=True)
        if reader.is_encrypted:
            raise IntakeConflict("Encrypted PDFs require separate review")
        if len(reader.pages) > 80:
            raise IntakeConflict("PDF exceeds the 80-page review limit")
        pages = len(reader.pages)
        fragments = []
        remaining = 100_000
        for page in reader.pages:
            if remaining <= 0:
                break
            extracted = (page.extract_text() or "")[:remaining]
            fragments.append(extracted)
            remaining -= len(extracted)
        text = "\n".join(fragments)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    if len(text.strip()) < 100:
        if file_type == "pdf" and getattr(settings, "NICAT_DOCUMENT_OCR_ENABLED", False):
            from .ocr import OCRExtractionError, ocr_pdf
            try:
                return ocr_pdf(
                    path,
                    tesseract_cmd=getattr(settings, "NICAT_TESSERACT_CMD", "tesseract"),
                    language=getattr(settings, "NICAT_OCR_LANGUAGE", "eng"),
                )
            except OCRExtractionError as exc:
                raise IntakeConflict(f"OCR extraction failed: {exc}") from exc
        raise IntakeConflict("Document has too little extractable text; manual review/OCR may be needed")
    return text[:100_000], pages



def process_one(document_id):
    """Run from a private admin command, not public requests. Fail closed on every error."""
    with transaction.atomic():
        entry = DocumentSubmission.objects.select_for_update().get(pk=document_id)
        if entry.state in (DocumentSubmission.State.WITHDRAWN, DocumentSubmission.State.REJECTED, DocumentSubmission.State.APPROVED):
            return "skipped"
        if entry.scan_state not in (DocumentSubmission.ScanState.PENDING, DocumentSubmission.ScanState.ERROR):
            return "skipped"
        entry.scan_state = DocumentSubmission.ScanState.PROCESSING
        entry.save(update_fields=["scan_state", "updated_at"])
    path = private_path(entry.stored_key)
    result = scan_with_clamav(path)
    if result == "blocked":
        with transaction.atomic():
            current = DocumentSubmission.objects.select_for_update().get(pk=document_id)
            if current.state == current.State.WITHDRAWN:
                return "skipped"
            current.scan_state = DocumentSubmission.ScanState.BLOCKED
            current.state = DocumentSubmission.State.REJECTED
            current.save(update_fields=["scan_state", "state", "updated_at"])
        return "blocked"
    if result != "clean":
        with transaction.atomic():
            current = DocumentSubmission.objects.select_for_update().get(pk=document_id)
            if current.state == current.State.WITHDRAWN:
                return "skipped"
            current.scan_state = DocumentSubmission.ScanState.ERROR
            current.state = DocumentSubmission.State.PROCESSING_ERROR
            current.save(update_fields=["scan_state", "state", "updated_at"])
        return "scanner_error"
    try:
        if entry.ai_consent_provider:
            with path.open("rb") as original:
                if hashlib.file_digest(original, "sha256").hexdigest() != entry.sha256:
                    raise IntakeConflict("The private original has changed")
        text, pages = extract_text(path, entry.file_type)
    except Exception as exc:
        import logging

        reason = type(exc).__name__

        if isinstance(exc, IntakeConflict):
            reason = str(exc)
        elif isinstance(exc, ModuleNotFoundError):
            reason = f"Missing Python package: {exc.name}"

        logging.getLogger(__name__).error(
            "Extraction failed for %s (%s): %s",
            document_id,
            entry.file_type,
            reason,
        )

        with transaction.atomic():
            current = DocumentSubmission.objects.select_for_update().get(pk=document_id)
            if current.state == current.State.WITHDRAWN:
                return "skipped"
            current.scan_state = DocumentSubmission.ScanState.CLEAN
            current.extraction_state = DocumentSubmission.ExtractionState.ERROR
            current.state = DocumentSubmission.State.PROCESSING_ERROR
            current.save(update_fields=["scan_state", "extraction_state", "state", "updated_at"])
        return "extraction_error"
    with transaction.atomic():
        current = DocumentSubmission.objects.select_for_update().get(pk=document_id)
        current.scan_state = DocumentSubmission.ScanState.CLEAN
        current.extraction_state = DocumentSubmission.ExtractionState.DONE
        current.extracted_text = text
        current.page_count = pages
        if current.state in (current.State.WITHDRAWN, current.State.REJECTED):
            return "skipped"
        if current.ai_consent_provider:
            from apps.question_generation.services import queue_upload
            current.state = current.State.QUESTIONS
            queue_upload(current)
        else:
            current.state = current.State.PENDING_REVIEW if current.unit_id else current.State.NEEDS_MAPPING
        current.save(update_fields=["scan_state", "extraction_state", "extracted_text", "page_count", "state", "updated_at"])
    return "ready"


def available_review_actions(entry, actor):
    """UI hints only: review_document() remains the authorization boundary."""
    if not (actor.is_authenticated and actor.is_active and actor.is_staff):
        return []
    if entry.ai_consent_provider or entry.student_id == actor.pk or entry.state in (
        entry.State.APPROVED, entry.State.REJECTED, entry.State.WITHDRAWN
    ):
        return []

    actions = []
    if not entry.unit_id and actor.has_perm("document_intake.map_document_units"):
        actions.append("map_unit")

    checked = (entry.scan_state == entry.ScanState.CLEAN
               and entry.extraction_state == entry.ExtractionState.DONE)
    if checked and entry.unit_id and _mapping_exists(entry.programme, entry.unit):
        if (entry.state == entry.State.RIGHTS_HOLD
                and not entry.rights_reviewed_by_id
                and actor.has_perm("document_intake.review_document_rights")):
            actions.append("release_rights_hold")
        if entry.state == entry.State.PENDING_REVIEW:
            if (not entry.rights_reviewed_by_id
                    and actor.has_perm("document_intake.review_document_rights")):
                actions.extend(("rights_clear", "rights_hold"))
            if (entry.rights_reviewed_by_id
                    and entry.rights_reviewed_by_id != actor.pk
                    and not entry.possible_duplicate
                    and actor.has_perm("document_intake.review_document_academic")):
                actions.append("academic_approve")

    if actor.has_perm("document_intake.review_document_academic"):
        actions.append("reject")
    return actions


@transaction.atomic
def review_document(*, document_id, actor, action, rationale, unit=None):
    """One narrow service for staff actions, with independent rights/academic approval."""
    entry = DocumentSubmission.objects.select_for_update().get(pk=document_id)
    if entry.ai_consent_provider:
        raise IntakeConflict("Review the extracted questions instead.")
    if entry.state in (DocumentSubmission.State.REJECTED, DocumentSubmission.State.WITHDRAWN, DocumentSubmission.State.APPROVED):
        raise IntakeConflict("This submission is already closed")
    rationale = (rationale or "").strip()
    if len(rationale) < 25:
        raise IntakeConflict("A review rationale of at least 25 characters is required")
    if action == "map_unit":
        _require_reviewer(actor, "document_intake.map_document_units")
        if not unit or not _mapping_exists(entry.programme, unit):
            raise IntakeConflict("Staff must choose a unit already mapped to the selected programme")
        entry.unit = unit
        if (
            entry.scan_state == entry.ScanState.CLEAN
            and entry.extraction_state == entry.ExtractionState.DONE
            and entry.state != entry.State.RIGHTS_HOLD
        ):
            entry.state = entry.State.PENDING_REVIEW
        entry.save(update_fields=["unit", "state", "updated_at"])
    elif action == "release_rights_hold":
        _require_reviewer(actor, "document_intake.review_document_rights")

        if entry.student_id == actor.pk:
            raise IntakeConflict("Uploader cannot release their own rights hold")

        if entry.state != entry.State.RIGHTS_HOLD:
            raise IntakeConflict("Document is not on rights hold")

        if entry.rights_reviewed_by_id:
            raise IntakeConflict(
                "Already cleared rights require separate administrative review"
            )

        if (
            entry.scan_state != entry.ScanState.CLEAN
            or entry.extraction_state != entry.ExtractionState.DONE
        ):
            raise IntakeConflict(
                "Document must pass scanning and text extraction first"
            )

        if not entry.unit_id or not _mapping_exists(entry.programme, entry.unit):
            raise IntakeConflict(
                "Document must have a verified programme unit mapping"
            )

        # Releasing the hold does not grant rights clearance.
        entry.state = entry.State.PENDING_REVIEW
        entry.save(update_fields=["state", "updated_at"])

    elif action in ("rights_clear", "rights_hold"):
        _require_reviewer(actor, "document_intake.review_document_rights")
        if entry.scan_state != entry.ScanState.CLEAN or entry.extraction_state != entry.ExtractionState.DONE:
            raise IntakeConflict("Document must pass security scanning and extraction first")
        if entry.student_id == actor.pk:
            raise IntakeConflict("Uploader cannot review their own submission")

        if entry.state != entry.State.PENDING_REVIEW or entry.rights_reviewed_by_id:
            raise IntakeConflict(
                "Rights review unavailable; resolve any hold before clearing rights"
            )
        if action == "rights_hold":
            entry.state = entry.State.RIGHTS_HOLD
            entry.save(update_fields=["state", "updated_at"])
        else:
            if entry.state != entry.State.PENDING_REVIEW or entry.rights_reviewed_by_id:
                raise IntakeConflict("Rights review unavailable for this submission")
            if entry.student_id == actor.pk:
                raise IntakeConflict("Uploader cannot review their own submission")
            entry.rights_reviewed_by = actor
            entry.rights_reviewed_at = timezone.now()
            entry.save(update_fields=["rights_reviewed_by", "rights_reviewed_at", "updated_at"])
    elif action in ("academic_approve", "reject"):
        _require_reviewer(actor, "document_intake.review_document_academic")
        if entry.student_id == actor.pk:
            raise IntakeConflict("Uploader cannot review their own submission")
        if action == "reject":
            entry.state = entry.State.REJECTED
            entry.save(update_fields=["state", "updated_at"])
        else:
            if entry.state == entry.State.RIGHTS_HOLD:
                raise IntakeConflict(
                    "Document is on rights hold. Release the hold and clear rights first"
                )

            if entry.state != entry.State.PENDING_REVIEW:
                raise IntakeConflict("Document is not ready for academic approval")

            if not entry.unit_id or not _mapping_exists(entry.programme, entry.unit):
                raise IntakeConflict(
                    "Document must have a verified programme unit mapping"
                )
            if entry.scan_state != entry.ScanState.CLEAN or entry.extraction_state != entry.ExtractionState.DONE:
                raise IntakeConflict("Document has not passed file checks")
            if entry.possible_duplicate:
                raise IntakeConflict("Duplicate flag requires investigation and resolution outside this simple approval flow")
            if not entry.rights_reviewed_by_id or entry.rights_reviewed_by_id in (actor.pk, entry.student_id):
                raise IntakeConflict("An independent rights reviewer must approve first")
            if actor.pk == entry.student_id:
                raise IntakeConflict("Uploader cannot approve their own document")
            entry.academic_reviewed_by = actor
            entry.academic_reviewed_at = timezone.now()
            entry.state = entry.State.APPROVED
            entry.save(update_fields=["academic_reviewed_by", "academic_reviewed_at", "state", "updated_at"])
    else:
        raise IntakeConflict("Unknown review action")
    _audit(entry, actor, action, rationale)
    # Deliberately no QuestionRevision, SourceDocument or SourceExcerpt created.
    return entry


@transaction.atomic
def create_and_map_verified_unit(
    *, document_id, actor, curriculum_version, title, year_number,
    semester_number, rationale, catalogue_verified=False,
):
    """Explicit staff catalogue approval of a student-suggested unit.

    The catalogue is authoritative; suggestions do not auto-create units.
    Shared global Unit records are reused by exact title only after explicit
    staff confirmation. Writes and the mapping audit event are atomic.
    """
    _require_reviewer(actor, "document_intake.map_document_units")
    _require_reviewer(actor, "academics.add_curriculumunit")
    if not catalogue_verified:
        raise IntakeConflict("Confirm that the unit and curriculum placement have been verified")
    rationale = (rationale or "").strip()
    if len(rationale) < 25:
        raise IntakeConflict("A review rationale of at least 25 characters is required")
    normalized_title = re.sub(r"\s+", " ", title or "").strip()
    if len(normalized_title) < 4 or len(normalized_title) > 200:
        raise IntakeConflict("Enter a verified unit title of 4–200 characters")
    entry = DocumentSubmission.objects.select_for_update().get(pk=document_id)
    if entry.state in (entry.State.WITHDRAWN, entry.State.REJECTED, entry.State.APPROVED):
        raise IntakeConflict("This document is closed and cannot be mapped")
    if entry.unit_id:
        raise IntakeConflict("Document already has a verified unit; use the current mapping")

    # Lock the curriculum row so concurrent requests through this workflow
    # cannot add duplicate mappings for the same curriculum version.
    version = CurriculumVersion.objects.select_for_update().get(pk=curriculum_version.pk)
    if version.programme_id != entry.programme_id:
        raise IntakeConflict("Curriculum version does not belong to the submitted programme")

    candidates = list(Unit.objects.filter(title__iexact=normalized_title)[:2])
    if len(candidates) > 1:
        raise IntakeConflict("Multiple catalogue units share this title; resolve duplicates before mapping")
    created = False
    if candidates:
        unit = candidates[0]
    else:
        _require_reviewer(actor, "academics.add_unit")
        # Use a distinct slug so a similarly named unit does not cause a
        # collision; do not treat a suggested unit code as verified metadata.
        max_len = Unit._meta.get_field("slug").max_length or 200
        slug = f"{slugify(normalized_title)[:max(1, max_len - 9)]}-{uuid.uuid4().hex[:8]}"
        unit = Unit(title=normalized_title, slug=slug)
        unit.full_clean()
        unit.save()
        created = True

    mapping = CurriculumUnit.objects.filter(curriculum_version=version, unit=unit).first()
    if mapping is None:
        mapping = CurriculumUnit(
            curriculum_version=version, unit=unit,
            year_number=year_number, semester_number=semester_number,
        )
        mapping.full_clean()
        mapping.save()
    elif mapping.year_number != year_number or mapping.semester_number != semester_number:
        raise IntakeConflict("Existing curriculum placement differs; verify it before mapping")

    entry.unit = unit
    if (
        entry.scan_state == entry.ScanState.CLEAN
        and entry.extraction_state == entry.ExtractionState.DONE
        and entry.state != entry.State.RIGHTS_HOLD
    ):
        entry.state = entry.State.PENDING_REVIEW
    entry.save(update_fields=["unit", "state", "updated_at"])
    action = "unit_created_and_mapped" if created else "existing_unit_linked_and_mapped"
    audit_rationale = (
        f"{rationale} | curriculum={version.pk}; year={year_number}; "
        f"semester={semester_number}; suggested_code={entry.suggested_unit_code or '-'}"
    )
    _audit(entry, actor, action, audit_rationale)
    return entry, created
