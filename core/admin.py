from django.contrib import admin
from auditlog.models import LogEntry

from .auditlog_compat import read_text, searchable_field
from .models import AlertEvent



# Unregister the default LogEntryAdmin installed by django-auditlog
try:
    admin.site.unregister(LogEntry)
except admin.sites.NotRegistered:
    pass


@admin.register(LogEntry)
class LogEntryAdmin(admin.ModelAdmin):
    """Read-only audit log viewer for oversight demonstration."""

    list_display = ('timestamp', 'actor', 'action', 'object_repr', 'changes_text_short')
    list_filter = ('action', 'timestamp', 'actor')
    search_fields = tuple(f for f in ('object_repr', searchable_field(), 'actor__username') if f)
    date_hierarchy = 'timestamp'

    def changes_text_short(self, obj):
        return read_text(obj)[:80]
    changes_text_short.short_description = 'Details'

    def get_readonly_fields(self, request, obj=None):
        # All fields are read-only — audit entries must never be editable.
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AlertEvent)
class AlertEventAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'category', 'severity', 'title')
    list_filter = ('category', 'severity', 'created_at')
    search_fields = ('title', 'detail')
    date_hierarchy = 'created_at'
    readonly_fields = ('category', 'severity', 'title', 'detail',
                       'metadata', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False