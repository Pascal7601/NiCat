"""Disposable browser-test fixture. Run via manage.py shell, never against shared data."""
import os

from apps.academics.models import Topic, Unit
from apps.accounts.models import User
from apps.questions.models import ChoiceOption, Question, QuestionRevision, RubricCriterion
from apps.staff_workspace.services import EXAM_PERMISSIONS
from django.contrib.auth.models import Permission
from django.db import transaction


@transaction.atomic
def seed():
    if os.environ.get("NICAT_E2E_DATABASE_ISOLATED") != "yes" or User.objects.exists():
        raise RuntimeError("Use a fresh isolated test database without users.")
    password = os.environ["NICAT_E2E_MOCK_PASSWORD"]
    if len(password) < 16:
        raise RuntimeError("Generate a temporary test password.")
    lecturer = User.objects.create_user("lecturer@example.test", password, is_staff=True)
    for permission in (*EXAM_PERMISSIONS, "attempts.review_written_answers"):
        app, code = permission.split(".")
        lecturer.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=code))

    unit = Unit.objects.create(title="Data Structures and Algorithms", slug="mixed-mock-dsa")
    topic = Topic.objects.create(unit=unit, title="Stacks and queues")
    objective = QuestionRevision.objects.create(
        question=Question.objects.create(topic=topic), number=1, kind="single_choice",
        prompt="Which operation removes the top item from a stack?", max_marks=2,
        provenance="original_practice", explanation="Pop removes the top item. Peek only reads it.",
    )
    for position, text in enumerate(["Push", "Pop", "Peek", "Enqueue"], 1):
        ChoiceOption.objects.create(revision=objective, position=position, text=text, is_correct=text == "Pop")
    written = QuestionRevision.objects.create(
        question=Question.objects.create(topic=topic), number=1, kind="written",
        prompt="Explain FIFO and give a real-world example.", max_marks=3,
        provenance="original_practice", explanation="A print queue serves the earliest job first.",
    )
    RubricCriterion.objects.create(revision=written, position=1, description="State the removal order", max_marks=2)
    RubricCriterion.objects.create(revision=written, position=2, description="Give a suitable example", max_marks=1)
    for revision in [objective, written]:
        revision.reviewed_by = lecturer
        revision.status = QuestionRevision.Status.PUBLISHED
        revision.save()


if __name__ == "__main__":
    seed()
