from django.db import models
from django.utils import timezone
import datetime
from mentor_mentee.models import User

# The app's own item types, sent verbatim by prepareVideoReportPayload. A family
# word alone ('drive') could not tell a Drive file from a device or ISKCON one,
# so every non-YouTube video arrived labelled 'drive' and wore a Drive icon in
# the mentor's report.
VIDEO_TYPES = [
    ('drive_file', 'Drive file'),
    ('drive_folder', 'Drive folder'),
    ('device_file', 'Device file'),
    ('iskcon_file', 'ISKCON file'),
    ('youtube_video', 'YouTube video'),
    ('youtube_playlist', 'YouTube playlist'),
]

class Video(models.Model):
    id = models.AutoField(primary_key=True)
    videoId = models.CharField(max_length=255, unique=True)
    name = models.TextField()
    duration = models.IntegerField(default=0)
    type = models.CharField(max_length=20, choices=VIDEO_TYPES)
    mimetype = models.TextField()

    # Only ever set for a device_file, and only once its owner has uploaded a
    # copy (see share/shareDeviceFile). Without it a mentor opening a mentee's
    # device recording has nothing to play: the bytes are on a phone this
    # server cannot reach and neither can they, and the id of the shared copy
    # is the whole address. Every other type is already reachable from videoId
    # - a YouTube id, a Drive id, an ISKCON site path.
    drive_file_id = models.CharField(max_length=255, blank=True, default="")

    def __str__(self):
        return f"{self.name} ({self.type})"


class VideoWatchReport(models.Model):
    id = models.AutoField(primary_key=True)

    user = models.ForeignKey(User, on_delete=models.CASCADE, to_field='id', db_column='userId')
    video = models.ForeignKey('Video', on_delete=models.CASCADE, to_field='videoId', db_column='videoId')

    watchedIntervals = models.JSONField()
    todayIntervals = models.JSONField()
    # [[startEpochMs, endEpochMs], ...] - when in the day the watching happened,
    # as opposed to the two above, which are positions inside the media. Default
    # empty so a client that has not been updated yet still uploads cleanly.
    clockIntervals = models.JSONField(default=list, blank=True)

    date = models.DateField(default=datetime.date.today)  # Format: YYYY-MM-DD
    lastWatchedAt = models.DateTimeField(default=timezone.now)  # Full timestamp

    lastWatchTime = models.IntegerField(default=0)
    watchTimePerDay = models.IntegerField(default=0)
    newWatchTimePerDay = models.IntegerField(default=0)
    unfltrdWatchTimePerDay = models.IntegerField(default=0)

    class Meta:
        unique_together = ('user', 'video', 'date')

    def __str__(self):
        return f"{self.user_id} - {self.video_id} - {self.date}"


class SadhanaScore(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, to_field='id', db_column='userId')
    date = models.DateField()
    wakebefore = models.BooleanField(null=True)
    fullMorningProgram = models.BooleanField(null=True)
    chantingRounds = models.FloatField(null=True)
    japaCompletebefore = models.BooleanField(null=True)
    mangalArati = models.BooleanField(null=True)
    morningClass = models.BooleanField(null=True)
    yoga = models.BooleanField(null=True)
    bookReading = models.FloatField(null=True)
    personalHearing = models.FloatField(null=True)
    studyHours = models.FloatField(null=True)
    sevaHours = models.FloatField(null=True)
    sleepbefore = models.BooleanField(null=True)
    notes = models.TextField(blank=True, default='')
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ('user', 'date')
        ordering = ['date']

    def __str__(self):
        return f"{self.user_id} - Sadhana - {self.date}"


class SadhanaReview(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
    ]

    score = models.ForeignKey(SadhanaScore, on_delete=models.CASCADE, related_name='reviews')
    mentor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sadhana_reviews')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    remarks = models.TextField(blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-reviewed_at']

    def __str__(self):
        return f"{self.mentor_id} - comment - {self.score_id}"

class YouTubeSearch(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_column='userId')
    query_key = models.TextField()
    query = models.TextField()
    searched_at = models.DateTimeField()
    local_date = models.DateField()

    class Meta:
        unique_together = ('user', 'query_key')
