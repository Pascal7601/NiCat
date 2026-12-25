"""Public practice routes only return counts and the student's own public snapshots."""
import pytest
from apps.academics.models import Topic, Unit
from apps.attempts.models import Attempt
from apps.exams.models import ExamQuestion, ExamTemplate, ExamVersion
from apps.questions.models import ChoiceOption, Question, QuestionRevision
from apps.resources.models import SourceDocument, SourceReference
from rest_framework.test import APIClient

from .test_api import sample_exam_fixture, users_fixture  # noqa: F401

CATALOGUE = "/api/v1/practice/catalogue/"
START = "/api/v1/practice/sessions/"


@pytest.fixture(name="bank")
def bank_fixture(users, sample_exam):
    exam, correct, *_ = sample_exam
    unit = exam.template.unit
    client = APIClient()
    client.force_authenticate(user=users[0])

    def add(prompt, topic=None, question=None, number=1, source=None):
        revision = QuestionRevision.objects.create(
            question=question or Question.objects.create(topic=topic or correct.revision.question.topic),
            number=number, prompt=prompt, kind="single_choice", max_marks=1,
            provenance="past_paper" if source else "original_practice", source_reference=source,
            explanation="Private explanation for testing.",
        )
        for index, text in enumerate(["Alpha", "Beta"], 1):
            ChoiceOption.objects.create(revision=revision, position=index, text=text, is_correct=index == 1)
        revision.reviewed_by = users[2]
        revision.status = "published"
        revision.save()
        return revision

    return client, unit, add


def test_distinct_latest_questions_filtered_by_unit_and_topic(bank, users):
    client, unit, add = bank
    first = add("Obsolete wording")
    add("Updated wording", question=first.question, number=2)
    add("  UPDATED   wording ")
    topic = Topic.objects.create(unit=unit, title="Queues")
    add("Queue operations", topic=topic)
    other = Unit.objects.create(title="Algebra", slug="algebra-test")
    elsewhere = Topic.objects.create(unit=other, title="Matrices")
    add("Matrix operations", topic=elsewhere)
    catalogue = client.get(CATALOGUE)
    assert catalogue.status_code == 200
    assert {item["id"]: item["count"] for item in catalogue.data["units"]} == {str(unit.pk): 2, str(other.pk): 1}
    assert "Alpha" not in str(catalogue.data) and "Queue operations" not in str(catalogue.data)
    request = {"unit_id": str(unit.pk), "count": 2}
    result = client.post(START, request, format="json")
    assert result.status_code == 201, result.data
    assert result.data["mode"] == "practice" and result.data["deadline_at"] is None
    assert Attempt.objects.get().student == users[0]
    questions = result.data["questions"]
    assert len(questions) == 2
    assert {" ".join(q["prompt"].lower().split()) for q in questions} == {"updated wording", "queue operations"}
    for secret in ["is_correct", "correct_option_id", "explanation", "revision_id", "private_key_snapshot"]:
        assert secret not in str(result.data)
    request.update(topic_id=str(topic.pk))
    shortage = client.post(START, request, format="json")
    assert shortage.status_code == 409 and shortage.data["available"] == 1
    assert shortage.data["code"] == "insufficient_questions" and Attempt.objects.count() == 1
    request["count"] = 1
    result = client.post(START, request, format="json")
    assert [q["prompt"] for q in result.data["questions"]] == ["Queue operations"]
    assert client.post(START, dict(request, topic_id=str(elsewhere.pk)), format="json").status_code == 400


def test_exam_drafts_restricted_sources_and_invalid_questions_are_excluded(bank, sample_exam):
    client, unit, add = bank
    _, correct, *_ = sample_exam
    add("  WHICH stack operation removes an ITEM? ")
    add("New revision of exam question", question=correct.revision.question, number=2)
    draft = ExamVersion.objects.create(template=ExamTemplate.objects.create(unit=unit, title="Draft"),
                                       number=1, duration_seconds=900)
    ExamQuestion.objects.create(version=draft, revision=add("Reserved"), position=1)
    inactive = add("Inactive")
    Question.objects.filter(pk=inactive.question_id).update(is_active=False)
    for change in [dict(status="draft"), dict(reviewed_by=None), dict(kind="written"),
                   dict(explanation=" "), dict(provenance="ai_draft")]:
        QuestionRevision.objects.filter(pk=add(str(change)).pk).update(**change)
    ChoiceOption.objects.filter(revision=add("No valid key")).update(is_correct=False)
    document = SourceDocument.objects.create(unit=unit, title="Licence", source_kind="past_exam",
                                             rights_status="allowed")
    add("Restricted", source=SourceReference.objects.create(document=document))
    SourceDocument.objects.filter(pk=document.pk).update(rights_status="restricted")
    assert client.get(CATALOGUE).data["units"] == []
    response = client.post(START, {"unit_id": str(unit.pk), "count": 1}, format="json")
    assert response.status_code == 409
    assert response.data["code"] == "empty_pool" and response.data["available"] == 0
    assert not Attempt.objects.exists()


