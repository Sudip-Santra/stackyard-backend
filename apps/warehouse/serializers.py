from rest_framework import serializers

from apps.shuttle.serializers import ShuttleSerializer

from .validators import BARCODE_RE, MAX_PRODUCT_LENGTH, MAX_QUANTITY, PALLET_NUMBER_RE


class PalletSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    palletNumber = serializers.CharField(source="pallet_number")
    barcode = serializers.CharField()
    product = serializers.CharField()
    quantity = serializers.IntegerField()
    location = serializers.SerializerMethodField()
    status = serializers.CharField()
    loadedAt = serializers.DateTimeField(source="loaded_at")
    loadedBy = serializers.SerializerMethodField()

    def get_location(self, obj) -> str | None:
        return obj.location_id or getattr(obj, "location_code", None)

    def get_loadedBy(self, obj) -> str:
        return obj.loaded_by.username if obj.loaded_by_id else ""


class LoadRequestSerializer(serializers.Serializer):
    palletNumber = serializers.CharField(max_length=32)
    barcode = serializers.CharField(max_length=32)
    product = serializers.CharField(max_length=MAX_PRODUCT_LENGTH)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY)
    location = serializers.CharField(max_length=2, help_text="Destination storage location, e.g. B2 (not A1)")

    def validate_palletNumber(self, value: str) -> str:
        value = value.strip().upper()
        if not PALLET_NUMBER_RE.match(value):
            raise serializers.ValidationError("3–32 letters, digits or dashes")
        return value

    def validate_barcode(self, value: str) -> str:
        value = value.strip()
        if not BARCODE_RE.match(value):
            raise serializers.ValidationError("6–32 letters or digits")
        return value

    def validate_product(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Item name is required")
        return value

    def validate_location(self, value: str) -> str:
        return value.strip().upper()


class WarehouseSnapshotSerializer(serializers.Serializer):
    pallets = PalletSerializer(many=True)
    shuttle = ShuttleSerializer()
    capacity = serializers.IntegerField()
    occupied = serializers.IntegerField()
    free = serializers.IntegerField()
    syncedAt = serializers.DateTimeField()


class MovementSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    type = serializers.CharField()
    palletNumber = serializers.CharField(source="pallet.pallet_number")
    product = serializers.CharField(source="pallet.product")
    location = serializers.CharField(source="location_id")
    performedBy = serializers.SerializerMethodField()
    at = serializers.DateTimeField()

    def get_performedBy(self, obj) -> str:
        return obj.performed_by.username if obj.performed_by_id else ""
