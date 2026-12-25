import pytest
from apps.academics.models import Topic, Unit
from apps.exams.models import ExamTemplate, ExamVersion
from apps.questions.models import ChoiceOption, Question, QuestionRevision, RubricCriterion
from apps.staff_workspace.services import EXAM_PERMISSIONS
from django.core.exceptions import ValidationError
from django.test import override_settings

from .test_api import sample_exam_fixture, users_fixture  # noqa: F401
from .test_practice_bank import bank_fixture  # noqa: F401
from .test_staff_workspace import as_user, grant

ROOT = "/api/v1/staff/exams/"


@pytest.fixture
def builder(bank, users):
    student, unit, add = bank
    staff = users[1]
    staff.is_staff = True
    staff.save()
    for permission in EXAM_PERMISSIONS:
        grant(staff, *permission.split("."))
    mcq = add("Which structure is FIFO?")
    draft = {"unit_id": str(unit.pk), "title": "DSA mock", "duration_minutes": 45,
             "instructions": "Answer every question.", "show_explanations_after_submit": False,
             "revision_ids": [str(mcq.pk)]}
    return as_user(staff), draft, mcq


@override_settings(NICAT_STAFF_WORKSPACE_ENABLED=True)
def test_publication_order_and_immutability(builder, bank):
    client, draft, mcq = builder
    student, unit, _ = bank
    written = QuestionRevision.objects.create(question=Question.objects.create(topic=mcq.question.topic),
        kind="written", prompt="Explain queues.", max_marks=3, number=1, provenance="original_practice")
    RubricCriterion.objects.create(revision=written, description="Explain FIFO", max_marks=3, position=1)
    written.status, written.reviewed_by = "published", mcq.reviewed_by
    written.save()
    draft["revision_ids"].insert(0, str(written.pk))
    assert client.get("/api/v1/staff/overview/").data["permissions"]["exams"]
    assert client.get(ROOT + "units/").data == [{"id": str(unit.pk), "title": unit.title}]
    options = client.get(ROOT + f"units/{unit.pk}/").data
    assert {r["kind"] for r in options} == {"written", "single_choice"}
    assert "is_correct" not in str(options) and "Explain FIFO" not in str(options)
    response = client.post(ROOT + "publish/", draft, format="json")
    assert response.status_code == 201, response.data
    version = ExamVersion.objects.get(pk=response.data["id"])
    assert version.is_published and version.published_at and version.duration_seconds == 2700
    assert not version.show_explanations_after_submit
    assert response.data in student.get("/api/v1/exams/").data["results"]
    attempt = student.post(f"/api/v1/exams/{version.pk}/attempts/").data
    assert [q["prompt"] for q in attempt["questions"]] == [written.prompt, mcq.prompt]
    assert "Explain FIFO" not in str(attempt)
    assert student.get("/api/v1/practice/catalogue/").data["units"] == []
    version.duration_seconds = 60
    with pytest.raises(ValidationError):
        version.save()
    version.template.title = "Changed"
    with pytest.raises(ValidationError):
        version.template.save()
    item = version.items.first()
    item.version = ExamVersion.objects.create(template=version.template, number=2, duration_seconds=60)
    with pytest.raises(ValidationError):
        item.save()
    with pytest.raises(ValidationError):
        item.delete()


@override_settings(NICAT_STAFF_WORKSPACE_ENABLED=True)
def test_reject_invalid_drafts_without_partial_writes(builder, bank):
    client, draft, mcq = builder
    _, _, add = bank
    foreign = add("Foreign", topic=Topic.objects.create(unit=Unit.objects.create(title="Other", slug="other"),
                                                       title="Other"))
    duplicate = add("  WHICH structure is FIFO?  ")
    stale = add("Withdrawn")
    QuestionRevision.objects.filter(pk=stale.pk).update(status="draft")
    ids = draft["revision_ids"]
    for change in [{"title": " "}, {"duration_minutes": 0}, {"revision_ids": []},
                   {"revision_ids": ids * 2}, {"revision_ids": ids + [str(duplicate.pk)]},
                   {"revision_ids": [str(foreign.pk)]}, {"revision_ids": [str(stale.pk)]}]:
        assert client.post(ROOT + "publish/", draft | change, format="json").status_code == 400
    ChoiceOption.objects.filter(revision=mcq).update(is_correct=False)
    assert client.post(ROOT + "publish/", draft, format="json").status_code == 400
    assert not ExamTemplate.objects.filter(title=draft["title"]).exists()


def test_builder_permissions(builder, users):
    client, draft, _ = builder
    with override_settings(NICAT_STAFF_WORKSPACE_ENABLED=False):
        assert client.get(ROOT + "units/").status_code == 404
        assert client.post(ROOT + "publish/", draft, format="json").status_code == 404
    with override_settings(NICAT_STAFF_WORKSPACE_ENABLED=True):
        for is_staff in [False, True]:
            users[0].is_staff = is_staff
            denied = as_user(users[0])
            assert denied.get(ROOT + "units/").status_code == 403
            assert denied.post(ROOT + "publish/", draft, format="json").status_code == 403


