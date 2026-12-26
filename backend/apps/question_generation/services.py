"""The sole authoritative boundary for generation, review and safe bank import."""
import hashlib
import json
import re
from decimal import Decimal
from difflib import SequenceMatcher

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.academics.models import Topic, Unit
from apps.document_intake.models import DocumentSubmission
from apps.document_intake.services import _mapping_exists, upload_provider
from apps.past_papers.extraction import QUESTION_HEADER
from apps.questions.models import ChoiceOption, Question, QuestionRevision, RubricCriterion
from apps.resources.models import SourceDocument, SourceReference

from .models import (
    ExternalSourceAuthorization,
    GeneratedQuestionCandidate,
    QuestionGenerationEvent,
    QuestionGenerationJob,
)
from .provider import GenerationProviderError, generate_questions
from .validation import fingerprint, normalize, validate_candidate


class GenerationConflict(Exception):
    pass


def require_staff(user, perm):
    if not user.is_authenticated or not user.is_active or not user.is_staff or not user.has_perm(perm):
        raise PermissionDenied('Staff authorization required')


def text_hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def pending_uploads(user):
    """Return candidates that still require reviewer action or authorized import.

    Consent-first uploads publish through the review decision while their source
    remains in QUESTIONS. Staff-reviewed uploads keep the source APPROVED and
    require a separate import permission after candidate approval.
    """
    awaiting_review = Q(
        state=GeneratedQuestionCandidate.State.DRAFT,
        job__document__state__in=(
            DocumentSubmission.State.QUESTIONS,
            DocumentSubmission.State.APPROVED,
        ),
    )
    awaiting_import = Q(
        state=GeneratedQuestionCandidate.State.APPROVED,
        job__document__state=DocumentSubmission.State.APPROVED,
        job__document__ai_consent_provider="",
    )
    return GeneratedQuestionCandidate.objects.filter(
        job__state=QuestionGenerationJob.State.COMPLETE,
    ).filter(
        awaiting_review | awaiting_import,
    ).exclude(
        job__document__student=user,
    ).exclude(
        job__requested_by=user,
    ).order_by(
        "job__created_at", "job_id", "position"
    )


def valid_source(doc):
    return (
        doc.document_type in (
            DocumentSubmission.DocumentType.OWN_NOTES,
            DocumentSubmission.DocumentType.AUTHORIZED_NOTES,
        )
        and
        doc.state == DocumentSubmission.State.APPROVED
        and doc.scan_state == DocumentSubmission.ScanState.CLEAN
        and doc.extraction_state == DocumentSubmission.ExtractionState.DONE
        and doc.unit_id is not None
        and bool(doc.permit_question_generation)
        and bool(doc.rights_reviewed_by_id)
        and bool(doc.academic_reviewed_by_id)
        and doc.rights_reviewed_by_id != doc.academic_reviewed_by_id
        and bool(doc.extracted_text.strip())
        and not doc.possible_duplicate
        
    )


def queue_upload(doc):
    """Called inside the successful scan transaction, with the document locked."""
    unit = Unit.objects.select_for_update().get(pk=doc.unit_id)
    topics = list(unit.topics.filter(parent=None)[:2])
    if len(topics) == 1:
        topic = topics[0]
    else:
        topic, _ = Topic.objects.get_or_create(unit=unit, parent=None, title="General revision")
    paper = doc.document_type == doc.DocumentType.AUTHORIZED_PAPER
    return QuestionGenerationJob.objects.create(
        document=doc, topic=topic, requested_by_id=doc.student_id,
        provider=doc.ai_consent_provider, prompt_version="upload-v1",
        model_name=settings.NICAT_AI_MODEL if doc.ai_consent_provider != "mock" else "mock",
        source_sha256=doc.sha256, extracted_sha256=text_hash(doc.extracted_text),
        kind="mixed", difficulty="mixed", count=40 if paper else 5,
    )


