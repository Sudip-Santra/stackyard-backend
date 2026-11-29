from rest_framework import serializers

from .models import ActivityEntry

MODULES = [m.value for m in ActivityEntry.Module]
MAX_LIMIT = 5000  # high enough for the UI's CSV export of a filtered view


class ActivityQuerySerializer(serializers.Serializer):
    """Query-string filters for GET /api/activity."""

    q = serializers.CharField(required=False, allow_blank=True, max_length=100,
                              help_text="Free-text search: summary, users, pallets, locations, request/session id, IP, #id")
    modules = serializers.CharField(required=False, allow_blank=True,
                                    help_text=f"Comma-separated subset of: {', '.join(MODULES)}")
    outcome = serializers.ChoiceField(choices=ActivityEntry.Outcome.choices, required=False)
    to = serializers.DateTimeField(required=False, help_text="ISO 8601, inclusive")
    offset = serializers.IntegerField(required=False, min_value=0, default=0)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=MAX_LIMIT, default=50)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # `from` is a Python keyword, so it is added here rather than as a class attribute.
        self.fields["from"] = serializers.DateTimeField(required=False, help_text="ISO 8601, inclusive")

    def validate_modules(self, value: str) -> list[str]:
        mods = [m.strip() for m in value.split(",") if m.strip()]
        unknown = [m for m in mods if m not in MODULES]
        if unknown:
            raise serializers.ValidationError(f"Unknown module(s): {', '.join(unknown)}")
        return mods

    def validate(self, attrs):
        if attrs.get("from") and attrs.get("to") and attrs["from"] > attrs["to"]:
            raise serializers.ValidationError({"to": "Must be after 'from'."})
        return attrs


class ActivityEntrySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    at = serializers.DateTimeField()
    module = serializers.CharField()
    action = serializers.CharField()
    outcome = serializers.CharField()
    summary = serializers.CharField()
    message = serializers.CharField()
    actor = serializers.SerializerMethodField()
    attemptedUsername = serializers.CharField(source="attempted_username")
    target = serializers.SerializerMethodField()
    changes = serializers.ListField(child=serializers.DictField())
    metadata = serializers.DictField()
    client = serializers.SerializerMethodField()

    def get_actor(self, obj) -> dict | None:
        if not obj.actor_username:
            return None
        return {
            "id": obj.actor_id,
            "username": obj.actor_username,
            "fullName": obj.actor_full_name,
            "role": obj.actor_role,
        }

    def get_target(self, obj) -> dict | None:
        if not obj.target_type:
            return None
        return {"type": obj.target_type, "id": obj.target_id, "label": obj.target_label}

    def get_client(self, obj) -> dict:
        return {"requestId": obj.request_id, "sessionId": obj.session_ref, "ip": obj.ip, "device": obj.device}


class ActivityPageSerializer(serializers.Serializer):
    items = ActivityEntrySerializer(many=True)
    total = serializers.IntegerField()
    moduleCounts = serializers.DictField(child=serializers.IntegerField(),
                                         help_text="Per-module totals for the current filters, ignoring the module filter")
    offset = serializers.IntegerField()
    limit = serializers.IntegerField()
