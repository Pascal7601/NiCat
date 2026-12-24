"""The upload workflow uses the normal API, scanner boundary, worker and bank models."""
from unittest.mock import Mock

import pytest
from apps.academics.models import Topic, Unit
from apps.document_intake.models import DocumentSubmission
from apps.document_intake.services import process_one
from apps.question_generation.models import GeneratedQuestionCandidate, QuestionGenerationJob
from apps.question_generation.provider import GenerationProviderError
from apps.question_generation.services import process_job, review_version
from apps.questions.models import QuestionRevision
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command

from .test_document_intake import URL, as_user, intake_fixture  # noqa: F401

API = "/api/v1/question-generation/"
STEM = "Which data structure removes the oldest item first?"
QUOTE = "A queue removes items in first-in, first-out order."
TEXT = f"{STEM}\n{QUOTE}\nA stack removes the newest item first."
MCQ = dict(kind="mcq", prompt=STEM, options=["Queue", "Stack", "Tree", "Set"], correct_index=0,
           explanation="A queue serves the item that arrived first.", evidence_quote=QUOTE, rubric=[])


@pytest.fixture(name="flow")
def flow_fixture(intake, settings, monkeypatch):
    owner, other, _, _, _, _, data, directory = intake
    other.is_staff = True
    other.save()
    other.user_permissions.add(Permission.objects.get(codename="review_question_candidate"))
    settings.NICAT_DOCUMENT_PRIVATE_ROOT = directory
    settings.NICAT_DOCUMENT_INTAKE_ENABLED = settings.NICAT_STAFF_WORKSPACE_ENABLED = True
    settings.NICAT_QUESTION_GENERATION_ENABLED = settings.NICAT_QUESTION_AI_REMOTE_ENABLED = True
    settings.NICAT_QUESTION_AI_PROVIDER = "gemini"
    settings.NICAT_AI_MODEL = "test-model"
    scanner = Mock(return_value="clean")
    provider = Mock(return_value=[MCQ])
    monkeypatch.setattr("apps.document_intake.services.scan_with_clamav", scanner)
    monkeypatch.setattr("apps.question_generation.services.generate_questions", provider)
    return as_user(owner), as_user(other), {**data, "ai_consent_provider": "gemini"}, scanner, provider


def upload(flow, text=TEXT, **extra):
    student, _, data, *_ = flow
    fields = {**data, **extra, "file": SimpleUploadedFile("notes.txt", text.encode())}
    return student.post(URL, fields, format="multipart")


def action(client, pk, decision, **overrides):
    payload = {"action": decision}
    if decision == "approve":
        draft = GeneratedQuestionCandidate.objects.get(pk=pk)
        payload.update(topic_id=str(draft.job.topic_id), review_version=review_version(draft), review_confirmed=True)
    return client.post(f"{API}candidates/{pk}/action/", {**payload, **overrides}, format="json")


def test_one_reviewer_can_publish_without_any_preliminary_approval(flow):
    student, reviewer, _, scanner, provider = flow
    assert student.get(URL + "programmes/").data["ai_provider"] == "gemini"
    response = upload(flow)
    assert response.status_code == 201, response.data
    assert not provider.called and not QuestionGenerationJob.objects.exists()
    call_command("nicat_process_uploads", once=True)
    call_command("nicat_process_uploads", once=True)
    scanner.assert_called_once()
    provider.assert_called_once()
    assert provider.call_args.kwargs["mode"] == "notes"
    assert provider.call_args.kwargs["model_name"] == "test-model"
    doc = DocumentSubmission.objects.get()
    assert not doc.rights_reviewed_by_id and not doc.academic_reviewed_by_id
    assert doc.events.filter(action="ai_consent", actor=doc.student).exists()
    assert not QuestionRevision.objects.exists()
    assert student.get(API + "inbox/").status_code == 403
    history = student.get(URL).data["items"][0]
    assert history["question_status"] == "review" and "correct_index" not in history
    assert reviewer.get("/api/v1/staff/overview/").data["counts"]["questions_pending"] == 1
    item = reviewer.get(API + "inbox/").data["items"][0]
    assert action(student, item["id"], "approve").status_code == 403
    result = action(reviewer, item["id"], "approve")
    assert result.status_code == 200, result.data
    rev = QuestionRevision.objects.get()
    assert result.data["bank_revision_id"] == str(rev.pk)
    assert rev.status == "published" and rev.provenance == "ai_draft" and rev.explanation == MCQ["explanation"]
    assert rev.options.get(is_correct=True).text == "Queue"
    assert action(reviewer, item["id"], "approve").status_code == 409
    assert reviewer.get(API + "inbox/").data["total"] == 0
    assert student.get(URL).data["items"][0]["question_status"] == "published"
    assert upload(flow).status_code == 400
    assert QuestionRevision.objects.count() == 1


