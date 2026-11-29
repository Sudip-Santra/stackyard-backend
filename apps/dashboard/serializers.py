from rest_framework import serializers


class OccupancyPointSerializer(serializers.Serializer):
    date = serializers.DateField()
    occupied = serializers.IntegerField()
    free = serializers.IntegerField()
    live = serializers.BooleanField(help_text="True for today's live value")


class OccupancyHistorySerializer(serializers.Serializer):
    definition = serializers.CharField()
    timeZone = serializers.CharField()
    capacity = serializers.IntegerField()
    points = OccupancyPointSerializer(many=True)


class RowOccupancySerializer(serializers.Serializer):
    row = serializers.IntegerField()
    capacity = serializers.IntegerField()
    occupied = serializers.IntegerField()


class MovementCountsSerializer(serializers.Serializer):
    loads = serializers.IntegerField()
    unloads = serializers.IntegerField()


class OldestPalletSerializer(serializers.Serializer):
    palletNumber = serializers.CharField()
    location = serializers.CharField()
    loadedAt = serializers.DateTimeField()


class DashboardSummarySerializer(serializers.Serializer):
    capacity = serializers.IntegerField()
    occupied = serializers.IntegerField()
    free = serializers.IntegerField()
    utilization = serializers.FloatField(help_text="Percent of storage locations occupied")
    unitsInStock = serializers.IntegerField()
    palletsInStock = serializers.IntegerField()
    movements24h = MovementCountsSerializer()
    byRow = RowOccupancySerializer(many=True)
    oldestPallet = OldestPalletSerializer(allow_null=True)
    generatedAt = serializers.DateTimeField()
