"""Staff-only generation controls; no student access or public answer leakage."""
import hashlib

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.academics.models import Topic
from apps.common.openapi import documented, documented_methods, schema_serializer
from apps.document_intake.models import DocumentSubmission

from .models import ExternalSourceAuthorization, GeneratedQuestionCandidate, QuestionGenerationJob
from .services import (
    GenerationConflict,
    authorize_external,
    edit_candidate,
    import_candidate,
    paper_comparison,
    pending_uploads,
    queue_job,
    require_staff,
    review_candidate,
    review_version,
    valid_source,
)


def gate():
    if not getattr(settings, 'NICAT_QUESTION_GENERATION_ENABLED', False):
        return Response({'code':'disabled'}, status=404)
    return None


def staff_reader(user):
    if not user.is_authenticated or not user.is_active or not user.is_staff:
        raise PermissionDenied('Staff only')
    if not (
        user.has_perm("question_generation.request_question_generation")
        or user.has_perm("question_generation.review_question_candidate")
    ):
        raise PermissionDenied("Question-generation reviewer permission required")


@documented(description="List pending generated-question candidates for the authorized reviewer, with minimal source and review metadata.", request=None, responses={200: schema_serializer("QuestionGenerationInbox", {
    "items": serializers.ListField(child=serializers.JSONField()), "total": serializers.IntegerField(),
    "issues": serializers.ListField(child=serializers.JSONField()), "page": serializers.IntegerField(),
    "pages": serializers.IntegerField(), "scanning": serializers.IntegerField(),
    "preparing": serializers.IntegerField(), "recent": serializers.ListField(child=serializers.JSONField()),
    "failed_uploads": serializers.ListField(child=serializers.JSONField()),
})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def inbox(request, page=1):
    off = gate()
    if off is not None:
        return off
    if not settings.NICAT_DOCUMENT_INTAKE_ENABLED:
        return Response({"code": "disabled"}, status=404)
    reviewer_access = request.user.has_perm("question_generation.review_question_candidate")
    if reviewer_access:
        require_staff(request.user, "question_generation.review_question_candidate")
    else:
        for permission in (
            "question_generation.import_question_candidate",
            "questions.add_question",
            "questions.add_questionrevision",
            "questions.change_questionrevision",
        ):
            require_staff(request.user, permission)
    drafts = pending_uploads(request.user)
    if not reviewer_access:
        # A publisher sees only approved candidates that are ready for import.
        drafts = drafts.filter(
            state=GeneratedQuestionCandidate.State.APPROVED,
            job__document__state=DocumentSubmission.State.APPROVED,
            job__document__ai_consent_provider="",
        )
    drafts = drafts.select_related("job__document__unit")
    items = []
    # When the last card on a page is decided, return the preceding page.
    batch = Paginator(drafts, 20).get_page(page)
    by_unit = {}
    for topic in Topic.objects.filter(unit_id__in={c.job.document.unit_id for c in batch}).select_related("parent"):
        label = f"{topic.parent.title} / {topic.title}" if topic.parent_id else topic.title
        by_unit.setdefault(topic.unit_id, []).append({"id": str(topic.pk), "title": label})
    for c in batch:
        doc = c.job.document
        items.append({
            **serialize_candidate(c), "document": doc.title, "unit": doc.unit.title if doc.unit_id else "",
            "owner": doc.author_or_owner, "permission": doc.rights_evidence,
            "material": doc.get_document_type_display(), "provider": c.job.provider,
            "paper": paper_comparison(c), "topics": by_unit.get(doc.unit_id, []),
            "rights_basis": doc.get_rights_basis_display(), "review_version": review_version(c),
            "requires_import": not bool(doc.ai_consent_provider),
        })
    uploads = DocumentSubmission.objects.exclude(student=request.user)
    issues = QuestionGenerationJob.objects.filter(
        document__in=uploads,
        document__state__in=(DocumentSubmission.State.QUESTIONS, DocumentSubmission.State.APPROVED),
        state__in=["failed", "blocked"],
    ).values("id", "document__title", "failure_code")[:10]
    scanning = uploads.filter(
        state=DocumentSubmission.State.PENDING_SCAN,
    ).count()
    failed_uploads = uploads.filter(
        state=DocumentSubmission.State.PROCESSING_ERROR,
    ).values("id", "title", "scan_state", "extraction_state")[:10]
    preparing = QuestionGenerationJob.objects.filter(
        document__in=uploads,
        document__state__in=(DocumentSubmission.State.QUESTIONS, DocumentSubmission.State.APPROVED),
        state__in=["queued", "running"],
    ).count()
    recent = GeneratedQuestionCandidate.objects.filter(
        reviewed_by=request.user, job__document__in=uploads,
        job__document__state__in=(DocumentSubmission.State.QUESTIONS, DocumentSubmission.State.APPROVED),
        state__in=["imported", "rejected"],
    ).order_by("-reviewed_at").values("id", "prompt", "state", "job__document__title")[:8]
    return Response({"items": items, "total": batch.paginator.count, "issues": list(issues),
                     "page": batch.number, "pages": batch.paginator.num_pages,
                     "scanning": scanning, "preparing": preparing, "recent": list(recent),
                     "failed_uploads": list(failed_uploads)})


def serialize_candidate(c):
    return dict(id=str(c.pk), position=c.position, kind=c.kind, prompt=c.prompt,
                options=c.options, correct_index=c.correct_index, explanation=c.explanation,
                rubric=c.rubric, evidence_quote=c.evidence_quote,
                validation_errors=c.validation_errors, state=c.state,
                review_note=c.review_note,
                bank_revision_id=str(c.bank_revision_id) if c.bank_revision_id else None)


def serialize_job(job, include_candidates=False):
    result = dict(id=str(job.pk), document=str(job.document_id),
                  document_title=job.document.title, topic=job.topic.title,
                  count=job.count, kind=job.kind, difficulty=job.difficulty,
                  provider=job.provider, model_name=job.model_name,
                  state=job.state, failure_code=job.failure_code,
                  created_at=job.created_at.isoformat())
    if include_candidates:
        result['candidates'] = [serialize_candidate(c) for c in job.candidates.all()]
    return result


class JobSerializer(serializers.Serializer):
    document_id = serializers.UUIDField()
    topic_id = serializers.UUIDField()
    count = serializers.IntegerField(min_value=1, max_value=5)
    kind = serializers.ChoiceField(choices=QuestionGenerationJob.Kind.choices)
    difficulty = serializers.ChoiceField(choices=['easy','medium','hard','mixed'])


class ActionSerializer(serializers.Serializer):
    topic_id = serializers.UUIDField(required=False)
    review_confirmed = serializers.BooleanField(required=False, default=False)
    review_version = serializers.CharField(required=False, max_length=64)
    action = serializers.ChoiceField(choices=['approve','reject','import'])
    confirmed_excerpt = serializers.CharField(required=False, min_length=15, max_length=650)
    note = serializers.CharField(required=False, max_length=2500, allow_blank=True)


class EditSerializer(serializers.Serializer):
    prompt = serializers.CharField(min_length=15, max_length=1600)
    kind = serializers.ChoiceField(choices=['mcq','short','essay'])
    options = serializers.ListField(child=serializers.CharField(max_length=350), required=True)
    correct_index = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=3)
    explanation = serializers.CharField(min_length=20, max_length=4000)
    rubric = serializers.ListField(child=serializers.DictField(), required=True)
    evidence_quote = serializers.CharField(min_length=15, max_length=650)
    note = serializers.CharField(required=False, default="", allow_blank=True, max_length=2500)


class RemoteReviewSerializer(serializers.Serializer):
    document_id = serializers.UUIDField()
    rationale = serializers.CharField(min_length=40, max_length=2500)
    revoke = serializers.BooleanField(default=False)


@documented(operation_id="question_generation_sources_list", description="List clean, approved, rights-cleared documents and topics eligible for question generation.", request=None, responses={200: schema_serializer("QuestionGenerationSources", {
    "items": schema_serializer("QuestionGenerationSource", {"id": serializers.UUIDField(), "title": serializers.CharField(), "unit": serializers.CharField(), "unit_id": serializers.UUIDField(), "programme": serializers.CharField(), "external_authorized": serializers.BooleanField()}, many=True),
    "topics": schema_serializer("QuestionGenerationSourceTopic", {"id": serializers.UUIDField(), "unit_id": serializers.UUIDField(), "title": serializers.CharField()}, many=True),
    "provider": serializers.CharField(),
})})
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def sources(request):
    off = gate()
    if off is not None:
        return off
    require_staff(request.user, 'question_generation.request_question_generation')
    docs = DocumentSubmission.objects.filter(
        state=DocumentSubmission.State.APPROVED,
        scan_state=DocumentSubmission.ScanState.CLEAN,
        extraction_state=DocumentSubmission.ExtractionState.DONE,
        permit_question_generation=True,
    ).select_related('programme','unit').order_by('-created_at')[:150]
    items = [dict(id=str(d.pk), title=d.title, unit=d.unit.title,
                  unit_id=str(d.unit_id), programme=d.programme.name,
                  external_authorized=hasattr(d,'external_question_ai_authorization') and
                      d.external_question_ai_authorization.revoked_at is None and
                      d.external_question_ai_authorization.approved_source_hash == d.sha256 and
                      d.external_question_ai_authorization.approved_extracted_sha256 == hashlib.sha256(d.extracted_text.encode('utf-8')).hexdigest() and
                      d.external_question_ai_authorization.provider == getattr(settings,'NICAT_QUESTION_AI_PROVIDER','mock'))
             for d in docs if valid_source(d)]
    topic_ids = {d['unit_id'] for d in items}
    topics = [dict(id=str(t.pk), unit_id=str(t.unit_id), title=t.title)
              for t in Topic.objects.filter(unit_id__in=topic_ids).order_by('title')[:400]]
    return Response(dict(items=items, topics=topics,
                         provider=getattr(settings,'NICAT_QUESTION_AI_PROVIDER','mock')))


@documented_methods(
    get={"operation_id": "question_generation_jobs_list", "description": "List generation jobs visible to the authenticated reviewer without exposing candidate content in the collection.", "request": None, "responses": {200: schema_serializer("QuestionGenerationJobList", {"items": schema_serializer("QuestionGenerationJob", {
    "id": serializers.UUIDField(), "document": serializers.UUIDField(),
    "document_title": serializers.CharField(), "topic": serializers.CharField(),
    "count": serializers.IntegerField(), "kind": serializers.CharField(),
    "difficulty": serializers.CharField(), "provider": serializers.CharField(),
    "model_name": serializers.CharField(), "state": serializers.CharField(),
    "failure_code": serializers.CharField(allow_null=True), "created_at": serializers.DateTimeField(),
}, many=True)})}},
    post={"operation_id": "question_generation_job_create", "description": "Queue a question-generation job for an eligible source document and topic.", "request": JobSerializer, "responses": {201: schema_serializer("QuestionGenerationJob", {
    "id": serializers.UUIDField(), "document": serializers.UUIDField(),
    "document_title": serializers.CharField(), "topic": serializers.CharField(),
    "count": serializers.IntegerField(), "kind": serializers.CharField(),
    "difficulty": serializers.CharField(), "provider": serializers.CharField(),
    "model_name": serializers.CharField(), "state": serializers.CharField(),
    "failure_code": serializers.CharField(allow_null=True), "created_at": serializers.DateTimeField(),
})}},
)
@api_view(['GET','POST'])
@permission_classes([IsAuthenticated])
def jobs(request):
    off = gate()
    if off is not None:
        return off
    if request.method == 'GET':
        staff_reader(request.user)
        result = QuestionGenerationJob.objects.filter(document__ai_consent_provider='').select_related('document','topic').order_by('-created_at')[:50]
        return Response({'items':[serialize_job(j) for j in result]})
    require_staff(request.user,'question_generation.request_question_generation')
    ser=JobSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    try:
        job=queue_job(actor=request.user,**ser.validated_data)
    except (DocumentSubmission.DoesNotExist,Topic.DoesNotExist):
        return Response({'code':'not_found'},status=404)
    except GenerationConflict as e:
        return Response({'code':'conflict','message':str(e)},status=409)
    return Response(serialize_job(job),status=201)


@documented(operation_id="question_generation_job_detail", description="Retrieve one generation job and its candidates when the reviewer has the required access.", request=None, responses={200: schema_serializer("QuestionGenerationJobDetail", {
    "id": serializers.UUIDField(), "document": serializers.UUIDField(), "document_title": serializers.CharField(),
    "topic": serializers.CharField(), "count": serializers.IntegerField(), "kind": serializers.CharField(),
    "difficulty": serializers.CharField(), "provider": serializers.CharField(), "model_name": serializers.CharField(),
    "state": serializers.CharField(), "failure_code": serializers.CharField(allow_null=True),
    "created_at": serializers.DateTimeField(), "candidates": schema_serializer("GeneratedQuestionCandidate", {
    "id": serializers.UUIDField(), "position": serializers.IntegerField(),
    "kind": serializers.CharField(), "prompt": serializers.CharField(),
    "options": serializers.JSONField(), "correct_index": serializers.IntegerField(allow_null=True),
    "explanation": serializers.CharField(), "rubric": serializers.JSONField(),
    "evidence_quote": serializers.CharField(), "validation_errors": serializers.JSONField(),
    "state": serializers.CharField(), "review_note": serializers.CharField(),
    "bank_revision_id": serializers.UUIDField(allow_null=True),
}, many=True),
})})
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def job_detail(request, job_id):
    off=gate()
    if off is not None:
        return off
    staff_reader(request.user)
    job=get_object_or_404(QuestionGenerationJob.objects.select_related('document','topic').prefetch_related('candidates'),pk=job_id)
    if job.document.ai_consent_provider:
        require_staff(request.user, "question_generation.review_question_candidate")
        if job.document.state != DocumentSubmission.State.QUESTIONS or job.document.student_id == request.user.pk:
            return Response({"code": "not_found"}, status=404)
    return Response(serialize_job(job,include_candidates=True))


@documented(operation_id="question_generation_candidate_edit", description="Edit a generated question candidate with a review note and supporting evidence.", request=EditSerializer, responses={200: schema_serializer("GeneratedQuestionCandidate", {
    "id": serializers.UUIDField(), "position": serializers.IntegerField(),
    "kind": serializers.CharField(), "prompt": serializers.CharField(),
    "options": serializers.JSONField(), "correct_index": serializers.IntegerField(allow_null=True),
    "explanation": serializers.CharField(), "rubric": serializers.JSONField(),
    "evidence_quote": serializers.CharField(), "validation_errors": serializers.JSONField(),
    "state": serializers.CharField(), "review_note": serializers.CharField(),
    "bank_revision_id": serializers.UUIDField(allow_null=True),
})})
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def candidate_edit(request, candidate_id):
    off=gate()
    if off is not None:
        return off
    require_staff(request.user,'question_generation.review_question_candidate')
    ser=EditSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    values=ser.validated_data.copy()
    note=values.pop('note')
    try:
        result=edit_candidate(candidate_id=candidate_id,actor=request.user,values=values,note=note)
    except GeneratedQuestionCandidate.DoesNotExist:
        return Response({'code':'not_found'},status=404)
    except GenerationConflict as e:
        return Response({'code':'conflict','message':str(e)},status=409)
    return Response(serialize_candidate(result))


@documented(operation_id="question_generation_candidate_action", description="Approve, reject, or import a generated question candidate under the reviewer's permissions.", request=ActionSerializer, responses={200: schema_serializer("QuestionGenerationCandidateActionResult", {
    "id": serializers.UUIDField(required=False), "position": serializers.IntegerField(required=False),
    "kind": serializers.CharField(required=False), "prompt": serializers.CharField(required=False),
    "options": serializers.JSONField(required=False), "correct_index": serializers.IntegerField(required=False, allow_null=True),
    "explanation": serializers.CharField(required=False), "rubric": serializers.JSONField(required=False),
    "evidence_quote": serializers.CharField(required=False), "validation_errors": serializers.JSONField(required=False),
    "state": serializers.CharField(required=False), "review_note": serializers.CharField(required=False),
    "bank_revision_id": serializers.UUIDField(required=False), "status": serializers.CharField(required=False),
})})
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def candidate_action(request, candidate_id):
    off=gate()
    if off is not None:
        return off
    ser=ActionSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    action=ser.validated_data['action']
    try:
        if action=='import':
            result=import_candidate(candidate_id=candidate_id,actor=request.user)
            return Response({'bank_revision_id':str(result.pk),'status':'published'})
        result=review_candidate(candidate_id=candidate_id,actor=request.user,
                                action=action, note=ser.validated_data.get("note", ""),
                                topic_id=ser.validated_data.get("topic_id"),
                                review_confirmed=ser.validated_data["review_confirmed"],
                                version=ser.validated_data.get("review_version", ""),
                                confirmed_excerpt=ser.validated_data.get("confirmed_excerpt", ""))
    except GeneratedQuestionCandidate.DoesNotExist:
        return Response({'code':'not_found'},status=404)
    except GenerationConflict as e:
        return Response({'code':'conflict','message':str(e)},status=409)
    return Response(serialize_candidate(result))


@documented_methods(
    get={"operation_id": "question_generation_external_authorizations_list", "description": "List eligible source documents and active external-AI authorizations using minimal metadata for rights-only reviewers.", "request": None, "responses": {200: schema_serializer("ExternalQuestionAIAuthList", {
        "provider": serializers.CharField(),
        "items": schema_serializer("ExternalQuestionAIAuthItem", {"id": serializers.UUIDField(), "title": serializers.CharField(), "programme": serializers.CharField(), "unit": serializers.CharField(), "external_authorized": serializers.BooleanField(), "can_authorize": serializers.BooleanField(), "can_revoke": serializers.BooleanField()}, many=True),
    })}},
    post={"operation_id": "question_generation_external_authorization_update", "description": "Authorize or revoke external AI processing for an eligible source document.", "request": RemoteReviewSerializer, "responses": {200: schema_serializer("ExternalQuestionAIAuthResult", {"authorized": serializers.BooleanField()})}},
)
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def external_authorization(request):
    off=gate()
    if off is not None:
        return off
    require_staff(request.user,'question_generation.approve_external_question_ai')

    if request.method == 'GET':
        provider = getattr(settings, 'NICAT_QUESTION_AI_PROVIDER', 'mock').lower()
        eligible = (
            Q(
                state=DocumentSubmission.State.APPROVED,
                scan_state=DocumentSubmission.ScanState.CLEAN,
                extraction_state=DocumentSubmission.ExtractionState.DONE,
                document_type__in=(
                    DocumentSubmission.DocumentType.OWN_NOTES,
                    DocumentSubmission.DocumentType.AUTHORIZED_NOTES,
                ),
                unit__isnull=False,
                permit_question_generation=True,
                rights_reviewed_by_id__isnull=False,
                academic_reviewed_by_id__isnull=False,
                possible_duplicate=False,
                extracted_text__gt='',
            )
            & ~Q(rights_reviewed_by_id=F('academic_reviewed_by_id'))
        )
        active_authorization = Q(
            external_question_ai_authorization__isnull=False,
            external_question_ai_authorization__revoked_at__isnull=True,
        )
        documents = DocumentSubmission.objects.filter(
            ai_consent_provider='',
        ).exclude(
            student=request.user,
        ).filter(
            eligible | active_authorization,
        ).select_related(
            'programme', 'unit', 'external_question_ai_authorization',
        ).order_by('-created_at')[:150]

        items = []
        for document in documents:
            authorization = None
            try:
                authorization = document.external_question_ai_authorization
            except ExternalSourceAuthorization.DoesNotExist:
                pass

            is_eligible = valid_source(document)
            can_revoke = bool(authorization and authorization.revoked_at is None)
            if not is_eligible and not can_revoke:
                continue

            current_authorization = bool(
                authorization
                and authorization.revoked_at is None
                and authorization.provider == provider
                and authorization.approved_source_hash == document.sha256
                and authorization.approved_extracted_sha256 == hashlib.sha256(
                    document.extracted_text.encode('utf-8')
                ).hexdigest()
            )
            items.append({
                'id': str(document.pk),
                'title': document.title,
                'programme': document.programme.name,
                'unit': document.unit.title if document.unit_id else '',
                'external_authorized': is_eligible and current_authorization,
                'can_authorize': is_eligible and provider == 'openai' and not current_authorization,
                'can_revoke': can_revoke,
            })

        return Response({'provider': provider, 'items': items})

    ser=RemoteReviewSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    try:
        auth=authorize_external(actor=request.user,**ser.validated_data)
    except DocumentSubmission.DoesNotExist:
        return Response({'code':'not_found'},status=404)
    except GenerationConflict as e:
        return Response({'code':'conflict','message':str(e)},status=409)
    return Response({'authorized':bool(auth)})