def check_source(job):
    doc = job.document
    if doc.ai_consent_provider:
        if not (
            settings.NICAT_DOCUMENT_INTAKE_ENABLED
            and doc.state == doc.State.QUESTIONS
            and doc.scan_state == doc.ScanState.CLEAN
            and doc.extraction_state == doc.ExtractionState.DONE
            and doc.permit_question_generation and doc.extracted_text.strip()
            and job.requested_by_id == doc.student_id
            and job.provider == doc.ai_consent_provider == upload_provider()
            and doc.unit_id and _mapping_exists(doc.programme_id, doc.unit_id)
            and not doc.possible_duplicate
        ):
            raise GenerationConflict("This upload is no longer available for AI questions")
    elif not valid_source(doc):
        raise GenerationConflict('Document is not currently approved for question drafting')
    if doc.sha256 != job.source_sha256 or text_hash(doc.extracted_text) != job.extracted_sha256:
        raise GenerationConflict('Source changed since job creation')
    if job.topic.unit_id != doc.unit_id:
        raise GenerationConflict('Question topic no longer matches the document unit')
    if not doc.ai_consent_provider and job.provider != 'mock':
        if not getattr(settings, 'NICAT_QUESTION_AI_REMOTE_ENABLED', False):
            raise GenerationConflict('Remote AI disabled')
        auth = ExternalSourceAuthorization.objects.filter(
            document=doc, provider=job.provider, revoked_at__isnull=True,
            approved_source_hash=doc.sha256, approved_extracted_sha256=text_hash(doc.extracted_text),
        ).first()
        if auth is None or auth.approved_by_id in (doc.student_id, job.requested_by_id):
            raise GenerationConflict('Independent vendor-processing authorization missing')
    return doc


@transaction.atomic
def authorize_external(*, document_id, actor, rationale, revoke=False):
    require_staff(actor, 'question_generation.approve_external_question_ai')
    doc = DocumentSubmission.objects.select_for_update().get(pk=document_id)
    if doc.student_id == actor.pk:
        raise GenerationConflict('Contributors cannot authorize external processing of their own materials')
    if not revoke and not valid_source(doc):
        raise GenerationConflict('Only fully reviewed documents can be authorized')
    if len((rationale or '').strip()) < 40:
        raise GenerationConflict('Record a detailed 40+ character vendor/data-rights review rationale')
    if revoke:
        ExternalSourceAuthorization.objects.filter(document=doc, revoked_at__isnull=True).update(revoked_at=timezone.now())
        return None
    provider = getattr(settings, 'NICAT_QUESTION_AI_PROVIDER', 'mock').lower()
    if provider != 'openai':
        raise GenerationConflict('Choose a supported real provider before recording authorization')
    auth, _ = ExternalSourceAuthorization.objects.update_or_create(
        document=doc, defaults=dict(provider=provider, approved_source_hash=doc.sha256, approved_extracted_sha256=text_hash(doc.extracted_text),
                                     rationale=rationale.strip(), approved_by=actor,
                                     revoked_at=None),
    )
    return auth


@transaction.atomic
def queue_job(*, document_id, topic_id, count, kind, difficulty, actor):
    require_staff(actor, 'question_generation.request_question_generation')
    doc = DocumentSubmission.objects.select_for_update().get(pk=document_id)
    if not valid_source(doc):
        raise GenerationConflict('Upload must pass scanning, mapping, rights and academic review')
    topic = Topic.objects.get(pk=topic_id, unit_id=doc.unit_id)
    # The document row is locked above, so requests for the same document are
    # serialized while we check and create the active job. One active job per
    # document/topic prevents retries or duplicate POSTs from double-generating.
    active_job = QuestionGenerationJob.objects.filter(
        document=doc,
        topic=topic,
        state__in=(QuestionGenerationJob.State.QUEUED, QuestionGenerationJob.State.RUNNING),
    ).only("pk").first()
    if active_job is not None:
        raise GenerationConflict(
            "A generation job for this document and topic is already queued or running. Refresh the job list."
        )
    if not 1 <= count <= 5:
        raise GenerationConflict('Choose 1–5 questions per job')
    if kind not in QuestionGenerationJob.Kind.values or difficulty not in ('easy','medium','hard','mixed'):
        raise GenerationConflict('Invalid question generation configuration')
    provider = getattr(settings, 'NICAT_QUESTION_AI_PROVIDER', 'mock').lower()
    job = QuestionGenerationJob.objects.create(
        document=doc, topic=topic, count=count, kind=kind, difficulty=difficulty,
        requested_by=actor, provider=provider,
        model_name=getattr(settings, 'NICAT_AI_MODEL', '') if provider != 'mock' else 'mock',
        source_sha256=doc.sha256, extracted_sha256=text_hash(doc.extracted_text),
    )
    check_source(job)  # Revalidate individual approval for remote processing.
    return job


def _source_text(job):
    text = job.document.extracted_text
    return text if job.document.ai_consent_provider else text[:6500]


