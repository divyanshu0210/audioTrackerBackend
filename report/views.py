from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .models import Video, VideoWatchReport
from mentor_mentee.models import User, Mentorship
from django.utils import timezone
from collections import defaultdict
from datetime import date as date_type, timedelta
from django.utils.dateparse import parse_datetime
from django.db import IntegrityError
from django.db.models import Sum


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
