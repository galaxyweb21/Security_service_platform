from django.contrib import admin

from .models import CitizenProfile, CitizenReport


@admin.register(CitizenProfile)
class CitizenProfileAdmin(admin.ModelAdmin):
    """Account control only. No card number is stored; contact details are read-only."""

    list_display = ('id', 'full_name', 'phone', 'id_type', 'id_verification', 'status', 'created_at')
    list_filter = ('status', 'id_type', 'id_verification')
    search_fields = ('full_name', 'phone')
    readonly_fields = ('user', 'full_name', 'phone', 'phone_verified_at', 'id_type', 'id_country', 'id_hash',
                       'id_last4', 'id_verification', 'consent_at', 'consent_version', 'created_at')
    fields = readonly_fields + ('status', 'status_note')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CitizenReport)
class CitizenReportAdmin(admin.ModelAdmin):
    list_display = ('reference', 'category', 'status', 'region', 'is_emergency', 'corroboration_count', 'created_at')
    list_filter = ('status', 'category', 'region', 'is_emergency')
    search_fields = ('reference',)
    readonly_fields = [f.name for f in CitizenReport._meta.fields]

    def has_add_permission(self, request):
        return False
