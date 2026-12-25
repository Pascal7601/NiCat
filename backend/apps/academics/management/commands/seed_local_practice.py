"""Small independently authored practice set for a local Compose installation."""
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.academics.models import Topic
from apps.academics.pilot import pilot_unit
from apps.accounts.models import User
from apps.questions.models import ChoiceOption, Question, QuestionRevision

QUESTIONS = [
    ("Which operation removes the top element of a stack?",
     ("Pop", "Push", "Peek", "Enqueue"), 0,
     "Pop removes the top element. Peek reads it without removing it."),
    ("A FIFO queue receives A, B and C in that order. Which item leaves first?",
     ("B", "C", "A", "All three together"), 2,
     "First in, first out means the earliest arrival, A, leaves first."),
]


class Command(BaseCommand):
    help = "Publish the two local practice examples after reviewing their content."

    def add_arguments(self, parser):
        parser.add_argument("--reviewer-email", required=True)

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.SETTINGS_MODULE != "config.settings.compose":
            raise CommandError("Local Compose only")
        reviewer = User.objects.filter(email__iexact=options["reviewer_email"], is_active=True, is_staff=True).first()
        if not reviewer or not reviewer.has_perm("questions.change_questionrevision"):
            raise CommandError("An active staff reviewer with question revision permission is required")
        topic = Topic.objects.get(unit=pilot_unit("Data Structures and Algorithms"),
                                  title="Stacks and queues", parent=None)
        created = 0
        for prompt, options, correct, explanation in QUESTIONS:
            question, new = Question.objects.get_or_create(
                pk=uuid5(NAMESPACE_URL, "nicat/local/practice/" + prompt), defaults={"topic": topic},
            )
            if not new:
                continue
            revision = QuestionRevision.objects.create(
                question=question, number=1, kind=QuestionRevision.Kind.SINGLE_CHOICE,
                provenance=QuestionRevision.Provenance.ORIGINAL, prompt=prompt, explanation=explanation, max_marks=1,
            )
            for index, text in enumerate(options):
                ChoiceOption.objects.create(revision=revision, position=index + 1, text=text, is_correct=index == correct)
            revision.reviewed_by = reviewer
            revision.status = QuestionRevision.Status.PUBLISHED
            revision.save()
            created += 1
        self.stdout.write(f"Created {created} local practice questions.")
