"""Performance derives from stored grades and never mixes students or modes."""
import pytest
from apps.attempts.models import Attempt, AttemptQuestion, Grade, GradeItem
from apps.attempts.services import save_response, start_attempt, start_practice, submit_attempt
from apps.study_coach.services import revision_recommendations
from rest_framework.test import APIClient

from .test_api import sample_exam_fixture, users_fixture  # noqa: F401

URL = "/api/v1/me/performance/"
HISTORY = "/api/v1/me/attempts/"


def finish(student, sample_exam, *, practice=False, correct=True):
    exam, answer, _, _ = sample_exam
    if practice:
        attempt = start_practice(student=student, unit=exam.template.unit, revisions=[answer.revision])
    else:
        attempt = start_attempt(student=student, exam=exam)
    if correct:
        save_response(student=student, attempt_id=attempt.pk, question_id=attempt.questions.get().pk,
                      selected_option_id=answer.pk, text_answer="")
    return submit_attempt(student=student, attempt_id=attempt.pk)


def test_performance_is_private_and_empty_without_grades(users, sample_exam):
    client = APIClient()
    assert client.get(URL).status_code == 401
    finish(users[1], sample_exam)
    client.force_authenticate(user=users[0])
    assert client.get(HISTORY).json() == []
    response = client.get(URL, {"student": str(users[1].pk)}).json()
    assert set(response) == {"practice", "exam"}
    for row in response.values():
        assert row["attempts"] == 0 and row["percentage"] is None and row["topics"] == []


def test_weighted_scores_history_and_revision_by_mode(users, sample_exam, django_assert_num_queries):
    student = users[0]
    client = APIClient()
    client.force_authenticate(user=student)
    finish(users[1], sample_exam)
    finish(student, sample_exam, practice=True)
    missed = finish(student, sample_exam, practice=True, correct=False)
    # A historical one-mark question alongside the two-mark correct one.
    Grade.objects.filter(attempt=missed).update(scored_possible_marks=1)
    GradeItem.objects.filter(grade__attempt=missed).update(possible_marks=1)
    exam = finish(student, sample_exam, correct=False)
    with django_assert_num_queries(2):
        result = client.get(URL).json()
    assert result["exam"]["percentage"] == "0.00"
    assert result["exam"]["attempts"] == 1
    assert result["exam"]["topics"][0]["questions"] == 1
    practice = result["practice"]
    assert practice["percentage"] == "66.67" and practice["attempts"] == 2
    topic = sample_exam[1].revision.question.topic
    assert practice["topics"] == [{
        "unit_id": str(topic.unit_id), "topic_id": str(topic.pk), "topic": "Stacks",
        "questions": 2, "awarded_marks": "2.00", "possible_marks": "3.00", "percentage": "66.67",
    }]
    history = client.get(HISTORY).json()
    assert len(history) == 3
    assert history[0]["id"] == str(exam.pk) and history[0]["final_percentage"] == "0.00"
    assert history[-1]["final_percentage"] == "100.00"
    rows = revision_recommendations(student=student)["recommendations"]
    assert [(r["mode"], r["percentage"]) for r in rows] == [("exam", 0), ("practice", 66.67)]


def test_incomplete_results_remain_visible_without_scores(users, sample_exam):
    student = users[0]
    client = APIClient()
    client.force_authenticate(user=student)
    start_attempt(student=student, exam=sample_exam[0])
    pending = finish(student, sample_exam)
    Attempt.objects.filter(pk=pending.pk).update(state=Attempt.State.GRADING_PENDING)
    Grade.objects.filter(attempt=finish(student, sample_exam)).update(finalized_at=None)
    Grade.objects.filter(attempt=finish(student, sample_exam)).update(final_percentage=None)
    history = client.get(HISTORY).json()
    assert len(history) == 4 and all(row["final_percentage"] is None for row in history)
    assert client.get(URL).json()["exam"]["attempts"] == 0
    assert revision_recommendations(student=student)["recommendations"] == []


@pytest.mark.parametrize("change", [{"marks_awarded": None}, {"possible_marks": 0},
                                    {"status": GradeItem.Status.PENDING}])
def test_unscored_items_do_not_create_topic_evidence(users, sample_exam, change):
    client = APIClient()
    client.force_authenticate(user=users[0])
    attempt = finish(users[0], sample_exam)
    GradeItem.objects.filter(grade__attempt=attempt).update(**change)
    row = client.get(URL).json()["exam"]
    assert row["topics"] == []
    assert row["percentage"] == "100.00"  # official grade remains authoritative


def test_revision_counts_the_whole_sample_beyond_500_items(users, sample_exam):
    student = users[0]
    attempt = finish(student, sample_exam)
    original = attempt.questions.get()
    questions = AttemptQuestion.objects.bulk_create([
        AttemptQuestion(attempt=attempt, revision=original.revision, position=i,
                        public_snapshot={}, private_key_snapshot={}, possible_marks=1)
        for i in range(2, 502)
    ])
    GradeItem.objects.bulk_create([
        GradeItem(grade_id=attempt.grade.pk, attempt_question=q, status=GradeItem.Status.FINAL,
                  marks_awarded=0, possible_marks=1) for q in questions
    ])
    Grade.objects.filter(attempt=attempt).update(scored_possible_marks=502, final_percentage="0.40")
    row, = revision_recommendations(student=student)["recommendations"]
    assert row["questions"] == 501 and row["possible_marks"] == "502.00"
    assert row["percentage"] == 0.4
