import re

from rest_framework import serializers

from core.net import mask_pin

from .models import Person

PIN_PATTERN = re.compile(r'^GHA-\d{9}-\d$')


def normalise_pin(raw):
    """Upper-case and trim a Ghana Card PIN; returns None if the format is wrong."""
    pin = (raw or '').strip().upper()
    return pin if PIN_PATTERN.match(pin) else None


class PersonSerializer(serializers.ModelSerializer):
    full_name = serializers.ReadOnlyField()
    vehicle_count = serializers.SerializerMethodField()

    class Meta:
        model = Person
        fields = [
            'id', 'ghana_card_pin', 'first_name', 'last_name',
            'full_name', 'date_of_birth', 'gender', 'region',
            'hometown', 'is_wanted', 'is_verified', 'vehicle_count'
        ]
        # The wanted flag changes only through an approved flag request
        # (POST /api/flag-requests/), never by editing the record.
        read_only_fields = ['is_wanted']

    def validate_ghana_card_pin(self, value):
        pin = normalise_pin(value)
        if pin is None:
            raise serializers.ValidationError('Format must be GHA-XXXXXXXXX-X (nine digits, one check digit).')
        return pin

    def get_vehicle_count(self, obj):
        # The viewset annotates the list queryset; fall back for single objects.
        annotated = getattr(obj, 'vehicle_total', None)
        return annotated if annotated is not None else obj.vehicles.count()


class PersonSearchSerializer(serializers.ModelSerializer):
    """
    Lighter serializer for people nested inside other records (e.g. incidents).

    The PIN is masked: agencies that can read incidents (fire, disaster
    management) have no need for full identity numbers.
    """
    full_name = serializers.ReadOnlyField()
    ghana_card_pin_masked = serializers.SerializerMethodField()

    class Meta:
        model = Person
        fields = ['id', 'full_name', 'ghana_card_pin_masked', 'is_wanted']

    def get_ghana_card_pin_masked(self, obj):
        return mask_pin(obj.ghana_card_pin)
