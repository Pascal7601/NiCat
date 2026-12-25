from rest_framework import serializers

from apps.academics.models import Topic, Unit

from .practice import MAX_COUNT


class PracticeSerializer(serializers.Serializer):
    unit_id = serializers.PrimaryKeyRelatedField(source="unit", pk_field=serializers.UUIDField(), queryset=Unit.objects.all())
    topic_id = serializers.PrimaryKeyRelatedField(source="topic", pk_field=serializers.UUIDField(), queryset=Topic.objects.all(),
                                                   allow_null=True, required=False, default=None)
    count = serializers.IntegerField(min_value=1, max_value=MAX_COUNT)

    def validate(self, data):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Supply unit_id, optional topic_id and count only.")
        if data["topic"] and data["topic"].unit_id != data["unit"].pk:
            raise serializers.ValidationError({"topic_id": "Choose a topic in this unit."})
        return data


class SaveResponseSerializer(serializers.Serializer):
    selected_option_id = serializers.UUIDField(allow_null=True, required=False)
    text_answer = serializers.CharField(allow_blank=True, required=False, max_length=20000)
    def validate(self, data):
        if not any(k in data for k in ("selected_option_id", "text_answer")):
            raise serializers.ValidationError("Supply selected_option_id or text_answer")
        return data


class CheckPracticeAnswerSerializer(serializers.Serializer):
    selected_option_id = serializers.UUIDField()
