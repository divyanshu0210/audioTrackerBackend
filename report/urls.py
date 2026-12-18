from django.urls import path
from .views import *

urlpatterns = [
    path('upload-video-report/', upload_video_report),
    path('monthly-watch-time/', monthly_watch_time_view),
    path('watch-history-by-date', get_watch_history_by_date),
    path('watch-history-by-range/', get_watch_history_by_range),
    path('hourly-watch-map/', get_hourly_watch_map),
    path('upload-sadhana-score/', upload_sadhana_score),
    path('sadhana-scores/', get_sadhana_scores),
    path('review-sadhana-score/', review_sadhana_score),
    path('youtube-searches/', youtube_searches),
]