def _paper_sections(text):
    """Keep numbered questions together. Limit each response to five questions."""
    start = 0
    words = re.compile(r"(?im)^[ \t]*question[ \t]+(?:one|two|three|four|five|six|seven|eight|nine|ten)\b")
    headers = sorted({match.start() for pattern in (QUESTION_HEADER, words) for match in pattern.finditer(text)})
    while start < len(text):
        end = min(start + 12000, len(text))
        boundaries = [i for i in headers if start <= i < end]
        if len(boundaries) > 5:
            end = boundaries[5]
        elif end < len(text) and boundaries and boundaries[-1] > start:
            end = boundaries[-1]
        yield text[start:end]
        start = end


def _drafts(job, text):
    mode = "practice"
    if job.document.ai_consent_provider:
        mode = "paper" if job.document.document_type == DocumentSubmission.DocumentType.AUTHORIZED_PAPER else "notes"
    sections = _paper_sections(text) if mode == "paper" else [text]
    results, seen = [], set()
    for index, section in enumerate(sections):
        if len(results) >= job.count or index >= 20:
            break
        if index:
            # A withdrawal must stop subsequent requests as well as publication.
            job.document.refresh_from_db()
            check_source(job)
        limit = min(5, job.count - len(results))
        items = generate_questions(
            source_text=section, count=limit, kind=job.kind, difficulty=job.difficulty,
            topic=job.topic.title, provider=job.provider, model_name=job.model_name, mode=mode,
        )
        if not isinstance(items, list) or len(items) > limit or not all(isinstance(x, dict) for x in items):
            raise GenerationProviderError("Invalid provider response")
        for item in items:
            key = fingerprint(str(item.get("prompt", "")))
            if key not in seen:
                seen.add(key)
                results.append(item)
    return results


def _validate(job, data):
    text = _source_text(job)
    problems = validate_candidate(data, text)
    if job.document.document_type == DocumentSubmission.DocumentType.AUTHORIZED_PAPER:
        if normalize(str(data.get("prompt", ""))) not in normalize(text):
            problems.append("question_not_in_paper")
    return problems


PAPER_FLAGS = {"source_quote_not_found", "question_not_in_paper"}


def paper_comparison(candidate):
    """Suggest actual paper text for a reviewer. A suggestion never approves a draft."""
    doc = candidate.job.document
    if not (PAPER_FLAGS.intersection(candidate.validation_errors)
            and doc.ai_consent_provider and doc.document_type == doc.DocumentType.AUTHORIZED_PAPER
            and doc.state == doc.State.QUESTIONS and doc.scan_state == doc.ScanState.CLEAN
            and doc.extraction_state == doc.ExtractionState.DONE and doc.permit_question_generation
            and doc.sha256 == candidate.job.source_sha256
            and text_hash(doc.extracted_text) == candidate.job.extracted_sha256):
        return None

    # Anchor on consecutive words in the whole paper, including later pages.
    words = doc.extracted_text.split()
    stem = candidate.prompt.split()

    def tokens(parts):
        return [word.casefold().strip(".,:;!?()") for word in parts]

    anchor = SequenceMatcher(None, tokens(stem), tokens(words)).find_longest_match()
    if not anchor.size:
        return {"context": "", "excerpt": ""}
    start = max(0, anchor.b - anchor.a)
    end = start + len(stem)
    excerpt = " ".join(words[start:end])
    before = " ".join(words[max(0, start - 12):start])[-160:]
    after = " ".join(words[end:end + 12])[:160]
    context = " ".join((before, excerpt[:1600], after)).strip()

    # A small spelling or punctuation difference may be confirmed by a human.
    # Changed quantities, operators and negations require an edit instead.
    prompt = normalize(candidate.prompt)
    source = normalize(excerpt)
    protected = r"\d+(?:[.,]\d+)*|[+−*/=<>%^-]|\b(?:no|not|except|never|without|least|most)\b"
    close = (15 <= len(excerpt) <= 650 and len(prompt) <= 650
             and re.findall(protected, prompt) == re.findall(protected, source)
             and SequenceMatcher(None, prompt, source, autojunk=False).ratio() >= 0.90)
    return {"context": context, "excerpt": excerpt if close else ""}


