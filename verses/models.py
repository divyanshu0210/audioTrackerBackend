from django.db import models
from django.utils import timezone

from mentor_mentee.models import User


# Explicit feedback from a user about the verse/song shown by the matcher.
# Diagnostic matcher data is intentionally not required by the feedback API.
VERDICTS = [
    ('wrong', 'Marked wrong'),
    ('right', 'Marked right'),
]

class VerseMatch(models.Model):
    """One explicit right/wrong rating for a matched verse or song."""

    # The app's own id for this showing: the verse id and the moment it was
    # committed. The same verse recited twice in a lecture is two rows, because
    # either can be right while the other is wrong.
    #
    # Unique so a re-send is harmless. The client holds rows until the server
    # takes them, so a flush that half-succeeds will offer some of them again.
    key = models.CharField(max_length=255, unique=True)

    verdict = models.CharField(max_length=16, choices=VERDICTS)

    # Nullable so ratings can still be accepted when the app is not signed in.
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        to_field='id', db_column='userId', related_name='verse_matches',
    )

    # The verse itself. Kept as a plain id rather than a foreign key: the corpus
    # lives in the app, not here, and this server has no table of verses to
    # point at.
    verse_id = models.CharField(max_length=64, db_index=True)
    ref = models.CharField(max_length=255, blank=True, default='')
    kind = models.CharField(max_length=32, blank=True, default='')

    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [
            models.Index(fields=['verse_id', 'verdict']),
            models.Index(fields=['verdict']),
        ]
        verbose_name_plural = 'verse matches'

    def __str__(self):
        return f"{self.ref or self.verse_id} - {self.verdict}"
