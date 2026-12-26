"""Staff-specific operations with explicit RBAC and append-only rights decisions.

Approval/publication operations for other domains MUST call their original services.
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.resources.models import SourceDocument

from .models import SourceRightsDecision

EXAM_PERMISSIONS = (
    "questions.view_questionrevision", "exams.add_examtemplate", "exams.add_examversion",
    "exams.add_examquestion", "exams.change_examversion",
)


def workspace_permissions(user):
    """Navigation mirrors the API gates. Each action still checks its own permissions."""
    if not (settings.NICAT_STAFF_WORKSPACE_ENABLED and user.is_active and user.is_staff):
        return {}
    has = user.has_perm
    return {
        "exams": user.has_perms(EXAM_PERMISSIONS),
        "review_questions": settings.NICAT_DOCUMENT_INTAKE_ENABLED and settings.NICAT_QUESTION_GENERATION_ENABLED
                            and (
                                has("question_generation.review_question_candidate")
                                or (
                                    has("question_generation.import_question_candidate")
                                    and has("questions.add_question")
                                    and has("questions.add_questionrevision")
                                    and has("questions.change_questionrevision")
                                )
                            ),
        "questions": has("study_tutor.view_tutorexplanation") and has("questions.view_questionrevision"),
        "marking": has("attempts.review_written_answers"),
        "sources": has("study_tutor.view_sourceexcerpt") or (
            has("resources.view_sourcedocument") and has("staff_workspace.review_source_rights")
            and has("resources.change_sourcedocument")),
        "tutor": has("study_tutor.view_tutorexplanation"),
        "followups": has("study_coach.view_tutorfollowup"),
        "contributions": has("contributions.view_contribution"),
        "documents": settings.NICAT_DOCUMENT_INTAKE_ENABLED and any(has("document_intake." + code)
            for code in ("review_document_rights", "review_document_academic", "map_document_units")),
        "generate": settings.NICAT_QUESTION_GENERATION_ENABLED and has("question_generation.request_question_generation"),
        "external_authorization": settings.NICAT_QUESTION_GENERATION_ENABLED
                                  and has("question_generation.approve_external_question_ai"),
        "past_papers": settings.NICAT_PAST_PAPERS_ENABLED and any(has(code) for code in (
            "past_papers.extract_paper_questions", "past_papers.verify_paper_questions",
            "past_papers.request_paper_variations", "past_papers.review_paper_variations",
            "question_generation.approve_external_question_ai")),
    }


class StaffConflict(Exception):
    pass


def require_staff(user, *permissions):
    if not user.is_authenticated or not user.is_active or not user.is_staff:
        raise PermissionDenied("Active staff account required")
    if permissions and not all(user.has_perm(name) for name in permissions):
        raise PermissionDenied("This staff role is not authorized for the operation")


@transaction.atomic
def decide_rights(*, document_id, actor, rights_status, rationale):
    require_staff(actor, "staff_workspace.review_source_rights", "resources.change_sourcedocument")
    rationale = rationale.strip()
    if len(rationale) < 30:
        raise StaffConflict("Provide at least 30 characters of verified rights evidence")
    if rights_status not in (SourceDocument.Rights.ALLOWED, SourceDocument.Rights.RESTRICTED):
        raise StaffConflict("Choose an explicit allowed or restricted decision")
    document = SourceDocument.objects.select_for_update().get(pk=document_id)
    old = document.rights_status
    if old == rights_status:
        raise StaffConflict("Rights status is already set to this decision")
    document.rights_status = rights_status
    document.full_clean()
    document.save(update_fields=["rights_status"])
    SourceRightsDecision.objects.create(
        document=document, actor=actor, previous_status=old,
        new_status=rights_status, rationale=rationale,
    )
    return document