def process_job(job_id):
    """Claim -> outbound call (no DB transaction) -> revalidate and save candidates."""
    with transaction.atomic():
        changed = QuestionGenerationJob.objects.filter(pk=job_id, state=QuestionGenerationJob.State.QUEUED).update(
            state=QuestionGenerationJob.State.RUNNING
        )
        if not changed:
            return 'skipped'
        job = QuestionGenerationJob.objects.select_related('document','topic').get(pk=job_id)
        try:
            check_source(job)
            context = _source_text(job)
        except GenerationConflict:
            job.state = QuestionGenerationJob.State.BLOCKED
            job.failure_code = 'source_not_eligible'
            job.finished_at = timezone.now()
            job.save(update_fields=['state','failure_code','finished_at'])
            return 'blocked'
    try:
        results = _drafts(job, context)
        if not results:
            QuestionGenerationJob.objects.filter(pk=job_id).update(
                state=job.State.FAILED, failure_code="no_questions", finished_at=timezone.now())
            return "failed"
    except GenerationConflict:
        QuestionGenerationJob.objects.filter(pk=job_id).update(
            state=job.State.BLOCKED, failure_code="source_revoked_during_generation", finished_at=timezone.now())
        return "blocked"
    except GenerationProviderError:
        QuestionGenerationJob.objects.filter(pk=job_id, state=QuestionGenerationJob.State.RUNNING).update(
            state=QuestionGenerationJob.State.FAILED, failure_code='provider_error', finished_at=timezone.now())
        return 'failed'
    with transaction.atomic():
        job = QuestionGenerationJob.objects.select_for_update().select_related('document','topic').get(pk=job_id)
        try:
            check_source(job)
        except GenerationConflict:
            job.state = QuestionGenerationJob.State.BLOCKED
            job.failure_code = 'source_revoked_during_generation'
            job.finished_at = timezone.now()
            job.save(update_fields=['state','failure_code','finished_at'])
            return 'blocked'
        for i, raw in enumerate(results[:job.count], start=1):
            data = {key:raw.get(key) for key in ('kind','prompt','options','correct_index','explanation','rubric','evidence_quote')}
            problems = _validate(job, data)
            options = data.get("options")
            rubric = data.get("rubric")
            if job.provider == 'mock':
                problems.append('mock_test_data')
            # Only fields of expected type enter database; no model-supplied review state or IDs.
            GeneratedQuestionCandidate.objects.create(
                job=job, position=i, kind=data['kind'] if data['kind'] in ('mcq','short','essay') else 'mcq',
                prompt=str(data.get('prompt') or '')[:1600],
                options=options if isinstance(options, list) and all(isinstance(s, str) for s in options) else [],
                correct_index=data.get('correct_index') if type(data.get('correct_index')) is int and data['correct_index'] in range(4) else None,
                explanation=str(data.get('explanation') or '')[:4000],
                rubric=rubric if isinstance(rubric, list) and all(isinstance(x, dict) for x in rubric) else [],
                evidence_quote=str(data.get('evidence_quote') or '')[:650],
                validation_errors=sorted(set(problems)),
                prompt_sha256=fingerprint(str(data.get('prompt') or '')),
            )
        job.state = QuestionGenerationJob.State.COMPLETE
        job.finished_at = timezone.now()
        job.save(update_fields=['state','finished_at'])
    return 'complete'


def _review_draft(candidate_id, actor):
    """Lock the draft and its source for the entire edit or decision transaction."""
    require_staff(actor, 'question_generation.review_question_candidate')
    candidate = GeneratedQuestionCandidate.objects.select_for_update().select_related(
        'job__document', 'job__topic'
    ).get(pk=candidate_id)
    job = candidate.job
    if candidate.state != candidate.State.DRAFT or job.state != job.State.COMPLETE:
        raise GenerationConflict('This draft is no longer awaiting review. Refresh the queue.')
    if job.requested_by_id == actor.pk or job.document.student_id == actor.pk:
        raise GenerationConflict('An independent reviewer must decide')
    if job.document.ai_consent_provider and job.document.state != DocumentSubmission.State.QUESTIONS:
        raise GenerationConflict('This upload is no longer available. Refresh the queue.')
    return candidate


@transaction.atomic
def edit_candidate(*, candidate_id, actor, values, note):
    candidate = _review_draft(candidate_id, actor)
    if candidate.job.provider == 'mock':
        raise GenerationConflict('Mock test candidates are immutable and never eligible for publication')
    check_source(candidate.job)
    if not candidate.job.document.ai_consent_provider and len((note or '').strip()) < 25:
        raise GenerationConflict('Provide an academic correction rationale (25+ characters)')
    for key in ('prompt','kind','options','correct_index','explanation','rubric','evidence_quote'):
        if key in values:
            setattr(candidate,key,values[key])
    candidate.validation_errors = _validate(candidate.job, {
        key:getattr(candidate,key) for key in ('prompt','kind','options','correct_index','explanation','rubric','evidence_quote')
    })
    candidate.prompt_sha256 = fingerprint(candidate.prompt)
    candidate.save()
    QuestionGenerationEvent.objects.create(candidate=candidate,actor=actor,action='edited',note=note.strip())
    return candidate


