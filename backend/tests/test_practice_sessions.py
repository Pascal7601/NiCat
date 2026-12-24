"""Practice and timed attempts share snapshots and enforce different clock rules."""
from datetime import timedelta

import pytest
from apps.academics.models import Unit
from apps.accounts.models import User
from apps.attempts.models import Attempt, Grade
from apps.attempts.services import AttemptConflict, start_practice
from apps.exams.models import ExamTemplate, ExamVersion
from apps.questions.models import ChoiceOption, QuestionRevision
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from rest_framework.test import APIClient

from .test_api import sample_exam_fixture, users_fixture  # noqa: F401


@pytest.mark.parametrize("mode", ["exam", "practice"])
def test_resume_and_grade_frozen_answers(users, sample_exam, mode):
    exam, correct, wrong, _ = sample_exam
    rev = correct.revision
    QuestionRevision.objects.filter(pk=rev.pk).update(explanation="Pop removes the top item.")
    owner, other = APIClient(), APIClient()
    owner.force_authenticate(user=users[0])
    other.force_authenticate(user=users[1])
    if mode == "exam":
        # A client cannot turn a timed exam into untimed practice.
        response = owner.post(f"/api/v1/exams/{exam.pk}/attempts/", {"mode": "practice"}, format="json")
        assert response.status_code == 201
        session = Attempt.objects.get(pk=response.data["id"])
        assert session.deadline_at == session.started_at + timedelta(seconds=900)
    else:
        session = start_practice(student=users[0], unit=exam.template.unit, revisions=[rev])
        assert session.deadline_at is None and session.exam_version_id is None
        Attempt.objects.filter(pk=session.pk).update(started_at=timezone.now() - timedelta(days=30))
    url = f"/api/v1/attempts/{session.pk}/"
    detail = owner.get(url).data
    assert detail["mode"] == mode
    question = detail["questions"][0]
    save = url + f"responses/{question['id']}/"
    payload = {"selected_option_id": str(correct.pk)}
    assert other.get(url).status_code == 404
    assert other.put(save, payload, format="json").status_code == 404
    assert other.post(url + "submit/").status_code == 404
    assert other.get("/api/v1/me/attempts/").data == []
    assert owner.put(save, payload, format="json").status_code == 200
    # Simulate later bank maintenance outside normal publication guards.
    QuestionRevision.objects.filter(pk=rev.pk).update(prompt="Changed", explanation="Changed")
    ChoiceOption.objects.filter(pk=correct.pk).update(text="Changed", is_correct=False)
    ChoiceOption.objects.filter(pk=wrong.pk).update(is_correct=True)
    history = owner.get("/api/v1/me/attempts/").data[0]
    assert history["mode"] == mode and history["id"] == str(session.pk)
    assert history["deadline_at"] == detail["deadline_at"]
    assert history["status"] == "in_progress"
    resumed = owner.get(url).data["questions"][0]
    assert resumed["response"]["selected_option_id"] == str(correct.pk)
    assert resumed["prompt"] == question["prompt"] and resumed["options"] == question["options"]
    assert not {"correct_option_id", "private_key_snapshot", "explanation"} & resumed.keys()
    assert owner.get(url + "result/").status_code == 409
    for _ in range(2):
        assert owner.post(url + "submit/").data["status"] == "graded_final"
    assert Grade.objects.count() == 1
    assert owner.put(save, payload, format="json").status_code == 409
    assert other.get(url + "result/").status_code == 404
    result = owner.get(url + "result/").data
    assert result["final_percentage"] == "100.00"
    assert result["items"][0]["correct_answer"] == "Pop"
    assert result["items"][0]["explanation"] == "Pop removes the top item."
    assert owner.get("/api/v1/me/attempts/").data[0]["status"] == "graded_final"


def test_invalid_practice_sets_and_database_constraints(users, sample_exam):
    exam, correct, *_ = sample_exam
    unit = exam.template.unit
    student = users[0]
    rev = correct.revision
    other = Unit.objects.create(title="Other", slug="other")
    for source, revisions in [(unit, []), (unit, [rev, rev]), (other, [rev])]:
        with pytest.raises(AttemptConflict):
            start_practice(student=student, unit=source, revisions=revisions)
    for fields in [
        dict(exam_version=exam),
        dict(deadline_at=timezone.now()),
        dict(mode="practice", practice_unit=unit, deadline_at=timezone.now()),
        dict(mode="practice", practice_unit=unit, exam_version=exam),
        dict(mode="practice"),
        dict(mode="unknown", practice_unit=unit),
    ]:
        with pytest.raises(IntegrityError), transaction.atomic():
            Attempt.objects.create(student=student, started_at=timezone.now(), **fields)
    assert not Attempt.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_existing_exam_survives_practice_migration():
    student = User.objects.create_user("migration@example.test")
    unit = Unit.objects.create(title="Migration unit", slug="migration-test")
    template = ExamTemplate.objects.create(unit=unit, title="Original exam")
    exam = ExamVersion.objects.create(template=template, number=1, duration_seconds=900)
    old = [("attempts", "0002_gradeitem_student_feedback")]
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    started = timezone.now()
    deadline = started + timedelta(minutes=15)
    try:
        executor.migrate(old)
        previous = executor.loader.project_state(old).apps.get_model("attempts", "Attempt")
        row = previous.objects.create(student_id=student.pk, exam_version_id=exam.pk,
                                      started_at=started, deadline_at=deadline)
    finally:
        MigrationExecutor(connection).migrate(latest)
    migrated = Attempt.objects.get(pk=row.pk)
    assert migrated.mode == "exam" and migrated.practice_unit_id is None
    assert migrated.student_id == student.pk and migrated.exam_version_id == exam.pk
    assert migrated.started_at == started and migrated.deadline_at == deadline


def test_exam_release_policy_stays_separate_from_practice(users, sample_exam):
    exam, correct, *_ = sample_exam
    ExamVersion.objects.filter(pk=exam.pk).update(show_explanations_after_submit=False)
    owner = APIClient()
    owner.force_authenticate(user=users[0])
    timed = owner.post(f"/api/v1/exams/{exam.pk}/attempts/").data["id"]
    practice = start_practice(student=users[0], unit=exam.template.unit, revisions=[correct.revision])
    for pk, expected in [(timed, None), (practice.pk, "Pop")]:
        url = f"/api/v1/attempts/{pk}/"
        assert owner.post(url + "submit/").status_code == 200
        assert owner.get(url + "result/").data["items"][0]["correct_answer"] == expected
    assert {entry["mode"] for entry in owner.get("/api/v1/me/attempts/").data} == {"practice", "exam"}
