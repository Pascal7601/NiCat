"""Staff choose published revisions. Only the server creates exam versions."""
from django.core.exceptions import ValidationError
from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from apps.common.openapi import documented, schema_serializer
from rest_framework.response import Response

from apps.exams.models import ExamQuestion, ExamTemplate, ExamVersion
from apps.exams.views import ExamListSerializer
from apps.question_generation.validation import normalize
from apps.questions.bank import lock_sources, published_bank
from apps.questions.models import QuestionRevision

from .services import EXAM_PERMISSIONS
from .views import _guard


class ExamDraft(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    unit_id = serializers.UUIDField()
    duration_minutes = serializers.IntegerField(min_value=1, max_value=1440)
    instructions = serializers.CharField(allow_blank=True, required=False, default="")
    show_explanations_after_submit = serializers.BooleanField()
    revision_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)

    def validate_revision_ids(self, ids):
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Select each question only once.")
        return ids


def usable(revision):
    if not revision.prompt.strip():
        return False
    if revision.kind == QuestionRevision.Kind.SINGLE_CHOICE:
        options = list(revision.options.all())
        labels = {normalize(option.text) for option in options}
        return (len(options) >= 2 and len(labels) == len(options) and "" not in labels
                and sum(option.is_correct for option in options) == 1)
    criteria = list(revision.rubric.all())
    return (all(row.description.strip() and row.max_marks > 0 for row in criteria)
            and sum(row.max_marks for row in criteria) == revision.max_marks)


@documented(operation_id="staff_exam_units_list", description="List units that contain published, usable question revisions available for exam assembly.", request=None, responses={200: schema_serializer("StaffExamUnit", {"id": serializers.UUIDField(), "title": serializers.CharField()}, many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def units(request):
    denied = _guard(request, *EXAM_PERMISSIONS)
    if denied is not None:
        return denied
    rows = published_bank().order_by("question__topic__unit__title").values_list(
        "question__topic__unit_id", "question__topic__unit__title"
    ).distinct()
    return Response([{"id": str(pk), "title": title} for pk, title in rows])


@documented(operation_id="staff_exam_unit_questions", description="List usable published question revisions for one unit without exposing answer keys or rubrics.", request=None, responses={200: schema_serializer("StaffExamQuestion", {"id": serializers.UUIDField(), "topic": serializers.CharField(), "prompt": serializers.CharField(), "marks": serializers.CharField(), "kind": serializers.CharField(), "options": serializers.ListField(child=serializers.CharField())}, many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def questions(request, unit_id):
    denied = _guard(request, *EXAM_PERMISSIONS)
    if denied is not None:
        return denied
    rows = published_bank().filter(question__topic__unit_id=unit_id).prefetch_related("rubric")
    return Response([{
        "id": str(q.pk), "topic": q.question.topic.title, "prompt": q.prompt,
        "marks": str(q.max_marks), "kind": q.kind,
        "options": [o.text for o in q.options.all()],
    } for q in rows.order_by("question__topic__title", "pk") if usable(q)])


@transaction.atomic
def assemble(*, unit_id, title, revision_ids, duration_minutes, **settings):
    lock_sources(revision_ids)
    rows = published_bank().filter(pk__in=revision_ids, question__topic__unit_id=unit_id)
    bank = {q.pk: q for q in rows.select_for_update(of=("self", "question")).prefetch_related("rubric")}
    if len(bank) != len(revision_ids) or not all(usable(q) for q in bank.values()):
        raise ValidationError("Some questions are unavailable or belong to another unit. Review the selection.")
    if len({normalize(q.prompt) for q in bank.values()}) != len(bank):
        raise ValidationError("Remove duplicate question prompts before publishing.")
    if sum(q.max_marks for q in bank.values()) >= 1_000_000:
        raise ValidationError("Total marks exceed the grading limit.")
    template = ExamTemplate.objects.create(unit_id=unit_id, title=title)
    version = ExamVersion.objects.create(template=template, number=1, duration_seconds=duration_minutes * 60, **settings)
    for position, pk in enumerate(revision_ids, 1):
        ExamQuestion.objects.create(version=version, revision=bank[pk], position=position)
    version.is_published = True
    version.save()
    return version


@documented(operation_id="staff_exam_publish", description="Create and publish an exam version from distinct, currently published question revisions.", request=ExamDraft, responses={201: ExamListSerializer})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def publish(request):
    denied = _guard(request, *EXAM_PERMISSIONS)
    if denied is not None:
        return denied
    draft = ExamDraft(data=request.data)
    draft.is_valid(raise_exception=True)
    try:
        version = assemble(**draft.validated_data)
    except ValidationError as exc:
        return Response({"message": " ".join(exc.messages)}, status=400)
    return Response(ExamListSerializer(version).data, status=201)
