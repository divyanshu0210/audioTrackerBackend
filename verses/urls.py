from django.urls import path

from .views import config, magnets, thresholds, upload_feedback

urlpatterns = [
    # What the app sends.
    path('feedback/', upload_feedback),

    # What it is for. Three questions, asked of the same table:
    #   thresholds/  where each gate should sit
    #   magnets/     which verses are wrong far more often than the rest
    #   config/      both of the above, in the form the app reads
    path('thresholds/', thresholds),
    path('magnets/', magnets),
    path('config/', config),
]
