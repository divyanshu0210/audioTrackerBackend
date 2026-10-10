from django.contrib import admin

from .models import VerseMatch


@admin.register(VerseMatch)
class VerseMatchAdmin(admin.ModelAdmin):
    list_display = (
        'user', 'ref', 'kind', 'verdict', 'received_at',
    )
    list_filter = ('verdict', 'kind', 'user')
    search_fields = ('ref', 'verse_id', 'key')
    ordering = ('-received_at',)
