"""Student-only REST API: no private snapshots in payloads."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Case, When
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.common.openapi import documented, schema_serializer

from apps.analytics.services import FINAL_SCORE, performance
from apps.exams.models import ExamVersion

from .models import Attempt, AttemptQuestion, Grade, StudentResponse
from .practice import MAX_COUNT, PoolShortage, catalogue, practice_summary, retry_missed, select_practice
from .serializers import CheckPracticeAnswerSerializer, PracticeSerializer, SaveResponseSerializer
from .services import (
    AttemptConflict,
    check_practice_answer,
    checked_feedback,
    save_response,
    start_attempt,
    submit_attempt,
)


def safe_error(exc):
    if isinstance(exc, (Attempt.DoesNotExist, AttemptQuestion.DoesNotExist)):
        return Response({"code": "not_found", "message": "Not found"}, status=404)
    if isinstance(exc, AttemptConflict):
        return Response({"code": "attempt_conflict", "message": str(exc)}, status=409)
    if isinstance(exc, DjangoValidationError):
        return Response({"code": "validation_error", "message": "; ".join(exc.messages)}, status=400)
    raise exc


def student_attempt(attempt_id, student):
    return get_object_or_404(Attempt.objects.select_related("exam_version__template", "practice_unit"), id=attempt_id, student=student)


def attempt_payload(attempt):
    parts = AttemptQuestion.objects.filter(attempt=attempt).order_by("position")
    responses = {r.attempt_question_id: r for r in StudentResponse.objects.filter(attempt_question__attempt=attempt)}
    questions = []
    for item in parts:
        response = responses.get(item.pk)
        question = {"id": str(item.pk), "position": item.position, **item.public_snapshot, "response": None}
        if response:
            question["response"] = {
                "selected_option_id": str(response.selected_option_id) if response.selected_option_id else None,
                "text_answer": response.text_answer,
            }
            if attempt.mode == Attempt.Mode.PRACTICE and response.checked_at:
                question["feedback"] = checked_feedback(item, response)
        questions.append(question)
    return {
        "id": str(attempt.id),
        "mode": attempt.mode, "exam_title": attempt.title,
        "status": attempt.state,
        "started_at": attempt.started_at.isoformat(), "deadline_at": attempt.deadline_at.isoformat() if attempt.deadline_at else None,
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "questions": questions,
    }


@documented(operation_id="practice_answer_check", description="Lock a saved practice choice and return feedback for that question only.", request=CheckPracticeAnswerSerializer, responses={200: schema_serializer("PracticeAnswerFeedback", {"question_id": serializers.UUIDField(required=False), "is_correct": serializers.BooleanField(required=False), "feedback": serializers.CharField(required=False, allow_blank=True), "explanation": serializers.CharField(required=False, allow_blank=True), "correct_option_id": serializers.UUIDField(required=False, allow_null=True)})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def check_answer(request, attempt_id, question_id):
    """Lock a saved practice choice and return feedback for this question only."""
    serializer = CheckPracticeAnswerSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        feedback = check_practice_answer(
            attempt_id=attempt_id, student=request.user, question_id=question_id,
            selected_option_id=serializer.validated_data["selected_option_id"],
        )
    except (Attempt.DoesNotExist, AttemptQuestion.DoesNotExist, AttemptConflict, DjangoValidationError) as exc:
        return safe_error(exc)
    return Response(feedback)


@documented(operation_id="exam_attempt_begin", description="Start an authenticated student's attempt for a published exam.", request=None, responses={201: schema_serializer("AttemptSession", {"id": serializers.UUIDField(), "mode": serializers.CharField(), "exam_title": serializers.CharField(), "status": serializers.CharField(), "started_at": serializers.DateTimeField(), "deadline_at": serializers.DateTimeField(allow_null=True), "submitted_at": serializers.DateTimeField(allow_null=True), "questions": serializers.ListField(child=serializers.JSONField())})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def begin(request, exam_id):
    exam = get_object_or_404(ExamVersion.objects.filter(is_published=True,template__is_active=True), id=exam_id)
    try:
        attempt = start_attempt(exam=exam, student=request.user)
    except AttemptConflict as exc:
        return safe_error(exc)
    return Response(attempt_payload(attempt), status=status.HTTP_201_CREATED)


@documented(operation_id="attempt_retrieve", description="Retrieve the authenticated student's own attempt and public question snapshots.", request=None, responses={200: schema_serializer("AttemptDetail", {"id": serializers.UUIDField(), "mode": serializers.CharField(), "exam_title": serializers.CharField(), "status": serializers.CharField(), "started_at": serializers.DateTimeField(), "deadline_at": serializers.DateTimeField(allow_null=True), "submitted_at": serializers.DateTimeField(allow_null=True), "questions": serializers.ListField(child=serializers.JSONField())})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detail(request, attempt_id):
    return Response(attempt_payload(student_attempt(attempt_id, request.user)))


@documented(operation_id="attempt_response_save", description="Save the authenticated student's response to one question in an active attempt.", request=SaveResponseSerializer, responses={200: schema_serializer("AttemptResponseSaved", {"saved_at": serializers.DateTimeField()})})
@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def save(request, attempt_id, question_id):
    serializer = SaveResponseSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        saved = save_response(attempt_id=attempt_id, question_id=question_id, student=request.user,
            selected_option_id=serializer.validated_data.get("selected_option_id"),
            text_answer=serializer.validated_data.get("text_answer", ""))
    except (Attempt.DoesNotExist, AttemptQuestion.DoesNotExist, AttemptConflict, DjangoValidationError) as exc:
        return safe_error(exc)
    return Response({"saved_at": saved.saved_at.isoformat()})


@documented(operation_id="attempt_submit", description="Submit an active attempt and return its result resource URL.", request=None, responses={200: schema_serializer("AttemptSubmitted", {"id": serializers.UUIDField(), "status": serializers.CharField(), "result_url": serializers.CharField()})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def submit(request, attempt_id):
    try:
        attempt = submit_attempt(attempt_id=attempt_id, student=request.user)
    except (Attempt.DoesNotExist, AttemptConflict) as exc:
        return safe_error(exc)
    return Response({"id": str(attempt.id), "status": attempt.state, "result_url": f"/api/v1/attempts/{attempt.id}/result/"})


@documented(operation_id="attempt_result_retrieve", description="Retrieve marks and released feedback for the authenticated student's submitted attempt.", request=None, responses={200: schema_serializer("AttemptResult", {"attempt_id": serializers.UUIDField(), "exam_title": serializers.CharField(), "status": serializers.CharField(), "scored_marks": serializers.CharField(), "scored_possible_marks": serializers.CharField(), "ungraded_possible_marks": serializers.CharField(), "final_percentage": serializers.CharField(allow_null=True), "items": serializers.ListField(child=serializers.JSONField()), "practice_summary": serializers.JSONField(required=False)})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def result(request, attempt_id):
    attempt = student_attempt(attempt_id, request.user)
    grade = Grade.objects.filter(attempt=attempt).first()
    if not grade:
        return Response({"code": "not_submitted", "message": "Submit the attempt first"}, status=409)
    items = list(grade.items.select_related("attempt_question__response").order_by("attempt_question__position"))
    # Withhold all explanations until every written response has been marked.
    # This prevents leakage of expected answers while review is pending.
    reveal = attempt.explanations_released
    def correct_option_text(item):
        if not reveal or item.attempt_question.public_snapshot["kind"] != "single_choice":
            return None
        correct_id = item.attempt_question.private_key_snapshot.get("correct_option_id")
        return next((x["text"] for x in item.attempt_question.public_snapshot.get("options", [])
                     if x["id"] == correct_id), None)
    payload = {"attempt_id": str(attempt.id), "exam_title": attempt.title, "status": attempt.state,
        "scored_marks": str(grade.scored_marks), "scored_possible_marks": str(grade.scored_possible_marks),
        "ungraded_possible_marks": str(grade.ungraded_possible_marks),
        "final_percentage": str(grade.final_percentage) if grade.final_percentage is not None else None,
        "items": [{"question_id": str(i.attempt_question.id), "status": i.status,
                  "awarded": str(i.marks_awarded) if i.marks_awarded is not None else None,
                  "possible": str(i.possible_marks),
                  "explanation": i.attempt_question.private_key_snapshot.get("explanation") if reveal else None,
                  "correct_answer": correct_option_text(i),
                    "student_feedback": (
                        i.student_feedback or None
                        if attempt.state == Attempt.State.GRADED_FINAL
                        else None
                    ),}
                  for i in items]}
    if attempt.mode == Attempt.Mode.PRACTICE and reveal:
        payload["practice_summary"], reviews = practice_summary(attempt, items)
        for entry, review in zip(payload["items"], reviews, strict=True):
            entry.update(review)
    return Response(payload)


@documented(operation_id="practice_session_retry", description="Create a retry practice session from missed questions in the student's original session.", request=None, responses={201: schema_serializer("PracticeRetrySession", {"id": serializers.UUIDField(), "mode": serializers.CharField(), "exam_title": serializers.CharField(), "status": serializers.CharField(), "started_at": serializers.DateTimeField(), "deadline_at": serializers.DateTimeField(allow_null=True), "submitted_at": serializers.DateTimeField(allow_null=True), "questions": serializers.ListField(child=serializers.JSONField())})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def practice_retry(request, attempt_id):
    if request.data:
        return Response({"message": "Retry uses only the original session."}, status=400)
    try:
        attempt = retry_missed(student=request.user, attempt_id=attempt_id)
    except (Attempt.DoesNotExist, AttemptConflict) as exc:
        return safe_error(exc)
    return Response(attempt_payload(attempt), status=status.HTTP_201_CREATED)



@documented(operation_id="student_performance_retrieve", description="Return the authenticated student's aggregate performance summary.", request=None, responses={200: serializers.JSONField()})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def student_performance(request):
    return Response(performance(request.user))


@documented(operation_id="student_attempt_history", description="List the authenticated student's most recent exam and practice attempts.", request=None, responses={200: schema_serializer("AttemptHistoryItem", {"id": serializers.UUIDField(), "mode": serializers.CharField(), "exam_title": serializers.CharField(), "status": serializers.CharField(), "final_percentage": serializers.CharField(allow_null=True), "started_at": serializers.DateTimeField(), "deadline_at": serializers.DateTimeField(allow_null=True), "submitted_at": serializers.DateTimeField(allow_null=True)}, many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def history(request):
    attempts = (
        Attempt.objects
        .filter(student=request.user)
        .select_related("exam_version__template", "practice_unit")
        .annotate(score=Case(When(FINAL_SCORE, then="grade__final_percentage")))
        .order_by("-started_at", "-pk")[:50]
    )

    return Response([
        {
            "id": str(a.id),
            "mode": a.mode, "exam_title": a.title,
            "status": a.state,
            "final_percentage": str(a.score) if a.score is not None else None,
            "started_at": a.started_at.isoformat(),
            "deadline_at": a.deadline_at.isoformat() if a.deadline_at else None,
            "submitted_at": (
                a.submitted_at.isoformat()
                if a.submitted_at
                else None
            ),
        }
        for a in attempts
    ])


@documented(operation_id="practice_catalogue_list", description="List the available units and the maximum question count for a practice session.", request=None, responses={200: schema_serializer("PracticeCatalogue", {"units": serializers.ListField(child=serializers.JSONField()), "max_count": serializers.IntegerField()})})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def practice_catalogue(request):
    return Response({"units": catalogue(), "max_count": MAX_COUNT})


@documented(operation_id="practice_session_create", description="Create a practice session for a unit, optional topic, and requested question count.", request=PracticeSerializer, responses={201: schema_serializer("PracticeSessionCreated", {"id": serializers.UUIDField(), "mode": serializers.CharField(), "exam_title": serializers.CharField(), "status": serializers.CharField(), "started_at": serializers.DateTimeField(), "deadline_at": serializers.DateTimeField(allow_null=True), "submitted_at": serializers.DateTimeField(allow_null=True), "questions": serializers.ListField(child=serializers.JSONField())})})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def practice_start(request):
    serializer = PracticeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        attempt = select_practice(student=request.user, **serializer.validated_data)
    except PoolShortage as exc:
        return Response({"code": "insufficient_questions" if exc.available else "empty_pool",
                         "available": exc.available, "message": str(exc)}, status=409)
    except AttemptConflict as exc:
        return safe_error(exc)
    return Response(attempt_payload(attempt), status=status.HTTP_201_CREATED)
