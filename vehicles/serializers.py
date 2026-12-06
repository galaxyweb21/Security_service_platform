from rest_framework import serializers

from core.net import mask_pin

from .models import Vehicle


class VehicleSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source='owner.full_name', read_only=True, default=None)
    owner_pin_masked = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        fields = [
            'id',
            'registration_number',
            'vin',
            'make',
            'model',
            'year',
            'vehicle_type',
            'color',
            'owner',
            'owner_name',
            'owner_pin_masked',
            'is_stolen',
            'is_wanted',
            'created_at',
        ]
        # Stolen/wanted flags change only through an approved flag request.
        read_only_fields = ['id', 'created_at', 'is_stolen', 'is_wanted']

    def get_owner_pin_masked(self, obj):
        # Full PINs are only returned by the audited person-lookup endpoint.
        return mask_pin(obj.owner.ghana_card_pin) if obj.owner_id else None

    def validate_registration_number(self, value):
        return value.strip().upper()

    def validate_year(self, value):
        if not 1950 <= value <= 2100:
            raise serializers.ValidationError('Enter a realistic model year.')
        return value


class VehicleSearchSerializer(serializers.ModelSerializer):
    """Lightweight serializer for vehicles nested inside other records."""

    class Meta:
        model = Vehicle
        fields = [
            'id',
            'registration_number',
            'make',
            'model',
            'color',
            'is_stolen',
            'is_wanted',
        ]
