"""Use synthetic data only. The academic practice pack stays outside Git."""
import json
import sys
from io import StringIO

import pytest
from apps.academics.management.commands.audit_pilot import assess, inventory
from apps.accounts.models import User
from apps.exams.models import ExamQuestion
from apps.questions.models import QuestionRevision
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APIClient


@pytest.fixture
def pack():
    return {"dataset": "nicat-ecommerce-practice-v1", "questions": [
        {"id": f"EC-{i:02}", "topic": f"Group {i % 5}", "prompt": f"Synthetic item {i}",
         "options": ["A", "B", "C", "D"], "answer": "ABCD"[i % 4], "explanation": f"Reason {i}"}
        for i in range(1, 39)
    ]}


def load(monkeypatch, pack, reviewer=None):
    monkeypatch.setattr(sys, "stdin", StringIO(json.dumps(pack)))
    call_command("seed_ecommerce_practice", publish=bool(reviewer), reviewer_email=reviewer.email if reviewer else "")


@pytest.mark.django_db
def test_staging_and_publication(monkeypatch, pack):
    call_command("seed_pilot_catalogue")
    call_command("seed_subject_pilots", unit="ecommerce")
    reviewer = User.objects.create_superuser("reviewer@example.test", None)
    student = User.objects.create_user("learner@example.test", None)
    client = APIClient()
    client.force_authenticate(user=student)
    with pytest.raises(CommandError, match="Stage all drafts"):
        load(monkeypatch, pack, reviewer)
    load(monkeypatch, pack)
    load(monkeypatch, pack)
    assert QuestionRevision.objects.count() == 50
    assert not client.get("/api/v1/practice/catalogue/").data["units"]
    with pytest.raises(CommandError, match="staff reviewer"):
        load(monkeypatch, pack, student)
    last = pack["questions"][-1]
    original = last["answer"]
    last["answer"] = next(label for label in last["options"] if label != original)
    with pytest.raises(CommandError, match="differs"):
        load(monkeypatch, pack, reviewer)
    assert not QuestionRevision.objects.filter(status="published").exists()
    last["answer"] = original
    load(monkeypatch, pack, reviewer)
    load(monkeypatch, pack, reviewer)
    report = inventory()
    assess(report, None)
    assert report["reviewed_unique"] == report["explanations"]["unchecked"] == 38
    assert ExamQuestion.objects.filter(revision__status="draft").count() == 12
    unit, = client.get("/api/v1/practice/catalogue/").data["units"]
    assert unit["count"] == 38 and len(unit["topics"]) == 5
    response = client.post("/api/v1/practice/sessions/", {"unit_id": unit["id"], "count": 38}, format="json")
    assert response.status_code == 201 and len(response.data["questions"]) == 38
    assert "correct_option_id" not in str(response.data) and "explanation" not in str(response.data)


@pytest.mark.django_db
def test_reject_overlapping_or_invalid_pack(monkeypatch, pack):
    call_command("seed_subject_pilots", unit="ecommerce")
    last = pack["questions"][-1]
    last["prompt"] = "  " + ExamQuestion.objects.first().revision.prompt.swapcase()
    with pytest.raises(CommandError, match="already exists"):
        load(monkeypatch, pack)
    last["prompt"] = pack["questions"][0]["prompt"]
    with pytest.raises(CommandError, match="duplicates"):
        load(monkeypatch, pack)
    last["prompt"] = "Unique"
    last["options"][1] = " a "
    with pytest.raises(CommandError, match="invalid"):
        load(monkeypatch, pack)
    assert QuestionRevision.objects.count() == 12
