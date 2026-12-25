"""Load the private E-Commerce practice pack from stdin, without logging its contents."""
import json
import sys
from uuid import NAMESPACE_URL, uuid5

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.academics.models import Topic
from apps.academics.pilot import pilot_slugs, pilot_unit
from apps.accounts.models import User
from apps.attempts.practice import _pool
from apps.question_generation.validation import normalize
from apps.questions.models import ChoiceOption, Question, QuestionRevision

PACK = "nicat-ecommerce-practice-v1"
UNIT = "E-Commerce"


def read_pack(stream):
    try:
        data = json.load(stream)
    except ValueError as exc:
        raise CommandError("Expected the private JSON pack on standard input.") from exc
    if not isinstance(data, dict) or data.get("dataset") != PACK:
        raise CommandError("Expected the E-Commerce v1 dataset.")
    rows = data.get("questions")
    if not isinstance(rows, list) or len(rows) != 38:
        raise CommandError("Expected 38 practice questions.")
    seen = set()
    for index, row in enumerate(rows, 1):
        key = f"EC-{index:02}"
        if not isinstance(row, dict) or row.get("id") != key:
            raise CommandError(f"Expected stable item ID {key}.")
        options = row.get("options")
        if not isinstance(options, list) or len(options) != 4:
            raise CommandError(f"{key} needs four options.")
        texts = [row.get(field) for field in ("prompt", "topic", "answer", "explanation")] + options
        if not all(isinstance(text, str) and text.strip() for text in texts):
            raise CommandError(f"{key} has missing text.")
        if len(row["topic"]) > 255 or len(set(map(normalize, options))) != 4 or row["answer"] not in options:
            raise CommandError(f"{key} has invalid topic, options or answer.")
        prompt = normalize(row["prompt"])
        if prompt in seen:
            raise CommandError(f"{key} duplicates another prompt.")
        seen.add(prompt)
    return rows


def check_revision(rev, row, unit):
    actual = list(rev.options.order_by("position").values_list("position", "text", "is_correct"))
    expected = [(i, text, text == row["answer"]) for i, text in enumerate(row["options"], 1)]
    topic = rev.question.topic
    if (not rev.question.is_active or topic.unit_id != unit.pk or topic.parent_id or topic.title != row["topic"]
            or rev.kind != QuestionRevision.Kind.SINGLE_CHOICE or rev.max_marks != 1
            or rev.provenance != QuestionRevision.Provenance.ORIGINAL or rev.source_reference_id
            or rev.prompt != row["prompt"] or rev.explanation != row["explanation"] or actual != expected
            or rev.status not in (QuestionRevision.Status.DRAFT, QuestionRevision.Status.PUBLISHED)):
        raise CommandError(f"{row['id']} differs from the stored revision. Inspect before proceeding.")


class Command(BaseCommand):
    help = "Stage the private E-Commerce pack. Publication requires prior staff review of the saved drafts."

    def add_arguments(self, parser):
        parser.add_argument("--publish", action="store_true")
        parser.add_argument("--reviewer-email", default="")

    @transaction.atomic
    def handle(self, *args, **options):
        rows = read_pack(sys.stdin)
        reviewer = None
        if options["publish"]:
            reviewer = User.objects.filter(email__iexact=options["reviewer_email"], is_active=True, is_staff=True).first()
            if not reviewer or not reviewer.has_perm("questions.change_questionrevision"):
                raise CommandError("An active staff reviewer with question revision permission is required.")
        unit = pilot_unit(UNIT, pilot_slugs(UNIT)[0])
        ids = [uuid5(NAMESPACE_URL, PACK + "/" + row["id"]) for row in rows]
        prompts = {normalize(row["prompt"]) for row in rows}
        others = QuestionRevision.objects.exclude(question_id__in=ids)
        if any(normalize(text) in prompts for text in others.values_list("prompt", flat=True).iterator()):
            raise CommandError("A prompt already exists outside this pack. Check for reserved or duplicate items.")
        changed = 0
        for pk, row in zip(ids, rows, strict=True):
            question = Question.objects.select_for_update().filter(pk=pk).first()
            if question:
                revisions = list(question.revisions.select_for_update())
                if len(revisions) != 1 or revisions[0].number != 1:
                    raise CommandError(f"{row['id']} has conflicting revisions.")
                rev = revisions[0]
                check_revision(rev, row, unit)
                if reviewer and rev.status == QuestionRevision.Status.DRAFT:
                    rev.reviewed_by = reviewer
                    rev.status = QuestionRevision.Status.PUBLISHED
                    rev.save()
                    changed += 1
                continue
            if reviewer:
                raise CommandError("Stage all drafts and review them before publication.")
            topic, _ = Topic.objects.get_or_create(unit=unit, title=row["topic"], parent=None)
            question = Question.objects.create(pk=pk, topic=topic)
            rev = QuestionRevision.objects.create(
                question=question, number=1, kind=QuestionRevision.Kind.SINGLE_CHOICE,
                provenance=QuestionRevision.Provenance.ORIGINAL, max_marks=1,
                prompt=row["prompt"], explanation=row["explanation"],
            )
            for position, label in enumerate(row["options"], 1):
                ChoiceOption.objects.create(revision=rev, position=position, text=label, is_correct=label == row["answer"])
            changed += 1
        if reviewer:
            eligible = {rev.question_id for _, rev in _pool(unit=unit)}
            if not set(ids).issubset(eligible):
                raise CommandError("Some items are unavailable for practice. Publication rolled back.")
        action = "Published" if reviewer else "Staged"
        self.stdout.write(f"{action} {changed} E-Commerce practice questions. Checked {len(rows)} items.")
