from rest_framework import serializers


class ErrorSerializer(serializers.Serializer):
    """Shape of every error response."""

    detail = serializers.CharField()
    fieldErrors = serializers.DictField(child=serializers.CharField())
