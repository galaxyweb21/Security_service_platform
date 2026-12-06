from django.contrib import admin
from .models import Person, FaceEmbedding


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ('ghana_card_pin', 'first_name', 'last_name',
                    'region', 'is_wanted', 'is_verified')
    list_filter = ('region', 'is_wanted', 'is_verified', 'gender')
    search_fields = ('ghana_card_pin', 'first_name', 'last_name')
    # Flags change only through an approved flag request (core/flag_service.py).
    readonly_fields = ('is_wanted',)


@admin.register(FaceEmbedding)
class FaceEmbeddingAdmin(admin.ModelAdmin):
    list_display = ('person', 'is_synthetic', 'created_at')
    list_filter = ('is_synthetic',)
    search_fields = ('person__first_name', 'person__last_name')
    readonly_fields = ('created_at',)