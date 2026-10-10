from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from mentor_mentee.models import User

from .models import VerseMatch


@api_view(['POST'])
def upload_feedback(request):
    """Store explicit right/wrong ratings for matched verses or songs."""
    rows = request.data.get('rows')
    if not isinstance(rows, list):
        return Response(
            {'error': 'Expected {"rows": [...]}'} ,
            status=status.HTTP_400_BAD_REQUEST,
        )

    user_id = request.data.get('userId')
    user = User.objects.filter(id=user_id).first() if user_id else None
    stored = 0
    skipped = 0

    for row in rows:
        row = row or {}
        key = row.get('key')
        verdict = row.get('verdict')
        if not key or verdict not in ('right', 'wrong'):
            skipped += 1
            continue

        VerseMatch.objects.update_or_create(
            key=str(key)[:255],
            defaults={
                'verdict': verdict,
                'user': user,
                'verse_id': str(row.get('id') or '')[:64],
                'ref': str(row.get('ref') or '')[:255],
                'kind': str(row.get('kind') or '')[:32],
            },
        )
        stored += 1

    user_rows = (
        VerseMatch.objects.filter(user=user)
        if user
        else VerseMatch.objects.filter(user__isnull=True)
    )
    counts = {
        'right': user_rows.filter(verdict='right').count(),
        'wrong': user_rows.filter(verdict='wrong').count(),
    }
    return Response({
        'stored': stored,
        'skipped': skipped,
        'userId': user.id if user else None,
        'counts': counts,
    })
