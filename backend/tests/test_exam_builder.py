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
