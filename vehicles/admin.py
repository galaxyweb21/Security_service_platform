from django.contrib import admin
from .models import Vehicle


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('registration_number', 'make', 'model', 'year',
                    'owner', 'is_stolen', 'is_wanted')
    list_filter = ('make', 'vehicle_type', 'is_stolen', 'is_wanted')
    search_fields = ('registration_number', 'vin', 'owner__last_name')
    autocomplete_fields = ['owner']
    # Flags change only through an approved flag request (core/flag_service.py).
    readonly_fields = ('is_stolen', 'is_wanted')