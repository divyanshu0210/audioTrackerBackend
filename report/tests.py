from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from mentor_mentee.models import Mentorship, User
from notifications.models import Notification


class SadhanaNotificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.mentee = User.objects.create(id='mentee', email='mentee@example.com', full_name='Mentee')
        self.mentor = User.objects.create(id='mentor', email='mentor@example.com', full_name='Mentor')
        self.other_mentor = User.objects.create(id='mentor2', email='mentor2@example.com', full_name='Second Mentor')
        Mentorship.objects.create(mentor=self.mentor, mentee=self.mentee)
        Mentorship.objects.create(mentor=self.other_mentor, mentee=self.mentee)
        self.payload = {'user': self.mentee.id, 'date': '2026-12-17'}

    @patch('report.views.push_notification')
    def test_first_upload_notifies_each_mentor_once_and_retries_do_not(self, push):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/report/upload-sadhana-score/', self.payload, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['created'])
        notifications = Notification.objects.filter(sender_id=self.mentee.id, type='sadhana')
        self.assertEqual(set(notifications.values_list('receiver_id', flat=True)), {'mentor', 'mentor2'})
        self.assertEqual(notifications.count(), 2)
        self.assertEqual(push.call_count, 2)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/report/upload-sadhana-score/', self.payload, format='json')
        self.assertFalse(response.data['created'])
        self.assertEqual(notifications.count(), 2)
        self.assertEqual(push.call_count, 2)

    @patch('report.views.push_notification')
    def test_distinct_dates_create_distinct_notifications(self, push):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post('/report/upload-sadhana-score/', self.payload, format='json')
            self.client.post('/report/upload-sadhana-score/', {**self.payload, 'date': '2026-12-16'}, format='json')
        self.assertEqual(Notification.objects.filter(type='sadhana').count(), 4)
        self.assertEqual(push.call_count, 4)

    @patch('report.views.push_notification')
    def test_batch_combines_new_dates_and_ignores_retries(self, push):
        payload = {
            'user': self.mentee.id,
            'scores': [{'date': '2026-12-17'}, {'date': '2026-12-15'}],
        }
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/report/upload-sadhana-score/', payload, format='json')
        self.assertEqual(response.status_code, 200)
        notifications = Notification.objects.filter(type='sadhana')
        self.assertEqual(notifications.count(), 2)
        self.assertEqual(push.call_count, 2)
        self.assertTrue(all('2026-12-15, 2026-12-17' in notification.message
                            for notification in notifications))
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/report/upload-sadhana-score/', payload, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(notifications.count(), 2)
        self.assertEqual(push.call_count, 2)

