"""Publication, rights and withdrawal checks shared by practice and exam selection."""
from django.db.models import Exists, OuterRef, Prefetch, Q

from apps.document_intake.models import DocumentSubmission
from apps.question_generation.models import GeneratedQuestionCandidate, QuestionGenerationJob
from apps.resources.models import SourceDocument

from .models import ChoiceOption, QuestionRevision


def published_bank():
    # Never fall back to an older revision if its replacement is written or restricted.
    newer = QuestionRevision.objects.filter(
        question_id=OuterRef("question_id"), number__gt=OuterRef("number"),
        status=QuestionRevision.Status.PUBLISHED,
    )
    # Keep private upload contents and student metadata out of the catalogue query.
    live_import = GeneratedQuestionCandidate.objects.filter(
        bank_revision_id=OuterRef("pk"), state=GeneratedQuestionCandidate.State.IMPORTED,
        job__state=QuestionGenerationJob.State.COMPLETE,
        job__document__state__in=[DocumentSubmission.State.QUESTIONS, DocumentSubmission.State.APPROVED],
        job__document__permit_question_generation=True,
        job__document__unit_id=OuterRef("question__topic__unit_id"),
        job__document__scan_state=DocumentSubmission.ScanState.CLEAN,
        job__document__extraction_state=DocumentSubmission.ExtractionState.DONE,
    ).exclude(job__provider="mock")
    return (
        QuestionRevision.objects.filter(
            Q(generation_candidate__isnull=True) | Exists(live_import),
            ~Exists(newer),
            Q(source_reference__isnull=True) | Q(source_reference__document__rights_status=SourceDocument.Rights.ALLOWED),
            question__is_active=True, status=QuestionRevision.Status.PUBLISHED,
            reviewed_by__isnull=False, max_marks__gt=0,
        )
        .exclude(provenance=QuestionRevision.Provenance.PAST_PAPER, source_reference__isnull=True)
        .exclude(provenance=QuestionRevision.Provenance.AI_DRAFT, generation_candidate__isnull=True)
        .select_related("question__topic__unit")
        .prefetch_related(Prefetch("options", queryset=ChoiceOption.objects.order_by("position")))
        .order_by("pk")
    )


def lock_sources(ids):
    # Serialize with withdrawal and rights changes, then recheck before freezing.
    sources = GeneratedQuestionCandidate.objects.filter(bank_revision_id__in=ids).values("job__document_id")
    references = QuestionRevision.objects.filter(pk__in=ids).values("source_reference__document_id")
    for model, keys in [(DocumentSubmission, sources), (SourceDocument, references)]:
        list(model.objects.select_for_update().filter(pk__in=keys).order_by("pk").values_list("pk", flat=True))
