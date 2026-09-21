from django.contrib import admin

from .models import VerseMatch


@admin.register(VerseMatch)
class VerseMatchAdmin(admin.ModelAdmin):
    list_display = (
        'ref', 'verdict', 'source', 'run_chars', 'solid_ratio', 'confidence',
        'votes', 'position', 'received_at',
    )
    # Verdict first: the wrong ones are what anybody opens this to look at.
    list_filter = ('verdict', 'source', 'kind')
    search_fields = ('ref', 'verse_id', 'key')
    ordering = ('-received_at',)