def test_only_authenticated_server_selection(bank):
    client, unit, add = bank
    revision = add("Eligible")
    request = {"unit_id": str(unit.pk), "count": 1}
    assert APIClient().get(CATALOGUE).status_code in (401, 403)
    assert APIClient().post(START, request, format="json").status_code in (401, 403)
    for change in [dict(count=0), dict(count=51), dict(unit_id="bad"), dict(topic_id="bad"),
                   dict(revision_ids=[str(revision.pk)]), dict(mode="exam")]:
        assert client.post(START, request | change, format="json").status_code == 400
    assert not Attempt.objects.exists()


def test_recheck_after_selection_rolls_back_if_question_is_retired(bank, monkeypatch):
    client, unit, add = bank
    revision = add("Available when counted")

    def retire(ids, count):
        Question.objects.filter(pk=revision.question_id).update(is_active=False)
        return ids

    monkeypatch.setattr("apps.attempts.practice.sample", retire)
    response = client.post(START, {"unit_id": str(unit.pk), "count": 1}, format="json")
    assert response.status_code == 409 and response.data["code"] == "attempt_conflict"
    assert not Attempt.objects.exists()


@pytest.mark.parametrize("choice", [0, 1])
def test_check_locks_only_selected_question_and_restores_frozen_feedback(bank, users, choice):
    client, unit, add = bank
    add("First prompt")
    add("Second prompt")
    data = client.post(START, {"unit_id": str(unit.pk), "count": 2}, format="json").data
    root = f"/api/v1/attempts/{data['id']}/"
    first, second = data["questions"]
    save = root + f"responses/{first['id']}/"
    check = save + "check/"
    selected = {"selected_option_id": first["options"][choice]["id"]}
    alternate = {"selected_option_id": first["options"][1-choice]["id"]}
    assert client.post(check, selected, format="json").status_code == 409
    assert client.put(save, selected, format="json").status_code == 200
    other = APIClient()
    other.force_authenticate(user=users[1])
    assert other.post(check, selected, format="json").status_code == 404
    assert APIClient().post(check, selected, format="json").status_code in (401, 403)
    for invalid in [{}, {"selected_option_id": None}, {"selected_option_id": second["options"][0]["id"]}]:
        assert client.post(check, invalid, format="json").status_code == 400
    assert client.post(check, alternate, format="json").status_code == 409
    assert "feedback" not in client.get(root).data["questions"][0]
    # Maintenance to the live bank cannot change an existing session's answer or explanation.
    QuestionRevision.objects.filter(question__topic__unit=unit).update(explanation="Changed")
    ChoiceOption.objects.filter(pk=first["options"][0]["id"]).update(text="Changed", is_correct=False)
    result = client.post(check, selected, format="json")
    assert result.status_code == 200, result.data
    feedback = result.data
    assert feedback["checked_at"]
    assert feedback["is_correct"] is (choice == 0)
    assert feedback["selected_option_id"] == selected["selected_option_id"]
    assert feedback["correct_option_id"] == first["options"][0]["id"]
    assert feedback["correct_answer"] == "Alpha"
    assert feedback["explanation"] == "Private explanation for testing."
    assert client.post(check, selected, format="json").data == feedback
    assert client.post(check, alternate, format="json").status_code == 409
    for update in [alternate, {"selected_option_id": None}]:
        assert client.put(save, update, format="json").status_code == 409
    resumed = client.get(root).data["questions"]
    assert resumed[0]["feedback"] == feedback
    assert "feedback" not in resumed[1] and "private_key_snapshot" not in str(resumed)
    assert client.get(root + "result/").status_code == 409
    second_save = root + f"responses/{second['id']}/"
    assert client.put(second_save, {"selected_option_id": second["options"][0]["id"]}, format="json").status_code == 200
    assert client.post(root + "submit/").status_code == 200
    assert client.post(check, selected, format="json").status_code == 409
    assert client.get(root + "result/").data["final_percentage"] == ("100.00" if choice == 0 else "50.00")


