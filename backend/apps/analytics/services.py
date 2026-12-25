"""Analytics are read models derived from grades; never recalculate original marks."""
from django.db.models import Count, F, Q, Sum

from apps.attempts.grading import percentage
from apps.attempts.models import Attempt, GradeItem

FINAL_SCORE = Q(
    state=Attempt.State.GRADED_FINAL, grade__finalized_at__isnull=False,
    grade__final_percentage__isnull=False, grade__ungraded_possible_marks=0,
    grade__scored_possible_marks__gt=0, grade__scored_marks__gte=0,
    grade__scored_marks__lte=F("grade__scored_possible_marks"),
)


def scored_attempts(student):
    return Attempt.objects.filter(FINAL_SCORE, student=student)


def _totals(rows, earned, possible):
    for row in rows.annotate(awarded=Sum(earned), possible=Sum(possible)):
        marks = row.pop("awarded")
        maximum = row.pop("possible")
        yield {
            **row, "awarded_marks": str(marks), "possible_marks": str(maximum),
            "percentage": str(percentage(earned=marks, possible=maximum)),
        }


def topic_scores(attempts):
    """Group only matching final items. Never join a grade to another student's question."""
    rows = GradeItem.objects.filter(
        grade__attempt__in=attempts, attempt_question__attempt_id=F("grade__attempt_id"),
        status=GradeItem.Status.FINAL, possible_marks__gt=0,
        marks_awarded__gte=0, marks_awarded__lte=F("possible_marks"),
    ).values(
        mode=F("grade__attempt__mode"),
        unit_id=F("attempt_question__revision__question__topic__unit_id"),
        topic_id=F("attempt_question__revision__question__topic_id"),
        topic=F("attempt_question__revision__question__topic__title"),
    ).annotate(questions=Count("pk")).order_by("mode", "topic", "topic_id")
    return _totals(rows, "marks_awarded", "possible_marks")


def performance(student):
    attempts = scored_attempts(student)
    scores = {mode: {"attempts": 0, "awarded_marks": "0.00", "possible_marks": "0.00",
                     "percentage": None, "topics": []} for mode in Attempt.Mode.values}
    rows = attempts.values("mode").annotate(attempts=Count("pk"))
    for row in _totals(rows, "grade__scored_marks", "grade__scored_possible_marks"):
        scores[row.pop("mode")].update(row)
    for row in topic_scores(attempts):
        scores[row.pop("mode")]["topics"].append(row)
    return scores
