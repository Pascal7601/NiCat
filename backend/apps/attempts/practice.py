"""Server-owned selection for untimed practice. No client-supplied revision IDs."""
from random import sample

from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch, Q

from apps.document_intake.models import DocumentSubmission
from apps.exams.models import ExamQuestion
from apps.question_generation.models import GeneratedQuestionCandidate, QuestionGenerationJob
from apps.question_generation.validation import normalize
from apps.questions.models import ChoiceOption, QuestionRevision
from apps.resources.models import SourceDocument

from .services import AttemptConflict, start_practice

MAX_COUNT = 50


class PoolShortage(AttemptConflict):
    def __init__(self, available):
        self.available = available
        super().__init__("Choose fewer questions." if available else "No practice questions available.")


def _published_mcqs():
    # Never fall back to an older MCQ if its replacement is written or restricted.
    newer = QuestionRevision.objects.filter(
        question_id=OuterRef("question_id"), number__gt=OuterRef("number"),
        status=QuestionRevision.Status.PUBLISHED,
    )
    reserved = ExamQuestion.objects.filter(revision__question_id=OuterRef("question_id"))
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
            ~Exists(newer), ~Exists(reserved),
            Q(source_reference__isnull=True) | Q(source_reference__document__rights_status=SourceDocument.Rights.ALLOWED),
            question__is_active=True, status=QuestionRevision.Status.PUBLISHED,
            kind=QuestionRevision.Kind.SINGLE_CHOICE, reviewed_by__isnull=False, max_marks__gt=0,
        )
        .exclude(provenance=QuestionRevision.Provenance.PAST_PAPER, source_reference__isnull=True)
        .exclude(provenance=QuestionRevision.Provenance.AI_DRAFT, generation_candidate__isnull=True)
        .select_related("question__topic__unit")
        .prefetch_related(Prefetch("options", queryset=ChoiceOption.objects.order_by("position")))
        .order_by("pk")
    )


def _eligible(rev):
    options = list(rev.options.all())
    labels = {normalize(o.text) for o in options}
    return (rev.prompt.strip() and rev.explanation.strip() and len(options) >= 2
            and len(labels) == len(options) and "" not in labels and sum(o.is_correct for o in options) == 1)


def _pool(unit=None, topic=None):
    revisions = _published_mcqs()
    if unit:
        revisions = revisions.filter(question__topic__unit=unit)
    if topic:
        revisions = revisions.filter(question__topic=topic)
    # Also suppress independently copied exam prompts, including whitespace changes.
    reserved = {normalize(text) for text in ExamQuestion.objects.values_list("revision__prompt", flat=True)}
    for rev in revisions.iterator(chunk_size=200):
        key = normalize(rev.prompt)
        if key not in reserved and _eligible(rev):
            yield key, rev


def catalogue():
    """Count distinct prompts per topic and per unit, including cross-topic copies only once per unit."""
    units = {}
    seen = set()
    for key, rev in _pool():
        topic = rev.question.topic
        unit = topic.unit
        entry = units.setdefault(unit.pk, {"id": str(unit.pk), "title": unit.title, "count": 0, "topics": {}})
        sub = entry["topics"].setdefault(topic.pk, {"id": str(topic.pk), "title": topic.title, "count": 0})
        for scope, item in [(("unit", unit.pk), entry), (("topic", topic.pk), sub)]:
            if (scope, key) not in seen:
                seen.add((scope, key))
                item["count"] += 1
    for entry in units.values():
        entry["topics"] = sorted(entry["topics"].values(), key=lambda item: item["title"])
    return sorted(units.values(), key=lambda item: item["title"])


@transaction.atomic
def select_practice(*, student, unit, topic, count):
    if not 1 <= count <= MAX_COUNT:
        raise AttemptConflict("Invalid practice size")
    pool = {key: rev.pk for key, rev in _pool(unit, topic)}
    if len(pool) < count:
        raise PoolShortage(len(pool))
    ids = sample(list(pool.values()), count)
    # Serialize with withdrawal and rights changes, then recheck before freezing.
    sources = GeneratedQuestionCandidate.objects.filter(bank_revision_id__in=ids).values("job__document_id")
    references = QuestionRevision.objects.filter(pk__in=ids).values("source_reference__document_id")
    for model, keys in [(DocumentSubmission, sources), (SourceDocument, references)]:
        list(model.objects.select_for_update().filter(pk__in=keys).order_by("pk").values_list("pk", flat=True))
    selected = _published_mcqs().filter(pk__in=ids, question__topic__unit=unit)
    if topic:
        selected = selected.filter(question__topic=topic)
    bank = {rev.pk: rev for rev in selected.select_for_update(of=("self", "question")) if _eligible(rev)}
    if len(bank) != count:
        raise AttemptConflict("Practice availability changed. Refresh and try again.")
    return start_practice(student=student, unit=unit, revisions=[bank[pk] for pk in ids])
