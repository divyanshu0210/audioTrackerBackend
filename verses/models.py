from django.db import models
from django.utils import timezone

from mentor_mentee.models import User


# What became of a verse the app put on screen, strongest last.
#
# Two kinds of signal arrive here and they are not equally trustworthy. A thumb
# is deliberate and unambiguous. A dismissal is something somebody did anyway,
# and it is genuinely ambiguous - a person may clear the panel because they
# already know the verse, not because it was wrong. A revisit, meaning they
# seeked back to it from the history, is the strongest of all: it is somebody
# acting on the match rather than reporting on it.
#
# 'shown' is the absence of a signal, not a positive one. Most rows will be
# 'shown', and treating those as correct would drown every real negative.
VERDICTS = [
    ('shown', 'Shown, nothing said'),
    ('dismissed', 'Dismissed'),
    ('wrong', 'Marked wrong'),
    ('right', 'Marked right'),
    ('revisited', 'Sought back to from history'),
]

# The verdicts that mean something. Used by the analysis views, which must never
# quietly count 'shown' as agreement.
POSITIVE = ('right', 'revisited')
NEGATIVE = ('wrong', 'dismissed')


class VerseMatch(models.Model):
    """One showing of one verse, and the numbers that produced it.

    The numbers are the point. A row saying only "wrong" is worth nothing: the
    question is never whether a match was wrong, it is which threshold let it
    through. Every gate the app applies is stored here as a column rather than
    inside a JSON blob, because the whole purpose of this table is to be grouped
    and compared, and a blob makes that painful.
    """

    # The app's own id for this showing: the verse id and the moment it was
    # committed. The same verse recited twice in a lecture is two rows, because
    # either can be right while the other is wrong.
    #
    # Unique so a re-send is harmless. The client holds rows until the server
    # takes them, so a flush that half-succeeds will offer some of them again.
    key = models.CharField(max_length=255, unique=True)

    verdict = models.CharField(max_length=16, choices=VERDICTS, default='shown')

    # Nullable, and left that way deliberately. The client sends no user today,
    # which keeps this an anonymous log - but without it there is no way to tell
    # one person's hundred ratings from a hundred people's one each, and a
    # single user with an unusual library can skew a per-verse prior on their
    # own. Filling it in is a product decision about listening records, not a
    # technical one, so the column waits rather than forcing it either way.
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

    # How the app found it. 'heard' is the only one the thresholds control -
    # a citation read out loud, or a verse named in a filename, was not a
    # judgement the matcher made, and mixing those in would muddy every number
    # below.
    source = models.CharField(max_length=16, blank=True, default='')

    # Seconds into the recording. A run of wrong answers from one passage is a
    # different problem from a run scattered through an hour.
    position = models.IntegerField(default=0)

    # --- the evidence, all nullable because the cited path carries almost none

    # Characters of phonetic stream that aligned. The app's main gate.
    run_chars = models.IntegerField(null=True, blank=True)
    # How much of that run was this verse specifically, rather than syllables
    # every verse shares.
    solid_ratio = models.FloatField(null=True, blank=True)
    # How much of the verse the run accounted for.
    coverage = models.FloatField(null=True, blank=True)
    # How sure the speech model was of the window, 0..1.
    confidence = models.FloatField(null=True, blank=True)
    # How many separate windows agreed before it was committed.
    votes = models.IntegerField(null=True, blank=True)

    # When the app decided, as opposed to when this row reached the server - a
    # device can be offline for a week, and the gap between the two is not
    # noise, it is how long the queue waited.
    decided_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [
            models.Index(fields=['verse_id', 'verdict']),
            models.Index(fields=['verdict']),
        ]
        verbose_name_plural = 'verse matches'

    def __str__(self):
        return f"{self.ref or self.verse_id} - {self.verdict}"
