from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .models import Video, VideoWatchReport, SadhanaScore, SadhanaReview, YouTubeSearch
from mentor_mentee.models import User, Mentorship
from django.utils import timezone
from collections import defaultdict
from datetime import date as date_type, timedelta, timezone as datetime_timezone
from django.utils.dateparse import parse_datetime, parse_date
from django.db import IntegrityError, transaction
from django.db.models import Sum
from notifications.models import Notification
from notifications.utils import push_notification
import logging

logger = logging.getLogger(__name__)

SADHANA_FIELDS = [
    'wakebefore', 'fullMorningProgram', 'chantingRounds',
    'japaCompletebefore', 'mangalArati', 'morningClass', 'yoga',
    'bookReading', 'personalHearing', 'studyHours', 'sevaHours',
    'sleepbefore', 'notes',
]


def _sadhana_data(score, review=None, comments=None):
    data = {
        'date': score.date.isoformat(),
        **{field: getattr(score, field) for field in SADHANA_FIELDS},
        'updatedAt': score.updated_at.isoformat(),
    }
    data.update({
        'reviewStatus': review.status if review else 'pending',
        'reviewRemarks': review.remarks if review else '',
        'reviewedAt': review.reviewed_at.isoformat() if review and review.reviewed_at else None,
        'comments': [
            {
                'id': comment.id,
                'mentorId': comment.mentor_id,
                'remarks': comment.remarks,
                'status': comment.status,
                'createdAt': comment.reviewed_at.isoformat() if comment.reviewed_at else None,
            }
            for comment in (comments or [])
        ],
    })
    return data


def _can_read_user(request, user_id):
    viewer_id = request.query_params.get('mentor_id')
    if viewer_id and viewer_id != str(user_id):
        return Mentorship.objects.filter(mentor_id=viewer_id, mentee_id=user_id).exists()
    return not viewer_id or viewer_id == str(user_id)


