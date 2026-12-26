from rest_framework import serializers

from apps.academics.models import Programme, Unit

from .models import DocumentReviewEvent, DocumentSubmission
from .services import upload_provider


class DocumentSubmitSerializer(serializers.Serializer):
    ai_consent_provider = serializers.ChoiceField(choices=["gemini", "openai", "mock"], required=False)
    programme_id = serializers.PrimaryKeyRelatedField(queryset=Programme.objects.all(), source="programme")
    unit_id = serializers.PrimaryKeyRelatedField(queryset=Unit.objects.all(), source="unit", required=False, allow_null=True)
    suggested_unit_title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    suggested_unit_code = serializers.CharField(max_length=50, required=False, allow_blank=True)
    year_number = serializers.IntegerField(min_value=1, max_value=8, required=False)
    semester_number = serializers.IntegerField(min_value=1, max_value=4, required=False)
    title = serializers.CharField(min_length=5, max_length=180)
    description = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    suggested_topics = serializers.CharField(max_length=350, required=False, allow_blank=True)
    document_type = serializers.ChoiceField(choices=DocumentSubmission.DocumentType.choices)
    rights_basis = serializers.ChoiceField(choices=DocumentSubmission.RightsBasis.choices)
    rights_evidence = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    author_or_owner = serializers.CharField(min_length=2, max_length=180)
    permit_question_generation = serializers.BooleanField(required=True)
    permit_resource_display = serializers.BooleanField(default=False)
    permit_tutor_use = serializers.BooleanField(default=False)

    def validate(self, data):
        if not data.get("permit_question_generation"):
            raise serializers.ValidationError("You must grant explicit permission for question drafting from this file")
        provider = data.get("ai_consent_provider")
        if provider:
            if provider != upload_provider():
                raise serializers.ValidationError("AI settings changed. Refresh the page and try again.")
            if not data.get("unit"):
                raise serializers.ValidationError("Select a listed unit.")
            own = data["document_type"] == DocumentSubmission.DocumentType.OWN_NOTES
            if own != (data["rights_basis"] == DocumentSubmission.RightsBasis.AUTHOR):
                raise serializers.ValidationError("Check the author and permission for this document.")
            if not own and not data.get("rights_evidence", "").strip():
                raise serializers.ValidationError("Include a brief permission or licence reference.")
            return data
        if not data.get("unit") and len(data.get("suggested_unit_title", "").strip()) < 4:
            raise serializers.ValidationError("Select a unit or provide a missing unit name")
        if data.get("rights_basis") != DocumentSubmission.RightsBasis.AUTHOR and len(data.get("rights_evidence", "").strip()) < 25:
            raise serializers.ValidationError("Describe the external owner's license/permission (25+ characters)")
        return data


class StudentDocumentSerializer(serializers.ModelSerializer):
    unit_title = serializers.CharField(source="unit.title", read_only=True, default="")
    programme_title = serializers.CharField(source="programme.name", read_only=True)

    question_status = serializers.SerializerMethodField()
    question_counts = serializers.SerializerMethodField()
    rejection_reason = serializers.SerializerMethodField()

    def get_rejection_reason(self, obj):
        # Only rejection feedback is student-visible; rights and mapping rationales
        # remain part of the internal staff audit trail.
        for event in obj.events.all():
            if event.action == "reject":
                return event.rationale
        return None

    def get_question_counts(self, obj):
        if obj.state != obj.State.QUESTIONS:
            return None
        job = next(iter(obj.question_generation_jobs.all()), None)
        if not job or job.state != job.State.COMPLETE:
            return None
        states = [c.state for c in job.candidates.all()]
        return {"total": len(states), "pending": states.count("draft"),
                "published": states.count("imported"), "declined": states.count("rejected")}

    def get_question_status(self, obj):
        if obj.state != obj.State.QUESTIONS:
            return None
        job = next(iter(obj.question_generation_jobs.all()), None)
        if not job or job.state != job.State.COMPLETE:
            return job.state if job else "queued"
        counts = self.get_question_counts(obj)
        if counts["pending"]:
            return "review"
        return "published" if counts["published"] else "declined"

    class Meta:
        model = DocumentSubmission
        fields = ("id", "title", "programme_title", "unit_title", "suggested_unit_title", "state",
                  "scan_state", "extraction_state", "possible_duplicate", "created_at", "question_status", "question_counts",
                  "rejection_reason")
        read_only_fields = fields
