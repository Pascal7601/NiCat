"""Dedicated staff UI API. No anonymous access, arbitrary proxy, or private student endpoints.

Published-state transitions use the existing domain services: the workspace does
not implement a second/looser approval path.
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.academics.models import Topic, Unit
from apps.attempts.models import GradeItem
from apps.common.openapi import documented, documented_methods, schema_serializer
from apps.contributions.models import Contribution
from apps.contributions.services import (
    ContributionConflict,
    approve_academic,
    clear_rights,
    hold_rights,
    reject,
    withdraw,
)
from apps.document_intake.models import DocumentSubmission
from apps.question_generation.models import QuestionGenerationJob
from apps.question_generation.services import pending_uploads
from apps.questions.models import QuestionRevision
from apps.resources.models import SourceDocument, SourceReference
from apps.study_coach.models import TutorFollowUp
from apps.study_coach.services import (
    CoachConflict,
    publish_followup,
    reject_followup,
    withdraw_followup,
)
from apps.study_tutor.models import SourceExcerpt, TutorExplanation
from apps.study_tutor.provider import TutorProviderError
from apps.study_tutor.services import (
    TutorConflict,
    approve_excerpt,
    make_draft,
    publish_explanation,
    withdraw_excerpt,
    withdraw_explanation,
)

from .serializers import (
    ActionSerializer,
    DocumentCreateSerializer,
    ExcerptCreateSerializer,
    FollowupAnswerSerializer,
    NoteSerializer,
    ReferenceCreateSerializer,
    RightsDecisionSerializer,
    TutorDraftEditSerializer,
)
from .services import StaffConflict, decide_rights, require_staff, workspace_permissions


def _enabled():
    return bool(getattr(settings, "NICAT_STAFF_WORKSPACE_ENABLED", False))


def _guard(request, *permissions):
    # Feature-off returns nothing about staff queues, including to superusers.
    if not _enabled():
        return Response({"code": "disabled"}, status=404)
    require_staff(request.user, *permissions)
    return None


def _action(request, allowed):
    serializer = ActionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    value = serializer.validated_data["action"]
    if value not in allowed:
        return None
    return value


def _conflict(exc):
    return Response({"code": "conflict", "message": str(exc)}, status=409)


def _invalid(exc):
    return Response({"code": "invalid", "message": str(exc)}, status=400)


def _source_payload(x):
    return {
        "id": str(x.pk), "state": x.state, "topic_id": str(x.topic_id),
        "topic": x.topic.title, "reference_id": str(x.reference_id),
        "document_id": str(x.reference.document_id),
        "document": x.reference.document.title,
        "rights_status": x.reference.document.rights_status,
        "text": x.text, "approved_by": str(x.approved_by_id) if x.approved_by_id else None,
    }


def _tutor_payload(x):
    return {
        "id": str(x.pk), "state": x.state, "version": x.version,
        "revision_id": str(x.revision_id), "question": x.revision.prompt[:400],
        "topic": x.revision.question.topic.title,
        "explanation": x.explanation, "common_mistake": x.common_mistake,
        "practice_tip": x.practice_tip, "model_name": x.model_name,
        "citations": [
            {"id": str(c.pk), "document": c.reference.document.title,
             "rights_status": c.reference.document.rights_status,
             "state": c.state, "text": c.text[:500]}
            for c in x.citations.all()
        ],
    }


def _contrib_payload(x):
    return {
        "id": str(x.pk), "state": x.state, "title": x.title, "unit": x.unit.title,
        "student_id": str(x.student_id), "body": x.body,
        "author_declaration": x.author_declaration, "allow_display": x.allow_display,
        "allow_ai_use": x.allow_ai_use, "possible_duplicate": x.possible_duplicate,
        "rights_review_note": x.rights_review_note,
        "academic_review_note": x.academic_review_note,
        "rights_reviewed_by": str(x.rights_reviewed_by_id) if x.rights_reviewed_by_id else None,
        "academic_reviewed_by": str(x.academic_reviewed_by_id) if x.academic_reviewed_by_id else None,
        "decisions": [
            {"action": d.action, "rationale": d.rationale, "actor_id": str(d.actor_id),
             "created_at": d.created_at.isoformat()}
            for d in x.decisions.all()
        ],
    }


def _followup_payload(x):
    return {
        "id": str(x.pk), "state": x.state, "question": x.question,
        "student_id": str(x.student_id), "draft_answer": x.draft_answer,
        "published_answer": x.published_answer,
        "citations": [
            {"id": str(c.pk), "document": c.reference.document.title,
             "state": c.state, "rights_status": c.reference.document.rights_status,
             "text": c.text[:500]}
            for c in x.citations.all()
        ],
    }


@documented(operation_id="staff_overview_retrieve", description="Return staff workspace permissions, tool availability, queue counts, and archive flags for the authenticated staff member.", request=None, responses={200: schema_serializer("StaffWorkspaceOverview", {"current_user_id": serializers.UUIDField(), "permissions": serializers.JSONField(), "counts": serializers.JSONField(), "tools": serializers.JSONField(), "archive": serializers.JSONField()})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def overview(request):
    refused = _guard(request)
    if refused is not None:
        return refused
    user = request.user
    permissions = workspace_permissions(user)
    if not any(permissions.values()):
        raise PermissionDenied("No staff workspace queue permissions assigned")
    has = user.has_perm
    tools = {
        "view_documents": has("resources.view_sourcedocument"),
        "view_references": has("resources.view_sourcereference"),
        "view_excerpts": has("study_tutor.view_sourceexcerpt"),
        "add_document": has("resources.add_sourcedocument"),
        "decide_rights": has("staff_workspace.review_source_rights") and has("resources.change_sourcedocument"),
        "add_reference": has("resources.add_sourcereference"),
        "add_excerpt": has("study_tutor.add_sourceexcerpt"),
        "approve_tutor": has("study_tutor.approve_tutor_content"),
        "generate_tutor": settings.NICAT_AI_TUTOR_GENERATION_ENABLED and has("study_tutor.approve_tutor_content"),
        "tutor_enabled": settings.NICAT_AI_TUTOR_ENABLED or settings.NICAT_AI_TUTOR_GENERATION_ENABLED,
        "followups_enabled": settings.NICAT_AI_TUTOR_ENABLED and settings.NICAT_AI_FOLLOWUPS_ENABLED,
        # Keep feature availability separate from the role-specific action permissions.
        "past_papers_enabled": settings.NICAT_PAST_PAPERS_ENABLED,
        # Fine-grained UI capabilities mirror the existing action-level API guards.
        "contribution_rights_review": has("contributions.review_contribution_rights"),
        "contribution_rights_edit": has("contributions.review_contribution_rights")
                                    and has("contributions.change_contribution"),
        "contribution_content_review": has("contributions.review_contribution_content"),
        "contribution_content_edit": has("contributions.review_contribution_content")
                                    and has("contributions.change_contribution"),
        "past_papers_extract": settings.NICAT_PAST_PAPERS_ENABLED
                               and has("past_papers.extract_paper_questions"),
        "past_papers_verify": settings.NICAT_PAST_PAPERS_ENABLED
                              and has("past_papers.verify_paper_questions"),
        "past_papers_request_variations": settings.NICAT_PAST_PAPERS_ENABLED
                                          and has("past_papers.request_paper_variations"),
        "past_papers_review_variations": settings.NICAT_PAST_PAPERS_ENABLED
                                         and has("past_papers.review_paper_variations"),
        "past_papers_external_authorization": settings.NICAT_PAST_PAPERS_ENABLED
                                              and has("question_generation.approve_external_question_ai"),
        "question_generation_request": settings.NICAT_QUESTION_GENERATION_ENABLED
                                       and has("question_generation.request_question_generation"),
        "question_generation_review": settings.NICAT_QUESTION_GENERATION_ENABLED
                                      and has("question_generation.review_question_candidate"),
        "question_generation_import": settings.NICAT_QUESTION_GENERATION_ENABLED
                                      and has("question_generation.import_question_candidate")
                                      and has("questions.add_question")
                                      and has("questions.add_questionrevision")
                                      and has("questions.change_questionrevision"),
        "question_generation_external_authorization": settings.NICAT_QUESTION_GENERATION_ENABLED
                                                      and has("question_generation.approve_external_question_ai"),
    }
    counts = {}
    if permissions["marking"]:
        counts["marking_pending"] = GradeItem.objects.filter(status=GradeItem.Status.PENDING).count()
    if permissions["questions"]:
        counts["published"] = QuestionRevision.objects.filter(
            status=QuestionRevision.Status.PUBLISHED, question__is_active=True).count()
    if permissions["review_questions"]:
        question_queue = pending_uploads(user)
        if not user.has_perm("question_generation.review_question_candidate"):
            question_queue = question_queue.filter(
                state="approved",
                job__document__state=DocumentSubmission.State.APPROVED,
                job__document__ai_consent_provider="",
            )
        counts["questions_pending"] = question_queue.count()
    if permissions["sources"] and tools["view_excerpts"]:
        counts["sources_pending"] = SourceExcerpt.objects.filter(state=SourceExcerpt.State.DRAFT).count()
    if permissions["tutor"]:
        counts["tutor_drafts"] = TutorExplanation.objects.filter(state=TutorExplanation.State.DRAFT).count()
    if permissions["contributions"]:
        counts["contributions_pending"] = Contribution.objects.filter(state=Contribution.State.PENDING).count()
    if permissions["followups"]:
        counts["followups_pending"] = TutorFollowUp.objects.filter(state=TutorFollowUp.State.DRAFT).count()
    if permissions["documents"]:
        counts["documents_pending"] = DocumentSubmission.objects.filter(ai_consent_provider="").exclude(
            state__in=(DocumentSubmission.State.APPROVED, DocumentSubmission.State.REJECTED,
                       DocumentSubmission.State.WITHDRAWN)
        ).count()
    # Older submissions never gain AI consent by appearing in this workspace.
    old = DocumentSubmission.objects.filter(ai_consent_provider="")
    archive = {
        "documents": permissions["documents"] and old.exists(),
        "generate": permissions["generate"] and QuestionGenerationJob.objects.filter(document__ai_consent_provider="").exists(),
        "past_papers": permissions["past_papers"] and old.filter(
            document_type=DocumentSubmission.DocumentType.AUTHORIZED_PAPER).exists(),
        "contributions": permissions["contributions"] and Contribution.objects.exists(),
    }
    if permissions["tutor"] and not tools["tutor_enabled"]:
        tools["tutor_enabled"] = TutorExplanation.objects.exists()
    if permissions["followups"] and not tools["followups_enabled"]:
        tools["followups_enabled"] = TutorFollowUp.objects.exists()
    return Response({"current_user_id": str(user.pk), "permissions": permissions, "counts": counts, "tools": tools, "archive": archive})


@documented(operation_id="staff_source_units_list", description="List catalogue units available when adding a source document in the staff workspace.", request=None, responses={200: schema_serializer("StaffSourceUnitList", {"items": schema_serializer("StaffSourceUnit", {"id": serializers.UUIDField(), "title": serializers.CharField()}, many=True)})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def source_units(request):
    refused = _guard(request, "resources.view_sourcedocument")
    if refused is not None:
        return refused
    return Response({"items": [{"id": str(u.pk), "title": u.title}
        for u in Unit.objects.order_by("title")[:300]]})


@documented_methods(
    get={"operation_id": "staff_source_documents_list", "description": "List source documents and their rights status for permitted staff.", "request": None, "responses": {200: schema_serializer("StaffSourceDocumentList", {"items": serializers.ListField(child=serializers.JSONField())})}},
    post={"operation_id": "staff_source_document_create", "description": "Create a source-document record with its unit, source type, and reference metadata.", "request": DocumentCreateSerializer, "responses": {201: schema_serializer("StaffSourceDocumentCreated", {"id": serializers.UUIDField(), "rights_status": serializers.CharField()})}},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def documents(request):
    refused = _guard(request, "resources.view_sourcedocument" if request.method == "GET" else "resources.add_sourcedocument")
    if refused is not None:
        return refused
    if request.method == "GET":
        result = SourceDocument.objects.select_related("unit").order_by("title")[:100]
        return Response({"items": [{
            "id": str(d.pk), "title": d.title,
            "unit_id": str(d.unit_id) if d.unit_id else None,
            "unit": d.unit.title if d.unit else "Unassigned",
            "source_kind": d.source_kind, "rights_status": d.rights_status,
            "source_url": d.source_url,
        } for d in result]})
    serializer = DocumentCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    document = SourceDocument(**serializer.validated_data)
    try:
        document.full_clean()
        document.save()
    except ValidationError as exc:
        return _invalid(exc)
    return Response({"id": str(document.pk), "rights_status": document.rights_status}, status=201)


@documented(operation_id="staff_source_document_rights_update", description="Record a staff rights decision for a source document.", request=RightsDecisionSerializer, responses={200: schema_serializer("StaffSourceDocumentRightsResult", {"id": serializers.UUIDField(), "rights_status": serializers.CharField()})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def document_rights(request, document_id):
    refused = _guard(request, "staff_workspace.review_source_rights", "resources.change_sourcedocument")
    if refused is not None:
        return refused
    serializer = RightsDecisionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        document = decide_rights(document_id=document_id, actor=request.user, **serializer.validated_data)
    except SourceDocument.DoesNotExist:
        return Response({"code": "not_found"}, status=404)
    except StaffConflict as exc:
        return _conflict(exc)
    except ValidationError as exc:
        return _invalid(exc)
    return Response({"id": str(document.pk), "rights_status": document.rights_status})


@documented_methods(
    get={"operation_id": "staff_source_references_list", "description": "List source references available to authorized staff.", "request": None, "responses": {200: schema_serializer("StaffSourceReferenceList", {"items": serializers.ListField(child=serializers.JSONField())})}},
    post={"operation_id": "staff_source_reference_create", "description": "Create a page or section reference for an existing source document.", "request": ReferenceCreateSerializer, "responses": {201: schema_serializer("StaffSourceReferenceCreated", {"id": serializers.UUIDField()})}},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def references(request):
    refused = _guard(request, "resources.view_sourcereference" if request.method == "GET" else "resources.add_sourcereference")
    if refused is not None:
        return refused
    if request.method == "GET":
        data = SourceReference.objects.select_related("document").order_by("document__title", "page_label")[:200]
        return Response({"items": [{"id": str(r.pk), "document_id": str(r.document_id),
             "document": r.document.title, "page": r.page_label, "section": r.section_label} for r in data]})
    serializer = ReferenceCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    reference = SourceReference(**serializer.validated_data)
    try:
        reference.full_clean()
        reference.save()
    except ValidationError as exc:
        return _invalid(exc)
    return Response({"id": str(reference.pk)}, status=201)


@documented(operation_id="staff_source_topics_list", description="List topics available for source excerpts, including their unit identifiers.", request=None, responses={200: schema_serializer("StaffSourceTopicList", {"items": schema_serializer("StaffSourceTopic", {"id": serializers.UUIDField(), "title": serializers.CharField(), "unit_id": serializers.UUIDField()}, many=True)})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def topics(request):
    refused = _guard(request, "study_tutor.view_sourceexcerpt")
    if refused is not None:
        return refused
    qs = Topic.objects.select_related("unit")
    return Response({"items": [{"id": str(t.pk), "title": t.title,
        "unit_id": str(t.unit_id)} for t in qs.order_by("unit__title", "position", "title")[:300]]})


@documented_methods(
    get={"operation_id": "staff_sources_excerpts_list", "description": "List source excerpts and their approval state for permitted staff.", "request": None, "responses": {200: schema_serializer("StaffSourceExcerptList", {"items": serializers.ListField(child=serializers.JSONField())})}},
    post={"operation_id": "staff_sources_excerpts_create", "description": "Create a source excerpt linked to a verified source reference and topic.", "request": ExcerptCreateSerializer, "responses": {201: schema_serializer("StaffSourceExcerptCreated", {"id": serializers.UUIDField(), "state": serializers.CharField()})}},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def excerpts(request):
    refused = _guard(request, "study_tutor.view_sourceexcerpt" if request.method == "GET" else "study_tutor.add_sourceexcerpt")
    if refused is not None:
        return refused
    if request.method == "GET":
        qs = SourceExcerpt.objects.select_related("topic", "reference__document")
        state = request.query_params.get("state")
        if state in SourceExcerpt.State.values:
            qs = qs.filter(state=state)
        return Response({"items": [_source_payload(x) for x in qs.order_by("-created_at")[:100]]})
    serializer = ExcerptCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    obj = SourceExcerpt(**serializer.validated_data)
    try:
        obj.save()  # Model's full_clean checks reference document matches topic unit.
    except ValidationError as exc:
        return _invalid(exc)
    return Response({"id": str(obj.pk), "state": obj.state}, status=201)


@documented_methods(
    get={"operation_id": "staff_source_excerpt_detail", "description": "Retrieve one source excerpt with its linked document and rights status.", "request": None, "responses": {200: schema_serializer("StaffSourceExcerptDetail", {"id": serializers.UUIDField(), "state": serializers.CharField(), "topic_id": serializers.UUIDField(), "topic": serializers.CharField(), "reference_id": serializers.UUIDField(), "document_id": serializers.UUIDField(), "document": serializers.CharField(), "rights_status": serializers.CharField(), "text": serializers.CharField(), "approved_by": serializers.UUIDField(allow_null=True)})}},
    post={"operation_id": "staff_source_excerpt_update", "description": "Update the text of a draft source excerpt without changing its linked topic or reference.", "request": ExcerptCreateSerializer, "responses": {200: schema_serializer("StaffSourceExcerptUpdated", {"id": serializers.UUIDField(), "state": serializers.CharField()})}},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def excerpt_detail(request, excerpt_id):
    refused = _guard(request, "study_tutor.view_sourceexcerpt" if request.method == "GET" else "study_tutor.change_sourceexcerpt")
    if refused is not None:
        return refused
    if request.method == "GET":
        obj = get_object_or_404(SourceExcerpt.objects.select_related("topic", "reference__document"), pk=excerpt_id)
        return Response(_source_payload(obj))
    # Only draft text may be edited; topic/reference changes require a new excerpt.
    serializer = ExcerptCreateSerializer(data={
        "reference_id": request.data.get("reference_id"),
        "topic_id": request.data.get("topic_id"),
        "text": request.data.get("text"),
    })
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        obj = get_object_or_404(SourceExcerpt.objects.select_for_update(), pk=excerpt_id)
        if obj.state != SourceExcerpt.State.DRAFT:
            return _conflict("Only draft excerpts can be edited")
        if (obj.reference_id != serializer.validated_data["reference"].pk
                or obj.topic_id != serializer.validated_data["topic"].pk):
            return _conflict("To change topic/reference, create a new excerpt")
        obj.text = serializer.validated_data["text"]
        try:
            obj.save(update_fields=["text"])
        except ValidationError as exc:
            return _invalid(exc)
    return Response({"id": str(obj.pk), "state": obj.state})


@documented(operation_id="staff_source_excerpt_action", description="Approve or withdraw a source excerpt through the existing staff authorization service.", request=ActionSerializer, responses={200: schema_serializer("StaffSourceExcerptActionResult", {"id": serializers.UUIDField(), "state": serializers.CharField()})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def excerpt_action(request, excerpt_id):
    refused = _guard(request, "study_tutor.approve_tutor_content")
    if refused is not None:
        return refused
    action = _action(request, ("approve", "withdraw"))
    if action is None:
        return _invalid("Unsupported action")
    service = approve_excerpt if action == "approve" else withdraw_excerpt
    try:
        obj = service(excerpt_id=excerpt_id, actor=request.user)
    except SourceExcerpt.DoesNotExist:
        return Response({"code": "not_found"}, status=404)
    except (TutorConflict, ValidationError) as exc:
        return _conflict(exc)
    return Response({"id": str(obj.pk), "state": obj.state})


@documented(operation_id="staff_tutor_list", description="List staff-visible tutor explanations filtered by their optional workflow state.", request=None, responses={200: schema_serializer("StaffTutorExplanationList", {"items": serializers.ListField(child=serializers.JSONField())})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tutor_list(request):
    refused = _guard(request, "study_tutor.view_tutorexplanation")
    if refused is not None:
        return refused
    qs = TutorExplanation.objects.select_related("revision__question__topic").prefetch_related("citations__reference__document")
    state = request.query_params.get("state")
    if state in TutorExplanation.State.values:
        qs = qs.filter(state=state)
    return Response({"items": [_tutor_payload(x) for x in qs[:80]]})


@documented(operation_id="staff_tutor_generate", description="Generate a private tutor explanation draft for a question revision; publication remains a separate reviewed action.", request=schema_serializer("StaffTutorGenerateRequest", {"revision_id": serializers.UUIDField()}), responses={200: schema_serializer("StaffTutorDraftGenerated", {"id": serializers.UUIDField(), "state": serializers.CharField(), "version": serializers.IntegerField()}), 201: schema_serializer("StaffTutorDraftCreated", {"id": serializers.UUIDField(), "state": serializers.CharField(), "version": serializers.IntegerField()})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def tutor_generate(request):
    refused = _guard(request, "study_tutor.approve_tutor_content")
    if refused is not None:
        return refused
    if not getattr(settings, "NICAT_AI_TUTOR_GENERATION_ENABLED", False):
        return Response({"code": "disabled"}, status=404)
    from uuid import UUID
    try:
        revision_id = UUID(str(request.data.get("revision_id")))
    except (TypeError, ValueError, AttributeError):
        return _invalid("Provide a valid revision UUID")
    try:
        obj, created = make_draft(revision_id=revision_id, actor=request.user)
    except QuestionRevision.DoesNotExist:
        return Response({"code": "not_found"}, status=404)
    except TutorConflict as exc:
        return _conflict(exc)
    except TutorProviderError:
        return Response({"code": "ai_unavailable", "message": "Tutor draft provider unavailable"}, status=503)
    return Response({"id": str(obj.pk), "state": obj.state, "version": obj.version}, status=201 if created else 200)


@documented_methods(
    get={"operation_id": "staff_tutor_detail", "description": "Retrieve one tutor explanation draft or published explanation with its citations.", "request": None, "responses": {200: schema_serializer("StaffTutorExplanationDetail", {"id": serializers.UUIDField(), "state": serializers.CharField(), "version": serializers.IntegerField(), "revision_id": serializers.UUIDField(), "question": serializers.CharField(), "topic": serializers.CharField(), "explanation": serializers.CharField(), "common_mistake": serializers.CharField(), "practice_tip": serializers.CharField(), "model_name": serializers.CharField(), "citations": serializers.ListField(child=serializers.JSONField())})}},
    post={"operation_id": "staff_tutor_detail_update", "description": "Edit the text fields of a tutor explanation while it remains a draft.", "request": TutorDraftEditSerializer, "responses": {200: schema_serializer("StaffTutorExplanationUpdated", {"id": serializers.UUIDField(), "state": serializers.CharField()})}},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def tutor_detail(request, explanation_id):
    refused = _guard(request, "study_tutor.view_tutorexplanation" if request.method == "GET" else "study_tutor.approve_tutor_content")
    if refused is not None:
        return refused
    if request.method == "GET":
        obj = get_object_or_404(TutorExplanation.objects.select_related("revision__question__topic").prefetch_related("citations__reference__document"), pk=explanation_id)
        return Response(_tutor_payload(obj))
    serializer = TutorDraftEditSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        obj = get_object_or_404(TutorExplanation.objects.select_for_update(), pk=explanation_id)
        if obj.state != TutorExplanation.State.DRAFT:
            return _conflict("Only Tutor drafts can be edited")
        for key, val in serializer.validated_data.items():
            setattr(obj, key, val)
        try:
            obj.save(update_fields=["explanation", "common_mistake", "practice_tip"])
        except ValidationError as exc:
            return _invalid(exc)
    return Response({"id": str(obj.pk), "state": obj.state})


@documented(operation_id="staff_tutor_action", description="Publish or withdraw a tutor explanation using the existing academic-review service.", request=ActionSerializer, responses={200: schema_serializer("StaffTutorActionResult", {"id": serializers.UUIDField(), "state": serializers.CharField()})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def tutor_action(request, explanation_id):
    refused = _guard(request, "study_tutor.approve_tutor_content")
    if refused is not None:
        return refused
    action = _action(request, ("publish", "withdraw"))
    if action is None:
        return _invalid("Unsupported action")
    service = publish_explanation if action == "publish" else withdraw_explanation
    if action == "publish":
        # Mock drafts must not accidentally be exposed to a real student account.
        draft = get_object_or_404(TutorExplanation, pk=explanation_id)
        if any("MOCK TEST DATA" in getattr(draft, key).upper() for key in ("explanation", "common_mistake", "practice_tip")):
            if not (settings.DEBUG and getattr(settings, "NICAT_STAFF_ALLOW_MOCK_PUBLICATION_FOR_TESTS", False)):
                return _conflict("Replace mock text with reviewed academic content before publication")
    try:
        obj = service(explanation_id=explanation_id, actor=request.user)
    except TutorExplanation.DoesNotExist:
        return Response({"code": "not_found"}, status=404)
    except (TutorConflict, ValidationError) as exc:
        return _conflict(exc)
    return Response({"id": str(obj.pk), "state": obj.state})


@documented(operation_id="staff_contributions_list", description="List staff-visible student contributions with their review state and rights status.", request=None, responses={200: schema_serializer("StaffContributionList", {"items": serializers.ListField(child=serializers.JSONField())})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def contribution_list(request):
    refused = _guard(request, "contributions.view_contribution")
    if refused is not None:
        return refused
    qs = Contribution.objects.select_related("unit").order_by("-created_at")
    state = request.query_params.get("state")
    if state in Contribution.State.values:
        qs = qs.filter(state=state)
    return Response({"items": [{"id": str(c.pk), "title": c.title, "unit": c.unit.title,
        "state": c.state, "possible_duplicate": c.possible_duplicate,
        "rights_cleared": bool(c.rights_reviewed_by_id),
        "created_at": c.created_at.isoformat()} for c in qs[:100]]})


@documented_methods(
    get={"operation_id": "staff_contribution_detail", "description": "Retrieve a contribution and its staff review notes and decision history.", "request": None, "responses": {200: schema_serializer("StaffContributionDetail", {"id": serializers.UUIDField(), "state": serializers.CharField(), "title": serializers.CharField(), "unit": serializers.CharField(), "student_id": serializers.UUIDField(), "body": serializers.CharField(), "author_declaration": serializers.BooleanField(), "allow_display": serializers.BooleanField(), "allow_ai_use": serializers.BooleanField(), "possible_duplicate": serializers.BooleanField(), "rights_review_note": serializers.CharField(), "academic_review_note": serializers.CharField(), "rights_reviewed_by": serializers.UUIDField(allow_null=True), "academic_reviewed_by": serializers.UUIDField(allow_null=True), "decisions": serializers.ListField(child=serializers.JSONField())})}},
    post={"operation_id": "staff_contribution_review_note_update", "description": "Save only a rights-review or academic-review rationale on a contribution.", "request": schema_serializer("StaffContributionReviewNoteRequest", {"field": serializers.ChoiceField(choices=("rights_review_note", "academic_review_note")), "note": serializers.CharField(min_length=15, max_length=4000)}), "responses": {200: schema_serializer("StaffContributionReviewNoteResult", {"id": serializers.UUIDField(), "saved": serializers.CharField()})}},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def contribution_detail(request, contribution_id):
    if request.method == "GET":
        refused = _guard(request, "contributions.view_contribution")
        if refused is not None:
            return refused
        obj = get_object_or_404(Contribution.objects.select_related("unit").prefetch_related("decisions"), pk=contribution_id)
        return Response(_contrib_payload(obj))
    field = request.data.get("field")
    if field not in ("rights_review_note", "academic_review_note"):
        return _invalid("Only a review rationale may be saved")
    perm = "contributions.review_contribution_rights" if field == "rights_review_note" else "contributions.review_contribution_content"
    refused = _guard(request, perm, "contributions.change_contribution")
    if refused is not None:
        return refused
    serializer = NoteSerializer(data={"note": request.data.get("note")})
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        obj = get_object_or_404(Contribution.objects.select_for_update(), pk=contribution_id)
        if field == "rights_review_note" and (obj.state != Contribution.State.PENDING or obj.rights_reviewed_by_id):
            return _conflict("Rights review is already completed or submission is closed")
        if field == "academic_review_note" and obj.state not in (Contribution.State.PENDING, Contribution.State.RIGHTS_HOLD):
            return _conflict("Academic review is already closed")
        setattr(obj, field, serializer.validated_data["note"])
        obj.save(update_fields=[field, "updated_at"])
    return Response({"id": str(obj.pk), "saved": field})


@documented(operation_id="staff_contribution_action", description="Apply an authorized rights or academic-review action to a student contribution.", request=ActionSerializer, responses={200: schema_serializer("StaffContributionActionResult", {"id": serializers.UUIDField(), "state": serializers.CharField()})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def contribution_action(request, contribution_id):
    allowed = {
        "clear_rights": (clear_rights, "contributions.review_contribution_rights"),
        "hold_rights": (hold_rights, "contributions.review_contribution_rights"),
        "approve": (approve_academic, "contributions.review_contribution_content"),
        "reject": (reject, "contributions.review_contribution_content"),
        "withdraw": (withdraw, "contributions.review_contribution_content"),
    }
    action = _action(request, allowed)
    if action is None:
        return _invalid("Unsupported action")
    service, perm = allowed[action]
    refused = _guard(request, perm)
    if refused is not None:
        return refused
    try:
        obj = service(contribution_id=contribution_id, actor=request.user)
    except Contribution.DoesNotExist:
        return Response({"code": "not_found"}, status=404)
    except (ContributionConflict, ValidationError) as exc:
        return _conflict(exc)
    return Response({"id": str(obj.pk), "state": obj.state})


@documented(operation_id="staff_followups_list", description="List tutor follow-up questions awaiting or completing academic review.", request=None, responses={200: schema_serializer("StaffFollowUpList", {"items": serializers.ListField(child=serializers.JSONField())})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def followup_list(request):
    refused = _guard(request, "study_coach.view_tutorfollowup")
    if refused is not None:
        return refused
    qs = TutorFollowUp.objects.order_by("-created_at")
    state = request.query_params.get("state")
    if state in TutorFollowUp.State.values:
        qs = qs.filter(state=state)
    return Response({"items": [{"id": str(f.pk), "question": f.question,
        "state": f.state, "created_at": f.created_at.isoformat()} for f in qs[:100]]})


@documented_methods(
    get={"operation_id": "staff_followup_detail", "description": "Retrieve a tutor follow-up draft with its citations and publication fields.", "request": None, "responses": {200: schema_serializer("StaffFollowUpDetail", {"id": serializers.UUIDField(), "state": serializers.CharField(), "question": serializers.CharField(), "student_id": serializers.UUIDField(), "draft_answer": serializers.CharField(), "published_answer": serializers.CharField(), "citations": serializers.ListField(child=serializers.JSONField())})}},
    post={"operation_id": "staff_followup_detail_update", "description": "Edit the answer text of a tutor follow-up while it remains a draft.", "request": FollowupAnswerSerializer, "responses": {200: schema_serializer("StaffFollowUpUpdated", {"id": serializers.UUIDField(), "state": serializers.CharField()})}},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def followup_detail(request, followup_id):
    refused = _guard(request, "study_coach.view_tutorfollowup" if request.method == "GET" else "study_tutor.approve_tutor_content")
    if refused is not None:
        return refused
    if request.method == "GET":
        obj = get_object_or_404(TutorFollowUp.objects.prefetch_related("citations__reference__document"), pk=followup_id)
        return Response(_followup_payload(obj))
    serializer = FollowupAnswerSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        obj = get_object_or_404(TutorFollowUp.objects.select_for_update(), pk=followup_id)
        if obj.state != TutorFollowUp.State.DRAFT:
            return _conflict("Only pending follow-up drafts can be edited")
        obj.draft_answer = serializer.validated_data["draft_answer"]
        obj.save(update_fields=["draft_answer"])
    return Response({"id": str(obj.pk), "state": obj.state})


@documented(operation_id="staff_followup_action", description="Publish, reject, or withdraw a tutor follow-up using the existing academic-review service.", request=ActionSerializer, responses={200: schema_serializer("StaffFollowUpActionResult", {"id": serializers.UUIDField(), "state": serializers.CharField()})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def followup_action(request, followup_id):
    refused = _guard(request, "study_tutor.approve_tutor_content")
    if refused is not None:
        return refused
    allowed = {"publish": publish_followup, "reject": reject_followup, "withdraw": withdraw_followup}
    action = _action(request, allowed)
    if action is None:
        return _invalid("Unsupported action")
    try:
        obj = allowed[action](followup_id=followup_id, actor=request.user)
    except TutorFollowUp.DoesNotExist:
        return Response({"code": "not_found"}, status=404)
    except (CoachConflict, ValidationError) as exc:
        return _conflict(exc)
    return Response({"id": str(obj.pk), "state": obj.state})
