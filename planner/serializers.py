from rest_framework import serializers


class TripRequest(serializers.Serializer):
    start = serializers.CharField(max_length=200)
    finish = serializers.CharField(max_length=200)
    start_full = serializers.BooleanField(default=False)
    stop_cost = serializers.FloatField(min_value=0, max_value=1000, required=False)