def test_paper_extracts_later_question_and_publishes_rubric(flow):
    student, reviewer, _, _, provider = flow
    prompt = "Compare queues and stacks with one example of each."
    text = "Instructions for this exam. " * 500 + "\nQUESTION 2\n" + prompt
    provider.side_effect = [[], [dict(kind="short", prompt=prompt, options=[], correct_index=None,
        explanation="Queues use FIFO, stacks use LIFO. Consider a printer queue and a stack of books.",
        evidence_quote=prompt, rubric=[{"criterion": "Explain FIFO", "marks": 2},
                                       {"criterion": "Explain LIFO with examples", "marks": 3}])]]
    result = upload(flow, text, document_type="licensed_paper", rights_basis="permission",
                    author_or_owner="Lecturer", rights_evidence="Course licence")
    assert result.status_code == 201, result.data
    call_command("nicat_process_uploads", once=True)
    assert provider.call_count == 2
    assert provider.call_args.kwargs["mode"] == "paper"
    assert prompt in provider.call_args.kwargs["source_text"]
    draft = GeneratedQuestionCandidate.objects.get()
    assert draft.validation_errors == []
    assert action(reviewer, draft.pk, "approve").status_code == 200
    rev = QuestionRevision.objects.get()
    assert rev.kind == "written" and rev.provenance == "past_paper"
    assert rev.source_reference.document.rights_status == "allowed"
    assert rev.rubric.count() == 2 and rev.max_marks == 5


def test_reviewer_can_fix_or_reject_without_essay_length_reason(flow):
    student, reviewer, _, _, provider = flow
    provider.return_value = [dict(MCQ, correct_index=8), dict(MCQ, prompt="What is the purpose of a stack?")]
    upload(flow)
    call_command("nicat_process_uploads", once=True)
    first, second = list(GeneratedQuestionCandidate.objects.order_by("position"))
    assert action(reviewer, first.pk, "approve").status_code == 409
    edit = reviewer.post(f"{API}candidates/{first.pk}/edit/", MCQ, format="json")
    assert edit.status_code == 200 and not edit.data["validation_errors"]
    assert action(reviewer, first.pk, "approve").status_code == 200
    assert action(reviewer, second.pk, "reject").status_code == 200
    assert QuestionRevision.objects.count() == 1
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.bank_revision_id == QuestionRevision.objects.get().pk
    assert second.bank_revision_id is None
    assert list(first.events.order_by("created_at").values_list("action", flat=True)) == [
        "edited", "approve", "imported",
    ]
    assert second.events.get().action == "reject"
    assert first.reviewed_by_id == second.reviewed_by_id
    assert not first.events.exclude(actor=first.reviewed_by).exists()
    assert not second.events.exclude(actor=first.reviewed_by).exists()


@pytest.mark.parametrize("scan", ["blocked", "error"])
def test_unsafe_upload_never_calls_ai(flow, scan):
    _, _, _, scanner, provider = flow
    scanner.return_value = scan
    upload(flow)
    call_command("nicat_process_uploads", once=True)
    assert not QuestionGenerationJob.objects.exists()
    provider.assert_not_called()


