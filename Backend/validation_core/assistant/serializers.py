from rest_framework import serializers


class AssistantHistoryItemSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=1000, trim_whitespace=True)


class AssistantMessageSerializer(serializers.Serializer):
    message = serializers.CharField(
        max_length=1000,
        trim_whitespace=True,
    )
    gamme_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )
    project_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )
    history = AssistantHistoryItemSerializer(
        many=True,
        required=False,
        max_length=8,
    )

    def validate_message(self, value):
        if not value.strip():
            raise serializers.ValidationError(
                "La question ne peut pas etre vide."
            )
        return value.strip()
