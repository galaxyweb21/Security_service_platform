from rest_framework import serializers

from core.regions import REGION_NAMES
from identities.serializers import PersonSearchSerializer
from vehicles.serializers import VehicleSearchSerializer

from .models import Incident

# Rough bounding box of Ghana; catches swapped or mistyped coordinates.
GHANA_LAT_RANGE = (4.5, 11.5)
GHANA_LON_RANGE = (-3.5, 1.5)


class IncidentSerializer(serializers.ModelSerializer):
    incident_type_display = serializers.CharField(
        source='get_incident_type_display', read_only=True
    )
    severity_display = serializers.CharField(
        source='get_severity_display', read_only=True
    )
    involved_persons = PersonSearchSerializer(many=True, read_only=True)
    involved_vehicles = VehicleSearchSerializer(many=True, read_only=True)
    reported_by_username = serializers.CharField(
        source='reported_by.username', read_only=True, default=None
    )

    class Meta:
        model = Incident
        fields = [
            'id',
            'incident_type',
            'incident_type_display',
            'severity',
            'severity_display',
            'description',
            'region',
            'location_description',
            'latitude',
            'longitude',
            'involved_persons',
            'involved_vehicles',
            'is_resolved',
            'reported_by',
            'reported_by_username',
            'reported_at',
        ]
        read_only_fields = ['id', 'reported_at', 'reported_by']

    def validate_region(self, value):
        value = value.strip().upper()
        if value not in REGION_NAMES:
            raise serializers.ValidationError(
                'Unknown region code. Use one of: ' + ', '.join(sorted(REGION_NAMES)) + '.'
            )
        return value

    def validate_latitude(self, value):
        if value is not None and not GHANA_LAT_RANGE[0] <= value <= GHANA_LAT_RANGE[1]:
            raise serializers.ValidationError('Latitude is outside Ghana.')
        return value

    def validate_longitude(self, value):
        if value is not None and not GHANA_LON_RANGE[0] <= value <= GHANA_LON_RANGE[1]:
            raise serializers.ValidationError('Longitude is outside Ghana.')
        return value

    def validate(self, attrs):
        has_lat = attrs.get('latitude') is not None
        has_lon = attrs.get('longitude') is not None
        if has_lat != has_lon:
            raise serializers.ValidationError('Provide both latitude and longitude, or neither.')
        if has_lat:
            # With the real region shapes installed, the position decides the region, so the
            # region on a record always matches where its marker appears on the map.
            from core.geo_files import region_at, region_rings_cached
            if region_rings_cached():
                actual = region_at(attrs['latitude'], attrs['longitude'])
                if actual is None:
                    raise serializers.ValidationError('These coordinates are outside Ghana.')
                attrs['region'] = actual
        return attrs