def test_scanner_outage_retries_original_only(flow):
    student, _, _, scanner, provider = flow
    scanner.side_effect = ["error", "clean"]
    assert upload(flow).status_code == 201
    call_command("nicat_process_uploads", once=True)
    assert student.get(URL).data["items"][0]["scan_state"] == "error"
    assert upload(flow).status_code == 400
    call_command("nicat_process_uploads", once=True)
    assert DocumentSubmission.objects.count() == 1
    provider.assert_called_once()
    assert GeneratedQuestionCandidate.objects.count() == 1


def test_legacy_upload_and_provider_change_do_not_send_text(flow, settings):
    student, reviewer, data, _, provider = flow
    assert upload(flow, ai_consent_provider="openai").status_code == 400
    assert upload(flow, permit_question_generation="false").status_code == 400
    assert upload(flow, document_type="licensed_paper").status_code == 400
    provider_name = data.pop("ai_consent_provider")
    old_id = upload(flow).data["id"]
    process_one(old_id)
    assert not QuestionGenerationJob.objects.exists()
    item = upload(flow, ai_consent_provider=provider_name)
    assert item.status_code == 201
    assert process_one(item.data["id"]) == "ready"
    settings.NICAT_QUESTION_AI_PROVIDER = "openai"
    assert process_job(QuestionGenerationJob.objects.get().pk) == "blocked"
    provider.assert_not_called()


def test_withdrawal_after_generation_blocks_publication(flow):
    student, reviewer, *_ = flow
    pk = upload(flow).data["id"]
    call_command("nicat_process_uploads", once=True)
    draft = GeneratedQuestionCandidate.objects.get()
    assert student.post(f"{URL}{pk}/withdraw/").status_code == 200
    assert action(reviewer, draft.pk, "approve").status_code == 409
    assert action(reviewer, draft.pk, "reject").status_code == 409
    assert reviewer.post(f"{API}candidates/{draft.pk}/edit/", MCQ, format="json").status_code == 409
    assert not draft.events.exists()
    assert reviewer.get(API + "inbox/").data["items"] == []
    assert not QuestionRevision.objects.exists()


def test_withdrawal_during_ai_discards_output(flow):
    student, _, _, _, provider = flow
    pk = upload(flow).data["id"]

    def withdraw(**kwargs):
        student.post(f"{URL}{pk}/withdraw/")
        return [MCQ]

    provider.side_effect = withdraw
    call_command("nicat_process_uploads", once=True)
    assert QuestionGenerationJob.objects.get().state == "blocked"
    assert not GeneratedQuestionCandidate.objects.exists()


def test_retry_and_transactional_publication(flow, monkeypatch, capsys):
    _, reviewer, _, _, provider = flow
    upload(flow)
    provider.side_effect = GenerationProviderError("Test error")
    call_command("nicat_process_uploads", once=True)
    job = QuestionGenerationJob.objects.get()
    assert job.state == "failed"
    output = capsys.readouterr()
    assert f"job={job.pk} document={job.document_id} failed" in output.out
    assert f"--retry {job.pk}" in output.err
    assert flow[0].get(URL).data["items"][0]["question_status"] == "failed"
    assert not GeneratedQuestionCandidate.objects.exists()
    provider.side_effect = None
    call_command("nicat_process_uploads", retry=str(job.pk))
    with pytest.raises(CommandError):
        call_command("nicat_process_uploads", retry=str(job.pk))
    call_command("nicat_process_uploads", once=True)
    assert provider.call_count == 2
    draft = GeneratedQuestionCandidate.objects.get()
    monkeypatch.setattr(QuestionRevision, "save", Mock(side_effect=RuntimeError("Simulated database error")))
    with pytest.raises(RuntimeError):
        action(reviewer, draft.pk, "approve")
    draft.refresh_from_db()
    assert draft.state == "draft" and not draft.events.exists()
    assert not QuestionRevision.objects.exists()


def test_student_with_staff_access_cannot_approve_own_upload(flow):
    student, _, _, _, _ = flow
    upload(flow)
    call_command("nicat_process_uploads", once=True)
    draft = GeneratedQuestionCandidate.objects.get()
    owner = draft.job.document.student
    owner.is_staff = True
    owner.save()
    owner.user_permissions.add(Permission.objects.get(codename="review_question_candidate"))
    staff = as_user(owner)
    assert staff.get(API + "inbox/").data["total"] == 0
    assert action(staff, draft.pk, "approve").status_code == 409
    assert action(staff, draft.pk, "reject").status_code == 409
    assert staff.post(f"{API}candidates/{draft.pk}/edit/", MCQ, format="json").status_code == 409
    assert not draft.events.exists()
    assert not QuestionRevision.objects.exists()


