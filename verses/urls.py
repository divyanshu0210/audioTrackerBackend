from django.urls import path

from .views import upload_feedback

urlpatterns = [
    # The app sends only explicit right/wrong ratings.
    path('feedback/', upload_feedback),
]
