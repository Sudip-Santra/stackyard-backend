from rest_framework import serializers


class ShuttleSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    status = serializers.CharField()
    battery = serializers.IntegerField(help_text="Battery percentage, 0–100")
    position = serializers.CharField(source="position_id")
    updatedAt = serializers.DateTimeField(source="updated_at")