def test_gemini_gets_the_extraction_prompt_and_full_source(flow, monkeypatch):
    import json

    from apps.question_generation.provider import generate_questions
    from google import genai

    client = Mock()
    client.models.generate_content.return_value.text = json.dumps({"questions": [MCQ]})
    monkeypatch.setattr(genai, "Client", lambda **kwargs: client)
    monkeypatch.setenv("GEMINI_API_KEY", "unused-test-value")
    source = "x" * 6800 + STEM
    assert generate_questions(source_text=source, count=5, topic="DSA", kind="mixed",
                              difficulty="mixed", mode="paper") == [MCQ]
    request = client.models.generate_content.call_args.kwargs
    assert request["model"] == "test-model"
    assert "Extract only existing" in request["contents"] and STEM in request["contents"]
    assert "Generate new practice" not in request["contents"]


def test_paper_question_must_appear_in_source(flow):
    _, reviewer, _, _, provider = flow
    provider.return_value = [dict(MCQ, prompt="What is the colour of an orange?")]
    upload(flow, document_type="licensed_paper", rights_basis="permission", rights_evidence="Author consent")
    call_command("nicat_process_uploads", once=True)
    candidate = GeneratedQuestionCandidate.objects.get()
    assert "question_not_in_paper" in candidate.validation_errors
    assert action(reviewer, candidate.pk, "approve").status_code == 409
    assert not QuestionRevision.objects.exists()


def test_mock_upload_cannot_publish(flow, settings):
    _, reviewer, _, _, provider = flow
    settings.NICAT_QUESTION_AI_PROVIDER = "mock"
    upload(flow, ai_consent_provider="mock")
    call_command("nicat_process_uploads", once=True)
    candidate = GeneratedQuestionCandidate.objects.get()
    assert "mock_test_data" in candidate.validation_errors
    assert reviewer.post(f"{API}candidates/{candidate.pk}/edit/", MCQ, format="json").status_code == 409
    assert action(reviewer, candidate.pk, "approve").status_code == 409
    assert not QuestionRevision.objects.exists()


def test_reviewer_can_reach_later_drafts_without_deciding_earlier_ones(flow):
    student, reviewer, *_ = flow
    upload(flow)
    call_command("nicat_process_uploads", once=True)
    draft = GeneratedQuestionCandidate.objects.get()
    for position in range(2, 22):
        draft.pk = None
        draft.position = position
        draft.save(force_insert=True)

    page = API + "inbox/page/2/"
    assert student.get(page).status_code == 403
    first = reviewer.get(API + "inbox/").data
    last = reviewer.get(page).data
    assert first["total"] == 21 and len(first["items"]) == 20
    assert last["page"] == last["pages"] == 2
    assert [item["id"] for item in last["items"]] == [str(draft.pk)]
    assert action(reviewer, draft.pk, "reject").status_code == 200
    remaining = reviewer.get(page).data
    assert remaining["page"] == remaining["pages"] == 1
    assert remaining["items"] == first["items"]


def test_staff_without_review_permission_cannot_act(flow, intake):
    upload(flow)
    call_command("nicat_process_uploads", once=True)
    draft = GeneratedQuestionCandidate.objects.get()
    user = intake[1]
    user.user_permissions.clear()
    staff = as_user(user)
    assert staff.get(API + "inbox/").status_code == 403
    assert staff.post(f"{API}candidates/{draft.pk}/edit/", MCQ, format="json").status_code == 403
    for decision in ("approve", "reject"):
        assert action(staff, draft.pk, decision).status_code == 403
    assert not draft.events.exists()
    assert not QuestionRevision.objects.exists()