def review_version(candidate):
    """Bind confirmation to the answer and permission details the reviewer saw."""
    doc = candidate.job.document
    snapshot = [
        str(candidate.pk), candidate.prompt, candidate.kind, candidate.options, candidate.correct_index,
        candidate.rubric, candidate.explanation, candidate.evidence_quote, str(doc.unit_id),
        doc.document_type, doc.author_or_owner, doc.rights_basis, doc.rights_evidence,
    ]
    return text_hash(json.dumps(snapshot, sort_keys=True))


def _publication_topic(candidate, topic_id, confirmed, version):
    doc = candidate.job.document
    if not confirmed or not topic_id:
        raise GenerationConflict("Choose a topic and confirm the answer, explanation and publication rights.")
    if version != review_version(candidate):
        raise GenerationConflict("Review details changed. Refresh and check this question again.")
    own = doc.document_type == doc.DocumentType.OWN_NOTES
    if own:
        allowed = doc.rights_basis == doc.RightsBasis.AUTHOR
    else:
        allowed = (doc.rights_basis in (doc.RightsBasis.PERMISSION, doc.RightsBasis.LICENSE)
                   and doc.rights_evidence.strip())
    if not allowed:
        raise GenerationConflict("The upload needs valid publication permission.")
    topic = Topic.objects.select_for_update().filter(pk=topic_id, unit_id=doc.unit_id).first()
    if not topic:
        raise GenerationConflict("Choose a topic in the uploaded document's unit.")
    return topic


@transaction.atomic
def review_candidate(*, candidate_id, actor, action, note, confirmed_excerpt="",
                     topic_id=None, review_confirmed=False, version=""):
    candidate = _review_draft(candidate_id, actor)
    if not candidate.job.document.ai_consent_provider and len((note or '').strip()) < 25:
        raise GenerationConflict('Explain your academic decision (25+ characters)')
    if action == 'approve':
        check_source(candidate.job)
        if candidate.job.provider == 'mock' or 'mock_test_data' in candidate.validation_errors:
            raise GenerationConflict('Mock-generated candidates are never publishable')
        if candidate.job.document.ai_consent_provider:
            topic = _publication_topic(candidate, topic_id, review_confirmed, version)
            note = f"Confirmed answer, explanation and publication rights. Topic {topic.title} ({topic.pk}). " + note
        values = {key: getattr(candidate, key) for key in (
            "prompt", "kind", "options", "correct_index", "explanation", "rubric", "evidence_quote")}
        problems = set(candidate.validation_errors) | set(_validate(candidate.job, values))
        if confirmed_excerpt:
            comparison = paper_comparison(candidate)
            if not comparison or confirmed_excerpt != comparison["excerpt"]:
                raise GenerationConflict("Paper text changed or did not match. Refresh and check again.")
            # Save the real excerpt for the source reference, never the AI's unmatched quote.
            values["evidence_quote"] = confirmed_excerpt
            problems = (problems - PAPER_FLAGS) | set(validate_candidate(values, _source_text(candidate.job)))
        if problems:
            raise GenerationConflict("Candidate failed validation: " + ", ".join(sorted(problems)))
        if confirmed_excerpt:
            candidate.evidence_quote = confirmed_excerpt
            candidate.validation_errors = []
            candidate.save(update_fields=["evidence_quote", "validation_errors"])
            note = "Reviewer confirmed the draft against the extracted paper. " + note
        # Check literal duplicates in the live question bank as well as approved candidates.
        if QuestionRevision.objects.filter(prompt__iexact=candidate.prompt).exists():
            raise GenerationConflict('Question prompt already exists in the question bank')
        # Exact duplicate fingerprint in another candidate, including imported.
        if GeneratedQuestionCandidate.objects.exclude(pk=candidate.pk).filter(prompt_sha256=candidate.prompt_sha256,
                                                       state__in=[candidate.State.APPROVED,candidate.State.IMPORTED]).exists():
            raise GenerationConflict('An approved candidate already has this prompt')
        candidate.state = candidate.State.APPROVED
    elif action == 'reject':
        candidate.state = candidate.State.REJECTED
    else:
        raise GenerationConflict('Unknown review action')
    candidate.reviewed_at = timezone.now()
    candidate.reviewed_by = actor
    candidate.review_note = note.strip()
    candidate.save(update_fields=['state','reviewed_at','reviewed_by','review_note'])
    QuestionGenerationEvent.objects.create(candidate=candidate,actor=actor,action=action,note=note.strip())
    if action == "approve" and candidate.job.document.ai_consent_provider:
        # Review and publication commit together, or leave the draft unchanged.
        _publish(candidate, actor, topic)
    return candidate


