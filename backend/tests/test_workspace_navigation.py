"""Regression tests for the student and staff pages on the one-reviewer workflow."""
from apps.document_intake.models import DocumentSubmission
from apps.question_generation.models import GeneratedQuestionCandidate
from django.core.management import call_command

from .test_document_intake import intake_fixture  # noqa: F401
from .test_upload_review import API, MCQ, URL, action, flow_fixture, upload  # noqa: F401


def test_navigation_follows_role_and_feature_flags(flow, settings):
    student, reviewer, *_ = flow
    settings.NICAT_AI_RECOMMENDATIONS_ENABLED = False
    settings.NICAT_AI_TUTOR_ENABLED = False
    settings.NICAT_AI_FOLLOWUPS_ENABLED = True
    me = "/api/v1/me/"
    profile = student.get(me).data["features"]
    assert profile["uploads"] and not profile["workspace"]
    assert not profile["revision"] and not profile["followups"]
    assert reviewer.get(me).data["features"]["workspace"]
    response = reviewer.get("/api/v1/staff/overview/").data
    assert response["permissions"]["review_questions"]
    assert not response["permissions"]["questions"]
    assert not response["permissions"]["marking"]
    assert "marking_pending" not in response["counts"]
    assert not any(response["archive"].values())
    settings.NICAT_STAFF_WORKSPACE_ENABLED = False
    assert not reviewer.get(me).data["features"]["workspace"]
    assert reviewer.get("/api/v1/staff/overview/").status_code == 404


def test_upload_progress_and_recent_decisions_are_role_specific(flow):
    student, reviewer, _, _, provider = flow
    provider.return_value = [MCQ, dict(MCQ, prompt="How does a queue serve its customers?")]
    key = upload(flow).data["id"]
    assert reviewer.get(API + "inbox/").data["scanning"] == 1
    call_command("nicat_process_uploads", once=True)
    first, second = GeneratedQuestionCandidate.objects.order_by("position")
    assert action(reviewer, first.pk, "approve").status_code == 200
    progress = student.get(URL).data["items"][0]
    assert progress["question_counts"] == {"pending": 1, "total": 2, "approved": 0, "published": 1, "declined": 0}
    assert progress["question_status"] == "review"
    assert first.prompt not in str(progress) and first.explanation not in str(progress)
    assert action(reviewer, second.pk, "reject").status_code == 200
    progress = student.get(URL).data["items"][0]
    assert progress["question_status"] == "published"
    assert progress["question_counts"]["declined"] == 1
    recent = reviewer.get(API + "inbox/").data["recent"]
    assert {row["state"] for row in recent} == {"imported", "rejected"}
    assert student.post(f"{URL}{key}/withdraw/").status_code == 200
    assert reviewer.get(API + "inbox/").data["recent"] == []
    assert student.get(URL).data["items"][0]["question_counts"] is None


def test_inbox_identifies_failed_extractions_without_disclosing_text(flow, monkeypatch):
    student, reviewer, _, _, provider = flow
    key = upload(flow).data["id"]

    def failed(*args):
        raise ValueError("unreadable")

    monkeypatch.setattr("apps.document_intake.services.extract_text", failed)
    call_command("nicat_process_uploads", once=True)
    data = reviewer.get(API + "inbox/").data
    assert data["total"] == 0 and data["scanning"] == 0
    problem = data["failed_uploads"][0]
    assert str(problem["id"]) == str(key) and problem["extraction_state"] == "error"
    assert set(problem) == {"id", "title", "extraction_state", "scan_state"}
    assert student.get(URL).data["items"][0]["state"] == DocumentSubmission.State.PROCESSING_ERROR
    provider.assert_not_called()