@api_view(['POST'])
def upload_sadhana_score(request):
    user_id = request.data.get('user') or request.data.get('userId')
    scores = request.data.get('scores')
    is_batch = scores is not None
    if not is_batch:
        scores = [request.data]
    if not user_id or not isinstance(scores, list) or not scores:
        return Response({'error': 'user and scores are required'}, status=status.HTTP_400_BAD_REQUEST)

    parsed_scores = []
    seen_dates = set()
    for item in scores:
        if not isinstance(item, dict):
            return Response({'error': 'each score must be an object'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            score_date = parse_date(str(item.get('date') or ''))
        except ValueError:
            score_date = None
        if not score_date or score_date in seen_dates:
            return Response({'error': 'scores must have distinct dates in YYYY-MM-DD format'}, status=status.HTTP_400_BAD_REQUEST)
        seen_dates.add(score_date)
        parsed_scores.append((score_date, item))

    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return Response({'error': 'User does not exist'}, status=status.HTTP_404_NOT_FOUND)

    with transaction.atomic():
        results = []
        created_dates = []
        for score_date, item in parsed_scores:
            values = {field: item.get(field) for field in SADHANA_FIELDS}
            values['notes'] = values.get('notes') or ''
            updated_at = parse_datetime(str(item.get('updatedAt') or '')) or timezone.now()
            if timezone.is_naive(updated_at):
                updated_at = timezone.make_aware(updated_at, datetime_timezone.utc)
            score, created = SadhanaScore.objects.update_or_create(
                user=user, date=score_date, defaults={**values, 'updated_at': updated_at},
            )
            results.append({**_sadhana_data(score), 'userId': user.id, 'created': created})
            if created:
                created_dates.append(score_date.isoformat())
        if created_dates:
            dates = ', '.join(sorted(created_dates))
            mentors = User.objects.filter(mentees__mentee=user).distinct()
            for mentor in mentors:
                notification = Notification.objects.create(
                    sender_id=user.id,
                    receiver_id=mentor.id,
                    sender_name=user.full_name,
                    receiver_name=mentor.full_name,
                    type='sadhana',
                    status='pending',
                    message=f'{user.full_name} submitted Sadhana reports for {dates}.',
                )
                transaction.on_commit(
                    lambda notification=notification, mentor=mentor:
                    _push_sadhana_notification(notification, mentor)
                )
    return Response(results if is_batch else results[0], status=status.HTTP_200_OK)


def _push_sadhana_notification(notification, mentor):
    try:
        push_notification(notification, mentor)
    except Exception:
        logger.exception('Could not push Sadhana notification %s', notification.id)


@api_view(['GET'])
def get_sadhana_scores(request):
    user_id = request.query_params.get('userId')
    if not user_id:
        return Response({'error': 'userId is required'}, status=status.HTTP_400_BAD_REQUEST)
    if not _can_read_user(request, user_id):
        return Response({'error': 'No mentorship between these users.'}, status=status.HTTP_403_FORBIDDEN)

    scores = SadhanaScore.objects.filter(user_id=user_id)
    date_value = request.query_params.get('date')
    date_from = request.query_params.get('from')
    date_to = request.query_params.get('to')
    if date_value:
        parsed = parse_date(date_value)
        if not parsed:
            return Response({'error': 'date must be YYYY-MM-DD'}, status=status.HTTP_400_BAD_REQUEST)
        scores = scores.filter(date=parsed)
    if date_from:
        parsed = parse_date(date_from)
        if not parsed:
            return Response({'error': 'from must be YYYY-MM-DD'}, status=status.HTTP_400_BAD_REQUEST)
        scores = scores.filter(date__gte=parsed)
    if date_to:
        parsed = parse_date(date_to)
        if not parsed:
            return Response({'error': 'to must be YYYY-MM-DD'}, status=status.HTTP_400_BAD_REQUEST)
        scores = scores.filter(date__lte=parsed)
    mentor_id = request.query_params.get('mentor_id')
    reviews = {}
    comments_by_score = {}
    if mentor_id and mentor_id != str(user_id):
        mentor_comments = SadhanaReview.objects.filter(
            score__in=scores, mentor_id=mentor_id,
        )
        for comment in mentor_comments:
            comments_by_score.setdefault(comment.score_id, []).append(comment)
        reviews = {
            score_id: comments[0]
            for score_id, comments in comments_by_score.items()
            if comments
        }
    return Response([
        _sadhana_data(score, reviews.get(score.id), comments_by_score.get(score.id, []))
        for score in scores
    ], status=status.HTTP_200_OK)


@api_view(['POST'])
def review_sadhana_score(request):
    user_id = request.data.get('userId') or request.data.get('user')
    mentor_id = request.data.get('mentorId') or request.data.get('mentor_id')
    requested_dates = request.data.get('dates')
    if requested_dates is None:
        requested_dates = [request.data.get('date')]
    remarks = str(request.data.get('comment') or request.data.get('remarks') or '').strip()

    if not user_id or not mentor_id or not isinstance(requested_dates, list) or not remarks:
        return Response({'error': 'userId, mentorId, dates and comment are required'}, status=status.HTTP_400_BAD_REQUEST)
    if not Mentorship.objects.filter(mentor_id=mentor_id, mentee_id=user_id).exists():
        return Response({'error': 'No mentorship between these users.'}, status=status.HTTP_403_FORBIDDEN)

    score_dates = []
    for value in requested_dates:
        score_date = parse_date(str(value or ''))
        if not score_date:
            return Response({'error': 'dates must be YYYY-MM-DD'}, status=status.HTTP_400_BAD_REQUEST)
        score_dates.append(score_date)

    scores = list(SadhanaScore.objects.filter(user_id=user_id, date__in=score_dates).order_by('date'))
    if not scores:
        return Response({'error': 'No Sadhana scores found'}, status=status.HTTP_404_NOT_FOUND)

    reviewed_at = timezone.now()
    SadhanaReview.objects.bulk_create([
        SadhanaReview(
            score=score,
            mentor_id=mentor_id,
            status='approved',
            remarks=remarks,
            reviewed_at=reviewed_at,
        )
        for score in scores
    ])
    return Response({
        'dates': [score.date.isoformat() for score in scores],
        'comment': remarks,
        'status': 'approved',
    }, status=status.HTTP_200_OK)


@api_view(['GET', 'POST'])
def youtube_searches(request):
    if request.method == 'POST':
        user_id = request.data.get('user')
        searches = request.data.get('searches')
        if not user_id or not isinstance(searches, list):
            return Response({'error': 'user and searches are required'}, status=400)
        if not User.objects.filter(pk=user_id).exists():
            return Response({'error': 'User does not exist'}, status=404)
        with transaction.atomic():
            for item in searches:
                query = str(item.get('query') or '').strip()
                key = str(item.get('queryKey') or '').strip()
                try:
                    searched_at = parse_datetime(item.get('searchedAt') or '')
                    local_date = parse_date(item.get('date') or '')
                except (ValueError, TypeError):
                    return Response({'error': 'Invalid search date'}, status=400)
                if not query or not key or not searched_at or not local_date:
                    return Response({'error': 'Invalid search'}, status=400)
                previous = YouTubeSearch.objects.filter(user_id=user_id, query_key=key).first()
                if previous and previous.searched_at >= searched_at:
                    continue
                YouTubeSearch.objects.update_or_create(
                    user_id=user_id, query_key=key,
                    defaults={'query': query, 'searched_at': searched_at, 'local_date': local_date},
                )
        return Response({'ok': True})
    user_id = request.query_params.get('userId')
    if not user_id or not request.query_params.get('mentor_id'):
        return Response({'error': 'userId and mentor_id are required'}, status=400)
    if not _can_read_user(request, user_id):
        return Response({'error': 'No mentorship between these users.'}, status=403)
    try:
        start = parse_date(request.query_params.get('from') or '')
        end = parse_date(request.query_params.get('to') or '')
    except ValueError:
        return Response({'error': 'Invalid date range'}, status=400)
    if not start or not end or start > end:
        return Response({'error': 'Invalid date range'}, status=400)
    rows = YouTubeSearch.objects.filter(user_id=user_id, local_date__range=(start, end)).order_by('-searched_at')
    return Response([{'query': row.query, 'searchedAt': row.searched_at.isoformat(), 'date': row.local_date.isoformat()} for row in rows])


@api_view(['POST'])
def upload_video_report(request):
    data = request.data

    # Extract video and report parts
    video_data = data.get('video')
    report_data = data.get('report')

    if not video_data or not report_data:
        return Response({'error': 'Missing video or report data'}, status=status.HTTP_400_BAD_REQUEST)

    # Create the Video, or refresh the one already stored. get_or_create left a
    # row frozen as it was first seen: a video uploaded by an app version that
    # labelled everything non-YouTube 'drive' kept that type forever, and a
    # renamed file kept its old name. The client is the source of truth for all
    # four fields, so let a re-upload correct them.
    video_defaults = {
        'duration': int(video_data.get('duration') or 0),
        'type': video_data.get('type') or 'drive_file',
        'mimetype': video_data.get('mimetype') or 'application/octet-stream',
    }
    # Same reasoning as the name below: absent means "this client did not say",
    # not "there is no copy". An older build uploads no such key at all, and
    # blanking a stored id would take away the only way a mentor can play the
    # recording.
    if video_data.get('drive_file_id'):
        video_defaults['drive_file_id'] = video_data['drive_file_id']
    # Only when the client actually sent one — a report that arrives without a
    # name must not blank out the name already on the row.
    if video_data.get('name'):
        video_defaults['name'] = video_data['name']

    video_obj, _ = Video.objects.update_or_create(
        videoId=video_data['videoId'],
        defaults=video_defaults,
    )

    # Make sure the user exists
    try:
        user_obj = User.objects.get(id=report_data['user'])
    except User.DoesNotExist:
        return Response({'error': 'User does not exist'}, status=status.HTTP_404_NOT_FOUND)

    # Prepare data for VideoWatchReport
    try:
        report_obj, created = VideoWatchReport.objects.update_or_create(
            user=user_obj,
            video=video_obj,
            date=report_data['date'],
            defaults={
                'watchedIntervals': report_data['watchedIntervals'],
                'todayIntervals': report_data['todayIntervals'],
                # .get, not [...]: an older build uploads a payload without it,
                # and a KeyError there would reject the whole report.
                'clockIntervals': report_data.get('clockIntervals', []),
                'lastWatchedAt': parse_datetime(report_data['lastWatchedAt']),
                'lastWatchTime': int(report_data['lastWatchTime']),
                'watchTimePerDay': int(report_data['watchTimePerDay']),
                'newWatchTimePerDay': int(report_data['newWatchTimePerDay']),
                'unfltrdWatchTimePerDay': int(report_data['unfltrdWatchTimePerDay']),
            }
        )
    except IntegrityError as e:
        return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    return Response({
        'message': 'Video report saved successfully',
        'videoId': video_obj.videoId,
        'user': user_obj.id,
        'date': report_data['date'],
        'created': created
    }, status=status.HTTP_201_CREATED)



@api_view(['GET'])
def monthly_watch_time_view(request):
    user_id = request.GET.get('userId')
    start_date = request.GET.get('startDate')
    end_date = request.GET.get('endDate')

    if not user_id or not start_date or not end_date:
        return Response({'error': 'Missing required parameters'}, status=status.HTTP_400_BAD_REQUEST)

    queryset = (
        VideoWatchReport.objects
        .filter(user_id=user_id, date__range=[start_date, end_date])
        .values('date')
        .annotate(
            totalWatchTime=Sum('watchTimePerDay'),
            totalNewWatchTime=Sum('newWatchTimePerDay'),
            totalUnfltrdWatchTime=Sum('unfltrdWatchTimePerDay'),
        )
        .order_by('date')
    )

    data = {
        entry['date'].isoformat(): {
            'totalWatchTime': entry['totalWatchTime'] or 0,
            'totalNewWatchTime': entry['totalNewWatchTime'] or 0,
            'totalUnfltrdWatchTime': entry['totalUnfltrdWatchTime'] or 0,
        }
        for entry in queryset
    }

    return Response(data, status=status.HTTP_200_OK)

from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .models import VideoWatchReport
from datetime import datetime

@api_view(['GET'])
def get_watch_history_by_date(request):
    date_str = request.GET.get('date')
    user_id = request.GET.get('userId')

    if not date_str or not user_id:
        return Response({"error": "Missing 'date' or 'userId'."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return Response({"error": "Invalid date format. Expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

    reports = VideoWatchReport.objects.filter(user_id=user_id, date=date).select_related('video').order_by('-lastWatchedAt')

    data = [
        {
            "id": r.id,
            "userId": r.user_id,
            "videoId": r.video.videoId,
            "watchedIntervals": r.watchedIntervals,
            "todayIntervals": r.todayIntervals,
            "date": r.date.isoformat(),
            "lastWatchedAt": r.lastWatchedAt.isoformat(),
            "lastWatchTime": r.lastWatchTime,
            "watchTimePerDay": r.watchTimePerDay,
            "newWatchTimePerDay": r.newWatchTimePerDay,
            "unfltrdWatchTimePerDay": r.unfltrdWatchTimePerDay,

            "videoNameInfo": r.video.name,
            "duration": r.video.duration,
            "source_type": r.video.type,
            "mimetype": r.video.mimetype,
            # Empty for everything but a shared device file. The client reads
            # it straight onto the row it builds, which is what makes a
            # mentee's recording play from the report without waiting on any
            # other sync.
            "drive_file_id": r.video.drive_file_id,
        }
        for r in reports
    ]

    return Response(data, status=status.HTTP_200_OK)


@api_view(['GET'])
def get_watch_history_by_range(request):
    user_id = request.GET.get('userId')
    date_from = request.GET.get('from')
    date_to = request.GET.get('to')
    mentor_id = request.GET.get('mentor_id')

    if not user_id or not date_from or not date_to or not mentor_id:
        return Response({'error': "'userId', 'mentor_id', 'from' and 'to' are required."}, status=400)
    try:
        start = date_type.fromisoformat(date_from)
        end = date_type.fromisoformat(date_to)
    except ValueError:
        return Response({'error': 'from and to must be YYYY-MM-DD.'}, status=400)
    if start > end:
        return Response({'error': 'from must not be after to.'}, status=400)
    if str(mentor_id) != str(user_id) and not Mentorship.objects.filter(
        mentor_id=mentor_id, mentee_id=user_id,
    ).exists():
        return Response({'error': 'No mentorship between these users.'}, status=403)

    reports = (
        VideoWatchReport.objects
        .filter(user_id=user_id, date__range=(start, end))
        .select_related('video')
        .order_by('-lastWatchedAt')
    )
    grouped = {}
    for report in reports:
        video = report.video
        row = grouped.setdefault(video.videoId, {
            'id': video.id,
            'userId': user_id,
            'videoId': video.videoId,
            'watchedIntervals': [],
            'todayIntervals': [],
            'date': report.date.isoformat(),
            'lastWatchedAt': report.lastWatchedAt.isoformat(),
            'lastWatchTime': 0,
            'watchTimePerDay': 0,
            'newWatchTimePerDay': 0,
            'unfltrdWatchTimePerDay': 0,
            'videoNameInfo': video.name,
            'duration': video.duration,
            'source_type': video.type,
            'mimetype': video.mimetype,
            'drive_file_id': video.drive_file_id,
        })
        row['watchedIntervals'].extend(report.watchedIntervals or [])
        row['todayIntervals'].extend(report.todayIntervals or [])
        row['lastWatchTime'] += report.lastWatchTime
        row['watchTimePerDay'] += report.watchTimePerDay
        row['newWatchTimePerDay'] += report.newWatchTimePerDay
        row['unfltrdWatchTimePerDay'] += report.unfltrdWatchTimePerDay
        if report.lastWatchedAt.isoformat() > row['lastWatchedAt']:
            row['lastWatchedAt'] = report.lastWatchedAt.isoformat()
            row['date'] = report.date.isoformat()

    return Response(list(grouped.values()), status=status.HTTP_200_OK)


@api_view(['GET'])
def get_hourly_watch_map(request):
    """
    The raw clock intervals a user recorded over the last `days` days, so a
    mentor can draw their mentee's time-of-day map.

    Returns the intervals rather than hour buckets on purpose. They are epoch
    milliseconds - absolute instants - and turning them into "hours of the day"
    needs a timezone. Bucketing here would use the server's, which is nobody's;
    the app already has the code to do it against a real clock, and this feeds
    the same function the local map uses.

    Scoped to a mentorship: watch history is personal, and a plain userId in a
    query string is not an authorisation.
    """
    mentor_id = request.query_params.get('mentor_id')
    user_id = request.query_params.get('userId')

    # An explicit window when the caller has one - the app asks for whichever
    # week the calendar is showing, which is not always the last seven days.
    date_from = request.query_params.get('from')
    date_to = request.query_params.get('to')

    try:
        days = int(request.query_params.get('days', 7))
    except (TypeError, ValueError):
        days = 7
    days = max(1, min(days, 31))

    if not user_id:
        return Response({'error': 'userId is required.'}, status=400)

    # A mentor may read a mentee's; anyone may read their own.
    if mentor_id and mentor_id != user_id:
        if not Mentorship.objects.filter(
            mentor_id=mentor_id, mentee_id=user_id
        ).exists():
            return Response(
                {'error': 'No mentorship between these users.'}, status=403
            )
    elif not mentor_id:
        return Response({'error': 'mentor_id is required.'}, status=400)

    # A day either side of the window. `date` is the UTC day the row was
    # written under, while the intervals are bucketed against a local clock, so
    # the edges of a local day can sit under a neighbouring UTC date and a
    # tight filter would drop them. The intervals decide where each slice
    # lands, so a surplus row costs nothing.
    one_day = timedelta(days=1)

    if date_from:
        try:
            since = date_type.fromisoformat(date_from) - one_day
        except ValueError:
            return Response({'error': 'from must be YYYY-MM-DD.'}, status=400)
    else:
        since = timezone.now().date() - timedelta(days=days)

    rows = VideoWatchReport.objects.filter(user_id=user_id, date__gte=since)

    if date_to:
        try:
            rows = rows.filter(
                date__lte=date_type.fromisoformat(date_to) + one_day
            )
        except ValueError:
            return Response({'error': 'to must be YYYY-MM-DD.'}, status=400)

    rows = rows.values_list('date', 'clockIntervals')

    by_date = defaultdict(list)
    for date, intervals in rows:
        by_date[date.isoformat()].extend(intervals or [])

    return Response(
        {
            'userId': user_id,
            'days': days,
            'records': [
                {'date': date, 'clockIntervals': intervals}
                for date, intervals in sorted(by_date.items())
            ],
        },
        status=200,
    )