def import_candidate(*, candidate_id, actor):
    """Existing manual jobs retain their original import permissions."""
    require_staff(actor, 'question_generation.import_question_candidate')
    require_staff(actor, 'questions.add_question')
    require_staff(actor, 'questions.add_questionrevision')
    require_staff(actor, 'questions.change_questionrevision')
    with transaction.atomic():
        candidate = GeneratedQuestionCandidate.objects.select_for_update().select_related('job__document','job__topic').get(pk=candidate_id)
        if candidate.state == candidate.State.IMPORTED and candidate.bank_revision_id:
            return candidate.bank_revision
        if candidate.state != candidate.State.APPROVED:
            raise GenerationConflict('Candidate requires independent approval first')
        if candidate.kind != 'mcq':
            raise GenerationConflict('Written-question rubric import requires the existing QuestionRevision/RubricCriterion contract')
        job = candidate.job
        check_source(job)
        if job.provider == 'mock':
            raise GenerationConflict('Mock question cannot be imported')
        if validate_candidate({key:getattr(candidate,key) for key in (
            'prompt','kind','options','correct_index','explanation','rubric','evidence_quote')}, job.document.extracted_text[:6500]):
            raise GenerationConflict('Invalid candidate data')
        if QuestionRevision.objects.filter(prompt__iexact=candidate.prompt).exists():
            raise GenerationConflict('Question prompt already exists in the question bank')
        return _publish(candidate, actor, job.topic)


def _publish(candidate, actor, topic):
    """Called only after the locked candidate has passed review and validation."""
    doc = candidate.job.document
    mcq = candidate.kind == "mcq"
    criteria = [] if mcq else [
        (row["criterion"], Decimal(str(row["marks"])).quantize(Decimal("0.01")))
        for row in candidate.rubric
    ]
    reference = None
    provenance = QuestionRevision.Provenance.AI_DRAFT
    if doc.document_type == doc.DocumentType.AUTHORIZED_PAPER:
        # The same reviewer confirms republication permission on the question card.
        provenance = QuestionRevision.Provenance.PAST_PAPER
        source, _ = SourceDocument.objects.get_or_create(
            unit_id=doc.unit_id, source_kind=SourceDocument.Kind.PAST_EXAM,
            notes=f"Private upload {doc.pk}",
            defaults={"title": doc.title, "rights_status": SourceDocument.Rights.ALLOWED},
        )
        if source.rights_status != SourceDocument.Rights.ALLOWED:
            raise GenerationConflict("Publication permission for this paper is unavailable")
        reference = SourceReference.objects.create(
            document=source, section_label=f"Extracted question {candidate.position}",
            excerpt_fingerprint=fingerprint(candidate.evidence_quote),
        )
    revision = QuestionRevision.objects.create(
        question=Question.objects.create(topic=topic), number=1,
        kind=QuestionRevision.Kind.SINGLE_CHOICE if mcq else QuestionRevision.Kind.WRITTEN,
        provenance=provenance, source_reference=reference,
        prompt=candidate.prompt, explanation=candidate.explanation,
        max_marks=Decimal("1.00") if mcq else sum(points for _, points in criteria),
    )
    for i, option in enumerate(candidate.options):
        ChoiceOption.objects.create(revision=revision, text=option, position=i+1, is_correct=i == candidate.correct_index)
    for i, (description, marks) in enumerate(criteria, 1):
        RubricCriterion.objects.create(revision=revision, position=i, description=description, max_marks=marks)
    revision.status = QuestionRevision.Status.PUBLISHED
    revision.reviewed_by = actor
    revision.save()
    candidate.state = candidate.State.IMPORTED
    candidate.bank_revision = revision
    candidate.save(update_fields=["state", "bank_revision"])
    QuestionGenerationEvent.objects.create(candidate=candidate, actor=actor, action="imported",
                                           note="Published in the question bank after review")
    return revision
