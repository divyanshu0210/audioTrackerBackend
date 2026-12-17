from django.contrib import admin
from .models import SadhanaScore, Video, VideoWatchReport, YouTubeSearch

@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = [field.name for field in Video._meta.fields]
    search_fields = ('videoId', 'name')
    list_filter = ('type',)

@admin.register(VideoWatchReport)
class VideoWatchReportAdmin(admin.ModelAdmin):
    list_display = [field.name for field in VideoWatchReport._meta.fields]
    search_fields = ('user__email', 'video__videoId')  # Adjust depending on your User model
    list_filter = ('date',)


@admin.register(SadhanaScore)
class SadhanaScoreAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'chantingRounds', 'mangalArati', 'personalHearing', 'updated_at')
    search_fields = ('user__id', 'user__email', 'user__full_name')
    list_filter = ('date', 'mangalArati', 'yoga')
    ordering = ('-date',)
    list_select_related = ('user',)


@admin.register(YouTubeSearch)
class YouTubeSearchAdmin(admin.ModelAdmin):
    list_display = ('user', 'query', 'local_date', 'searched_at')
    search_fields = ('user__id', 'user__email', 'user__full_name', 'query')
    list_filter = ('local_date',)
    ordering = ('-searched_at',)
    list_select_related = ('user',)