def test_one_upload_publishes_each_answer_under_its_own_topic(flow, intake):
    _, reviewer, _, _, provider = flow
    unit = intake[5]
    queues = Topic.objects.create(unit=unit, title="Queues")
    stacks = Topic.objects.create(unit=unit, title="Stacks")
    other = Topic.objects.create(unit=Unit.objects.create(title="Other", slug="other-test"), title="Other")
    provider.return_value = [MCQ, dict(
        MCQ, prompt="Which data structure removes the newest item first?", correct_index=1,
        explanation="A stack removes the newest item first.", evidence_quote="A stack removes the newest item first.",
    )]
    upload(flow)
    call_command("nicat_process_uploads", once=True)
    first, second = reviewer.get(API + "inbox/").data["items"]
    choices = {item["id"] for item in first["topics"]}
    assert {str(queues.pk), str(stacks.pk)} <= choices
    assert str(other.pk) not in choices
    assert action(reviewer, first["id"], "approve", topic_id=str(other.pk)).status_code == 409
    assert action(reviewer, first["id"], "approve", review_confirmed=False).status_code == 409
    url = f"{API}candidates/{first['id']}/action/"
    assert reviewer.post(url, {"action": "approve"}, format="json").status_code == 409
    assert not QuestionRevision.objects.exists()
    for item, topic, answer in [(first, queues, "Queue"), (second, stacks, "Stack")]:
        response = reviewer.post(f"{API}candidates/{item['id']}/action/", {
            "action": "approve", "topic_id": str(topic.pk),
            "review_confirmed": True, "review_version": item["review_version"],
        }, format="json")
        assert response.status_code == 200, response.data
        rev = QuestionRevision.objects.get(pk=response.data["bank_revision_id"])
        assert rev.question.topic == topic
        assert rev.options.get(is_correct=True).text == answer
        assert rev.explanation == item["explanation"]
        assert str(topic.pk) in rev.generation_candidate.events.get(action="approve").note
    assert QuestionRevision.objects.count() == 2
    assert QuestionGenerationJob.objects.get().topic.title == "General revision"


def test_changed_answer_or_missing_permission_prevents_publication(flow):
    _, reviewer, *_ = flow
    upload(flow, document_type="licensed_notes", rights_basis="permission", rights_evidence="Course licence")
    call_command("nicat_process_uploads", once=True)
    item = reviewer.get(API + "inbox/").data["items"][0]
    pk = item["id"]
    updated = dict(MCQ, explanation="Queues remove the oldest entry before newer entries.")
    assert reviewer.post(f"{API}candidates/{pk}/edit/", updated, format="json").status_code == 200
    assert action(reviewer, pk, "approve", review_version=item["review_version"]).status_code == 409
    DocumentSubmission.objects.update(rights_evidence="")
    assert action(reviewer, pk, "approve").status_code == 409
    assert not QuestionRevision.objects.exists()


@pytest.mark.parametrize("change", [{"explanation": ""}, {"options": ["A", "a", "B", "C"]}])
def test_approval_revalidates_answer_even_if_stored_flags_are_empty(flow, change):
    _, reviewer, *_ = flow
    upload(flow)
    call_command("nicat_process_uploads", once=True)
    GeneratedQuestionCandidate.objects.update(validation_errors=[], **change)
    assert action(reviewer, GeneratedQuestionCandidate.objects.get().pk, "approve").status_code == 409
    assert not QuestionRevision.objects.exists()


def test_withdrawing_upload_removes_question_from_future_practice(flow):
    student, reviewer, *_ = flow
    pk = upload(flow).data["id"]
    call_command("nicat_process_uploads", once=True)
    draft = GeneratedQuestionCandidate.objects.get()
    assert action(reviewer, draft.pk, "approve").status_code == 200
    start = "/api/v1/practice/sessions/"
    payload = {"unit_id": str(draft.job.document.unit_id), "count": 1}
    first = student.post(start, payload, format="json")
    assert first.status_code == 201, first.data
    assert first.data["questions"][0]["prompt"] == STEM
    assert student.post(f"{URL}{pk}/withdraw/").status_code == 200
    assert student.get("/api/v1/practice/catalogue/").data["units"] == []
    assert student.post(start, payload, format="json").data["code"] == "empty_pool"