@pytest.mark.parametrize("release", [True, False])
@override_settings(NICAT_STAFF_WORKSPACE_ENABLED=True)
def test_timed_attempt_through_last_written_review(builder, bank, users, release):
    """One objective answer and two written answers across the deadline."""
    from datetime import timedelta

    from apps.attempts.models import Attempt, Grade, GradeItem
    from django.utils import timezone

    publisher, draft, mcq = builder
    student, unit, add = bank
    marker = as_user(users[2])
    for prompt in ["Explain FIFO.", "Explain LIFO."]:
        written = QuestionRevision.objects.create(
            question=Question.objects.create(topic=mcq.question.topic), kind="written",
            prompt=prompt, max_marks=2, number=1, provenance="original_practice", explanation="Reviewed notes",
        )
        RubricCriterion.objects.create(revision=written, description="Private criterion", max_marks=2, position=1)
        written.status, written.reviewed_by = "published", mcq.reviewed_by
        written.save()
        draft["revision_ids"].append(str(written.pk))
    draft["show_explanations_after_submit"] = release
    exam = publisher.post(ROOT + "publish/", draft, format="json").data
    attempt = student.post(f"/api/v1/exams/{exam['id']}/attempts/").data
    root = f"/api/v1/attempts/{attempt['id']}/"
    assert attempt["deadline_at"] and attempt["mode"] == "exam"
    assert "Private criterion" not in str(attempt) and "correct_option_id" not in str(attempt)
    choice, first, second = attempt["questions"]
    path = root + f"responses/{choice['id']}/"
    selected = {"selected_option_id": choice["options"][0]["id"]}
    assert student.put(path, selected, format="json").status_code == 200
    for question in [first, second]:
        assert student.put(root + f"responses/{question['id']}/",
                           {"text_answer": "Saved text"}, format="json").status_code == 200

    # A copied prompt and the original revision must both stay outside new practice sessions.
    add("  WHICH   structure IS fifo? ")
    assert student.get("/api/v1/practice/catalogue/").data["units"] == []
    start = student.post("/api/v1/practice/sessions/", {"unit_id": str(unit.pk), "count": 1}, format="json")
    assert start.status_code == 409
    assert student.get(root + "result/").status_code == 409
    assert student.post(root + "retry/").status_code == 409
    denied = student.post(path + "check/", selected, format="json")
    assert denied.status_code == 409 and "correct_option_id" not in str(denied.data)

    Attempt.objects.filter(pk=attempt["id"]).update(deadline_at=timezone.now() - timedelta(seconds=1))
    late = student.put(root + f"responses/{first['id']}/", {"text_answer": "Late answer"}, format="json")
    assert late.status_code == 409
    recovered = student.get(root).data["questions"]
    assert recovered[1]["response"]["text_answer"] == "Saved text"
    assert all("feedback" not in q for q in recovered)
    for _ in range(2):
        assert student.post(root + "submit/").data["status"] == "grading_pending"
    assert Grade.objects.filter(attempt_id=attempt["id"]).count() == 1
    assert GradeItem.objects.filter(grade__attempt_id=attempt["id"]).count() == 3

    for question, marks in [(first, "1.00"), (second, "2.00")]:
        pending = student.get(root + "result/").data
        assert pending["exam_title"] == draft["title"]
        assert pending["status"] == "grading_pending" and pending["final_percentage"] is None
        assert all(not i["correct_answer"] and not i["explanation"] and not i["student_feedback"]
                   for i in pending["items"])
        item = GradeItem.objects.get(attempt_question_id=question["id"])
        review = f"/api/v1/review/grade-items/{item.pk}/mark/"
        body = {"marks_awarded": marks, "rationale": "Confidential marking note",
                "student_feedback": "Review the removal order."}
        assert student.post(review, body, format="json").status_code == 403
        assert marker.post(review, body, format="json").status_code == 200
        assert marker.post(review, body, format="json").status_code == 409

    assert student.post(root + "submit/").data["status"] == "graded_final"
    final = student.get(root + "result/").data
    assert final["exam_title"] == draft["title"]
    assert final["final_percentage"] == "80.00"
    assert final["items"][0]["correct_answer"] == ("Alpha" if release else None)
    assert final["items"][1]["explanation"] == ("Reviewed notes" if release else None)
    assert final["items"][1]["student_feedback"] == "Review the removal order."
    assert "Confidential marking note" not in str(final) and "Private criterion" not in str(final)
    assert student.post(root + "retry/").status_code == 409
    assert student.post(path + "check/", selected, format="json").status_code == 409
