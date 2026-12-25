"""Report pilot inventory without disclosing questions, answer keys or user details."""
import json
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.academics.models import Unit
from apps.academics.pilot import PILOTS, pilot_slugs
from apps.attempts.practice import _pool
from apps.exams.models import ExamVersion
from apps.question_generation.validation import normalize
from apps.questions.bank import published_bank
from apps.questions.models import QuestionRevision

TARGET = 150


def inventory():
    reviewed = set()
    practice = {}
    rows = []
    for title in PILOTS:
        units = Unit.objects.filter(slug__in=pilot_slugs(title))
        if units.count() > 1 or units.exclude(title=title).exists():
            raise CommandError(f"Conflicting pilot units for {title}. Inspect before counting.")
        unit = units.first()
        prompts = set()
        pool = set()
        mocks = set()
        drafts = 0
        if unit:
            # An active mock can contain original questions linked to restricted notes.
            # These are not eligible for general bank reuse or untimed practice.
            exams = ExamVersion.objects.filter(template__unit=unit, template__is_active=True)
            drafts = exams.filter(is_published=False, items__isnull=False).distinct().count()
            for exam in exams.filter(is_published=True).prefetch_related(
                "items__revision__question__topic"
            ):
                revisions = [item.revision for item in exam.items.all()]
                if revisions and all(
                    rev.status == QuestionRevision.Status.PUBLISHED and rev.reviewed_by_id
                    and rev.question.is_active and rev.question.topic.unit_id == unit.pk
                    and normalize(rev.prompt) for rev in revisions
                ):
                    mocks.add(exam.template_id)
                    prompts.update(normalize(rev.prompt) for rev in revisions)
            bank = published_bank().filter(question__topic__unit=unit)
            prompts.update(normalize(text) for text in bank.values_list("prompt", flat=True))
            prompts.discard("")
            for key, rev in _pool(unit=unit):
                pool.add(key)
                practice[str(rev.pk)] = None
        reviewed.update(prompts)
        rows.append({"unit": title, "reviewed": len(prompts), "practice_prompts": len(pool),
                     "draft_versions": drafts, "published_mocks": len(mocks)})
    return {
        "units": rows, "reviewed_unique": len(reviewed), "target": TARGET,
        "shortfall": max(0, TARGET - len(reviewed)),
        "published_mocks": sum(row["published_mocks"] for row in rows),
        "practice_reviews": practice,
    }


def assess(report, path):
    reviews = report["practice_reviews"]
    if path:
        try:
            values = json.loads(Path(path).read_text(encoding="utf-8"))["practice_reviews"]
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise CommandError("Expected JSON from audit_pilot with practice_reviews") from exc
        if not isinstance(values, dict) or values.keys() != reviews.keys():
            raise CommandError("Practice inventory changed. Export a fresh review sheet.")
        if any(value is not None and not isinstance(value, bool) for value in values.values()):
            raise CommandError("Use true, false or null for each explanation review.")
        reviews.update(values)
    count = len(reviews)
    useful = sum(value is True for value in reviews.values())
    pending = sum(value is None for value in reviews.values())
    report["explanations"] = {
        "eligible_revisions": count, "useful": useful, "unchecked": pending,
        "meets_95_percent": None if not count or pending else useful * 100 >= 95 * count,
    }


class Command(BaseCommand):
    help = "Audit three BBIT pilot units. Optional preparation creates drafts only."

    def add_arguments(self, parser):
        parser.add_argument("--prepare", action="store_true", help="Seed catalogue and three unpublished mocks")
        parser.add_argument("--reviews", help="Path to an audit JSON sheet with staff explanation verdicts")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["prepare"]:
            for name, kwargs in [
                ("seed_pilot_catalogue", {}), ("seed_dsa_pilot", {}),
                ("seed_subject_pilots", {"unit": "iap"}), ("seed_subject_pilots", {"unit": "ecommerce"}),
            ]:
                call_command(name, stdout=StringIO(), **kwargs)
        report = inventory()
        assess(report, options["reviews"])
        self.stdout.write(json.dumps(report, indent=2, sort_keys=True))