def test_check_rejects_exam_and_question_from_another_session(bank, sample_exam):
    client, unit, add = bank
    exam, correct, *_ = sample_exam
    timed = client.post(f"/api/v1/exams/{exam.pk}/attempts/").data
    path = f"/api/v1/attempts/{timed['id']}/responses/{timed['questions'][0]['id']}/"
    payload = {"selected_option_id": str(correct.pk)}
    assert client.put(path, payload, format="json").status_code == 200
    result = client.post(path + "check/", payload, format="json")
    assert result.status_code == 409 and "correct_option_id" not in str(result.data)
    assert client.put(path, {"selected_option_id": None}, format="json").status_code == 200
    add("Practice prompt")
    practice = client.post(START, {"unit_id": str(unit.pk), "count": 1}, format="json").data
    mixed = path.replace(timed["id"], practice["id"]) + "check/"
    assert client.post(mixed, payload, format="json").status_code == 404


def test_summary_retry_preserves_grade_and_rechecks_eligibility(bank, users, sample_exam):
    client, unit, add = bank
    for prompt in ["Right", "Wrong", "Skipped", "Retired"]:
        add(prompt)
    original = client.post(START, {"unit_id": str(unit.pk), "count": 4}, format="json").data
    root = f"/api/v1/attempts/{original['id']}/"
    assert client.post(root + "retry/").status_code == 409
    for q in original["questions"]:
        if q["prompt"] in {"Right", "Wrong"}:
            answer = q["options"][int(q["prompt"] == "Wrong")]["id"]
            path = root + f"responses/{q['id']}/"
            assert client.put(path, {"selected_option_id": answer}, format="json").status_code == 200
            assert client.post(path + "check/", {"selected_option_id": answer}, format="json").status_code == 200
    assert client.post(root + "submit/").status_code == 200
    result = client.get(root + "result/").data
    assert result["practice_summary"] == {"title": f"Practice · {unit.title}", "correct": 1,
                                          "incorrect": 1, "unanswered": 2, "retry_count": 3}
    assert result["final_percentage"] == "25.00"
    review = {i["prompt"]: i for i in result["items"]}
    assert review["Wrong"]["selected_answer"] == "Beta"
    assert review["Wrong"]["correct_answer"] == "Alpha"
    assert review["Skipped"]["selected_answer"] is None
    assert review["Skipped"]["outcome"] == "unanswered"
    other = APIClient()
    other.force_authenticate(user=users[1])
    assert other.post(root + "retry/").status_code == 404
    assert client.post(root + "retry/", {"ids": ["anything"]}, format="json").status_code == 400
    QuestionRevision.objects.filter(prompt="Retired").update(status="draft")
    retry = client.post(root + "retry/")
    assert retry.status_code == 201, retry.data
    assert retry.data["id"] != original["id"]
    assert {q["prompt"] for q in retry.data["questions"]} == {"Wrong", "Skipped"}
    assert all(not q.get("response") and "feedback" not in q for q in retry.data["questions"])
    assert "correct_answer" not in str(retry.data)
    assert client.post(f"/api/v1/attempts/{retry.data['id']}/submit/").status_code == 200
    result["practice_summary"]["retry_count"] = 2
    assert client.get(root + "result/").data == result
    QuestionRevision.objects.filter(prompt__in=["Wrong", "Skipped"]).update(status="draft")
    assert client.post(root + "retry/").status_code == 409
    exam = client.post(f"/api/v1/exams/{sample_exam[0].pk}/attempts/").data
    assert client.post(f"/api/v1/attempts/{exam['id']}/retry/").status_code == 409


def test_perfect_practice_has_no_retry(bank):
    client, unit, add = bank
    add("Perfect")
    data = client.post(START, {"unit_id": str(unit.pk), "count": 1}, format="json").data
    root = f"/api/v1/attempts/{data['id']}/"
    q = data["questions"][0]
    client.put(root + f"responses/{q['id']}/", {"selected_option_id": q["options"][0]["id"]}, format="json")
    client.post(root + "submit/")
    result = client.get(root + "result/").data
    assert result["final_percentage"] == "100.00"
    assert result["practice_summary"]["retry_count"] == 0
    assert client.post(root + "retry/").status_code == 409
    assert Attempt.objects.count() == 1
