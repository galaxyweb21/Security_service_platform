from django.contrib import admin
from .models import Incident, ResponseUnit


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ('incident_type', 'severity', 'region',
                    'location_description', 'is_resolved', 'reported_at')
    list_filter = ('incident_type', 'severity', 'region', 'is_resolved')
    search_fields = ('description', 'location_description')
    filter_horizontal = ('involved_persons', 'involved_vehicles')
    date_hierarchy = 'reported_at'


@admin.register(ResponseUnit)
class ResponseUnitAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'agency', 'region', 'status', 'is_active', 'is_demo', 'status_updated_at')
    list_filter = ('agency', 'region', 'status', 'is_active', 'is_demo')
    search_fields = ('name', 'code')
    readonly_fields = ('status_updated_at', 'status_updated_by')
