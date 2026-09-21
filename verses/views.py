from collections import defaultdict

from django.core.cache import cache
from django.db.models import Count, Q
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from mentor_mentee.models import User

from .models import NEGATIVE, POSITIVE, VerseMatch

# How many showings a verse needs before its wrong-rate means anything. Below
# this, one unlucky lecture makes a verse look like a magnet.
MIN_SHOWINGS = 8

# ...and how many different people have to have seen it go wrong.
#
# This is the guard that matters, and the reason rows carry a user at all. A
# verse can be wrong eight times in one person's library because of what that
# person listens to - the same lecture replayed, one reciter the model reads
# badly - and penalising it for everybody on that evidence would be reading one
# listener's habits as a property of the corpus. Two people disagreeing about
# the same verse is a much stronger claim than one person saying it twice.
MIN_DISTINCT_USERS = 2

# The wrong-rate at which a verse is treated as over-triggering rather than
# merely sometimes wrong.
MAGNET_RATE = 0.4


@api_view(['POST'])
def upload_feedback(request):
    """Take a batch of decided matches from a device.

    Idempotent on `key`. The client holds its rows until this returns 2xx, so a
    flush interrupted halfway will offer some of them a second time - and that
    has to be harmless, or a flaky connection quietly doubles every count the
    analysis below depends on.

    Accepts partial rows. The cited path carries almost no evidence and a
    citation can still be wrong, so a row with nothing but a verdict is worth
    keeping.
    """
    rows = request.data.get('rows')
    if not isinstance(rows, list):
        return Response(
            {'error': 'Expected {"rows": [...]}'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    user = None
    user_id = request.data.get('userId')
    if user_id:
        user = User.objects.filter(id=user_id).first()

    stored = 0
    skipped = 0
    for row in rows:
        key = (row or {}).get('key')
        if not key:
            skipped += 1
            continue

        def number(name, cast):
            value = row.get(name)
            if value is None:
                return None
            try:
                return cast(value)
            except (TypeError, ValueError):
                return None

        VerseMatch.objects.update_or_create(
            key=str(key)[:255],
            defaults={
                'verdict': row.get('verdict') or 'shown',
                'user': user,
                'verse_id': str(row.get('id') or '')[:64],
                'ref': str(row.get('ref') or '')[:255],
                'kind': str(row.get('kind') or '')[:32],
                'source': str(row.get('source') or '')[:16],
                'position': number('position', int) or 0,
                'run_chars': number('runChars', int),
                'solid_ratio': number('solidRatio', float),
                'coverage': number('coverage', float),
                'confidence': number('confidence', float),
                'votes': number('votes', int),
                'decided_at': parse_datetime(row['at']) if row.get('at') else None,
            },
        )
        stored += 1

    return Response({'stored': stored, 'skipped': skipped})


def _percentiles(values, points=(0.05, 0.25, 0.5, 0.75, 0.95)):
    """Percentiles without numpy, which this server does not carry."""
    if not values:
        return {}
    ordered = sorted(values)
    out = {}
    for p in points:
        index = min(len(ordered) - 1, max(0, int(round(p * (len(ordered) - 1)))))
        out[f'p{int(p * 100)}'] = round(ordered[index], 3)
    return out


@api_view(['GET'])
def thresholds(request):
    """Where each gate should sit, given what people have said.

    For every number the app gates on, the spread of that number across matches
    people called right and across matches they called wrong. A threshold
    belongs between the two distributions; where they overlap heavily, that gate
    is not separating anything and the overlap is the finding.

    Only `source=heard` is counted. A citation heard out loud was not a
    judgement the matcher made, so including it would flatter every gate.
    """
    rows = VerseMatch.objects.filter(source='heard').values(
        'verdict', 'run_chars', 'solid_ratio', 'coverage', 'confidence', 'votes',
    )

    good = defaultdict(list)
    bad = defaultdict(list)
    for row in rows:
        bucket = good if row['verdict'] in POSITIVE else (
            bad if row['verdict'] in NEGATIVE else None
        )
        # 'shown' means nobody said anything, which is not agreement. Counting
        # it as either would swamp the signal, since most rows are 'shown'.
        if bucket is None:
            continue
        for field in ('run_chars', 'solid_ratio', 'coverage', 'confidence', 'votes'):
            if row[field] is not None:
                bucket[field].append(row[field])

    report = {}
    for field in ('run_chars', 'solid_ratio', 'coverage', 'confidence', 'votes'):
        report[field] = {
            'right': _percentiles(good[field]),
            'wrong': _percentiles(bad[field]),
            'n_right': len(good[field]),
            'n_wrong': len(bad[field]),
        }

    total = VerseMatch.objects.count()
    return Response({
        'rows_total': total,
        'rows_labelled': sum(len(v) for v in good.values()) and True or False,
        'note': (
            'A threshold belongs between the two distributions. Heavy overlap '
            'means that gate separates nothing.'
        ),
        'features': report,
    })


@api_view(['GET'])
def magnets(request):
    """Verses that are wrong far more often than the rest.

    These exist and they are structural rather than bad luck: short records
    built from syllables every verse shares, which the matcher keeps landing
    on. One person finds two or three of them; this is the question that only
    makes sense to ask across everybody.

    The answer is meant to become a penalty list the app fetches - those records
    needing a higher bar than the rest rather than being removed, since any of
    them can genuinely be recited.
    """
    rows = (
        VerseMatch.objects.filter(source='heard')
        .values('verse_id', 'ref')
        .annotate(
            showings=Count('id'),
            wrong=Count('id', filter=Q(verdict__in=NEGATIVE)),
            right=Count('id', filter=Q(verdict__in=POSITIVE)),
            # Distinct people who found it wrong, not distinct people overall:
            # a verse seen by fifty and disliked by one is not a magnet.
            complainants=Count(
                'user', filter=Q(verdict__in=NEGATIVE), distinct=True,
            ),
        )
        .filter(showings__gte=MIN_SHOWINGS)
    )

    found = []
    for row in rows:
        judged = row['wrong'] + row['right']
        if not judged:
            continue
        rate = row['wrong'] / judged
        # An unattributed row counts towards the rate but cannot vouch for
        # breadth, so a body of anonymous rows never produces a magnet on its
        # own. That is intended rather than an oversight: with no idea who saw
        # what, there is no way to tell a corpus-wide problem from one person's
        # listening, and penalising a verse for everybody is not a guess worth
        # making.
        if rate >= MAGNET_RATE and row['complainants'] >= MIN_DISTINCT_USERS:
            found.append({
                'id': row['verse_id'],
                'ref': row['ref'],
                'showings': row['showings'],
                'wrong': row['wrong'],
                'right': row['right'],
                'complainants': row['complainants'],
                'wrong_rate': round(rate, 3),
            })

    found.sort(key=lambda r: (-r['wrong_rate'], -r['showings']))
    return Response({
        'min_showings': MIN_SHOWINGS,
        'min_distinct_users': MIN_DISTINCT_USERS,
        'magnet_rate': MAGNET_RATE,
        'count': len(found),
        'verses': found,
    })


# Before any number is allowed to move, this many rows that actually carry a
# verdict. Below it the percentiles are noise wearing a decimal point.
MIN_LABELLED = 40

# ...of which at least this many on each side. Forty rows that are all positive
# say nothing about where to put a threshold.
MIN_PER_CLASS = 12

# What fraction of the verses shown must be right.
#
# The asymmetry is the whole design of this feature and it belongs here rather
# than in a comment somewhere: a wrong verse under the player is worse than no
# verse, because the person cannot tell it is wrong without already knowing the
# answer. So the threshold is chosen as the most permissive one that still keeps
# this much precision - recall is maximised subject to being right, rather than
# the other way round.
TARGET_PRECISION = 0.9

# ...and how much of what was right must survive the cut.
#
# Precision on its own is trivially gamed by refusing to answer. Two
# distributions that overlap completely still have a pure region at the very
# top, and a sweep looking only at precision will happily find it: measured on
# deliberately mushy data, it chose a cut keeping one correct match in six and
# called it perfect. That configuration would leave the panel silent through
# every lecture, and it would arrive looking like a confident improvement.
#
# So a cut has to keep most of what was right as well as being right. Failing
# both is the useful answer - it means this number does not separate the classes
# and the shipped value should stand.
MIN_RECALL = 0.5

# How long a computed configuration stands before it is worked out again.
#
# Every device asks for this each time the player opens, and the answer is the
# same for all of them. Recomputing per request would have the whole table
# scanned four times over for each person pressing play - and for nothing, since
# a threshold that moved on every arriving row would be thrashing rather than
# tuning. An hour old is as good as current for a number meant to change a few
# times in the feature's life.
CONFIG_TTL_SECONDS = 3600
CONFIG_CACHE_KEY = 'verses:config'

# The most rows any one sweep will look at, newest first.
#
# A bound on the work rather than a judgement about the data. Recent rows also
# describe the thresholds as they are now, which is what is being tuned.
MAX_ROWS = 5000


def _labelled(field):
    """Every labelled value of one field, with the weight it carries.

    Weighted by user, not pooled. One enthusiastic listener producing two
    hundred rows would otherwise set the thresholds for everybody - their
    phone, their reciters, their room. Each person's rows sum to 1 regardless
    of how many they sent, so breadth counts and volume does not.

    Rows with no user share a single notional weight between them, for the same
    reason: an anonymous crowd cannot be told from one anonymous enthusiast.
    """
    rows = (
        VerseMatch.objects
        .filter(source='heard', **{f'{field}__isnull': False})
        .exclude(verdict='shown')
        .order_by('-received_at')
        .values_list('user_id', 'verdict', field)[:MAX_ROWS]
    )

    per_user = defaultdict(list)
    for user_id, verdict, value in rows:
        per_user[user_id].append((verdict, value))

    samples = []
    for entries in per_user.values():
        weight = 1.0 / len(entries)
        for verdict, value in entries:
            samples.append((value, verdict in POSITIVE, weight))
    return samples


def _best_threshold(samples):
    """The most permissive cut that still keeps TARGET_PRECISION at MIN_RECALL.

    Above the cut a match is shown, below it nothing is - so precision is how
    much of what was shown was right, and recall is how much of what was right
    survived.

    Walked from the top down, accumulating as it goes. The obvious way to write
    this is to try each candidate and re-scan the samples to score it, which is
    quadratic and was: at ten thousand rows that is a hundred million
    comparisons per field, on an endpoint every device calls when the player
    opens. Sorting once and carrying running totals gives the same answer for
    the cost of the sort.

    Returns None when no cut qualifies: that means this number does not separate
    the two classes, and the honest response is to leave the shipped value alone
    rather than pick the least bad point on a useless curve.
    """
    if not samples:
        return None

    total_positive = sum(w for _, good, w in samples if good)
    if not total_positive:
        return None

    # Descending, so each step makes the cut more permissive. The last cut that
    # qualifies is therefore the lowest one that does, which is what is wanted:
    # show as much as possible while staying right.
    ordered = sorted(samples, key=lambda s: -s[0])

    best = None
    kept = 0.0
    right = 0.0
    index = 0
    while index < len(ordered):
        candidate = ordered[index][0]

        # Everything equal to this value belongs to the same cut - `value >=
        # candidate` cannot include some of them and not others.
        while index < len(ordered) and ordered[index][0] == candidate:
            _, good, weight = ordered[index]
            kept += weight
            if good:
                right += weight
            index += 1

        if kept:
            precision = right / kept
            recall = right / total_positive
            if precision >= TARGET_PRECISION and recall >= MIN_RECALL:
                best = {'value': round(candidate, 3),
                        'precision': round(precision, 3),
                        'recall': round(recall, 3)}

    return best


def _tuned(field, setting, shipped, low, high):
    """What a gate should be, or None to leave it as shipped."""
    samples = _labelled(field)
    positives = sum(1 for _, good, _ in samples if good)
    negatives = len(samples) - positives

    if len(samples) < MIN_LABELLED or positives < MIN_PER_CLASS or negatives < MIN_PER_CLASS:
        return None, {'n': len(samples), 'right': positives, 'wrong': negatives,
                      'status': 'not enough yet'}

    best = _best_threshold(samples)
    if not best:
        return None, {'n': len(samples), 'right': positives, 'wrong': negatives,
                      'status': f'no cut reaches {TARGET_PRECISION:.0%} precision '
                                f'at {MIN_RECALL:.0%} recall - this number does '
                                f'not separate right from wrong'}

    # Clamped to the same range the app enforces on its side. Two guards for one
    # value is deliberate: this one keeps a bad number out of the response, and
    # the app's keeps a bad response out of the matcher.
    value = max(low, min(high, best['value']))
    return value, {'n': len(samples), 'right': positives, 'wrong': negatives,
                   'status': 'tuned', 'shipped': shipped,
                   'precision': best['precision'], 'recall': best['recall']}


@api_view(['GET'])
def config(request):
    """What the app should use, rather than what it was shipped with.

    Fetched by the client so a threshold can be corrected without an APK. It
    returns the current defaults until there is enough data to move them - the
    point is that the mechanism exists before it is needed, so that the day the
    numbers say something, acting on them is a config change.

    `penalise` is the magnet list: verse ids that need a higher bar because they
    are matched wrongly far more often than the rest.
    """
    cached = cache.get(CONFIG_CACHE_KEY)
    if cached is not None:
        return Response(cached)

    penalise = []
    if VerseMatch.objects.filter(source='heard').exists():
        response = magnets(request._request)
        penalise = [v['id'] for v in response.data.get('verses', [])]

    # Mirrors the constants the app ships with. Anything not tuned below is
    # returned unchanged, so a client always gets a complete configuration and
    # never has to reason about missing keys.
    values = {
        'minConfidence': 0.35,
        'minSolidRatio': 0.22,
        'minRunChars': 26,
        'strongRunChars': 55,
        'strongSolidRatio': 0.35,
        'corroboration': 2,
    }

    # The gates that are a simple "this much or more", which are the ones a
    # threshold sweep can speak about. corroboration and the strong-path pair
    # interact with each other and with time, and a single cut on one of them
    # would be measuring the others.
    basis = {}
    for name, field, low, high in (
        ('minConfidence', 'confidence', 0.0, 0.9),
        ('minSolidRatio', 'solid_ratio', 0.05, 0.6),
        ('minRunChars', 'run_chars', 15, 60),
    ):
        tuned, why = _tuned(field, name, values[name], low, high)
        if tuned is not None:
            values[name] = tuned
        basis[name] = why

    payload = {
        **values,
        'penalise': penalise,
        # Why each number is what it is. Not read by the app - it is here so
        # that a threshold which moved can be explained, and so that a number
        # which did not move says what it was waiting for.
        'basis': basis,
    }
    cache.set(CONFIG_CACHE_KEY, payload, CONFIG_TTL_SECONDS)
    return Response(payload)
