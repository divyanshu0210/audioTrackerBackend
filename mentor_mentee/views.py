
import requests
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .serializers import UserSerializer
from .models import User, MentorshipRequest, Mentorship
from .serializers import *
from notifications.models import *
from notifications.utils import *
from firebase.models import *
from firebase.firebaseUtils.fcm import send_fcm_notification, wake_user
from django.utils import timezone

# NOTIFICATION_SERVER_URL = "http://10.11.26.220:1000/notifications/create/"
NOTIFICATION_SERVER_URL = "https://at-notif-backend0210.onrender.com/notifications/create/"


@api_view(['POST'])
def create_user(request):
    serializer = UserSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
def list_users(request):
    users = User.objects.all()
    serializer = UserSerializer(users, many=True)
    return Response(serializer.data)

# //////////////////////////////////////////////////////////////////
@api_view(['POST'])
def check_email(request):
    email = request.data.get('email')
    print(f"Checking email: {email}")

    if not email:
        return Response({'error': 'Email is required'}, status=400)

    try:
        user = User.objects.get(email=email)
        return Response({
            'message': 'User exists',
            'user_id': user.id,
            'full_name': user.full_name,
            'email': user.email,
            'photo_url': user.photo_url,
        }, status=200)
    except User.DoesNotExist:
        return Response({'error': 'User not found'}, status=404)


# //////////////////////////////////////////////////////////////////


@api_view(['POST'])
def send_mentorship_request(request):
    sender_id = request.data.get('sender_id')
    receiver_email = request.data.get('receiver_email')
    request_type = request.data.get('request_type')  # 'mentor' or 'mentee'
    print(sender_id,receiver_email,request_type)

    try:
        sender = User.objects.get(id=sender_id)
        receiver = User.objects.get(email=receiver_email)
    except User.DoesNotExist:
        return Response({'error': 'Sender or receiver does not exist'}, status=400)
    
    if(sender.id==receiver.id):
         return Response({'error': 'Request cannot be send to self'}, status=400)

    # Check if request already exists from sender to receiver
    existing_request = MentorshipRequest.objects.filter(sender=sender, receiver=receiver).first()
    if existing_request:
        if existing_request.status == "rejected":
            existing_request.delete()
        else :   
            return Response({
                'error': f"{existing_request.receiver.full_name} is already the {existing_request.type} of {existing_request.sender.full_name}"
            }, status=400)

    # Check if reverse request exists (receiver already sent one to sender)
    reverse_request = MentorshipRequest.objects.filter(sender=receiver, receiver=sender).first()
    if reverse_request:
        if reverse_request.status == "rejected":
            reverse_request.delete()
        else :
            return Response({
                'error': f"{reverse_request.receiver.full_name} is already the {reverse_request.type} of {reverse_request.sender.full_name}"
            }, status=400)

    request_obj = MentorshipRequest.objects.create(
        sender=sender,
        receiver=receiver,
        type = request_type,
    )


    notification = Notification.objects.create(
            sender_id=sender.id,
            receiver_id=receiver.id,
            sender_name=sender.full_name,
            receiver_name=receiver.full_name,
            type=request_type,
            status='pending',
        )
    
    push_notification(notification, receiver)
    # notification.status = 'sent'
    # notification.save()


    return Response({'message': 'Request sent successfully'}, status=201)

#API to accept/reject a request
@api_view(['POST'])
def respond_mentorship_request(request):
    request_id = request.data.get('request_id')
    action = request.data.get('action')  # 'approve' or 'reject'

    try:
        req = MentorshipRequest.objects.get(id=request_id)
        mentee_user = None
        mentor_user = None
        if action == 'approve':
            req.status = 'approved'
            if req.type =="mentor":
             mentor_user, mentee_user = req.receiver, req.sender
            if req.type =="mentee":
             mentor_user, mentee_user = req.sender, req.receiver
            if mentor_user and mentee_user:
             Mentorship.objects.create(mentor=mentor_user, mentee=mentee_user)
        elif action == 'reject':
            req.status = 'rejected'
        else:
            return Response({'error': 'Invalid action'}, status=400)
        
        req.save()

        notification = Notification.objects.create(
            sender_id=req.receiver.id,
            receiver_id=req.sender.id,
            sender_name=req.receiver.full_name,
            receiver_name=req.sender.full_name,
            type=req.status,
            status='pending',
        )
    
        push_notification(notification, req.sender)

        # Silent, to both, and separate from the visible one above.
        #
        # The visible push carries a notification block, which on Android a
        # killed app hands to the system tray without ever running the app's
        # handler — so it cannot be relied on to make anything happen. These
        # can: a data-only message starts the process and runs the background
        # handler, which is what lets a mentee grant Drive access without ever
        # opening the app, and their mentor read it afterwards.
        #
        # The mentee is the one that matters — nothing downstream can happen
        # until their device has granted — but the mentor is woken too so the
        # new mentorship is on their list either way.
        if action == 'approve' and mentee_user and mentor_user:
            wake_user(mentee_user, {
                'type': 'mentorship_changed',
                'role': 'mentee',
                'mentorId': str(mentor_user.id),
            })
            wake_user(mentor_user, {
                'type': 'mentorship_changed',
                'role': 'mentor',
                'menteeId': str(mentee_user.id),
            })
        # notification.status = 'sent'
        # notification.save()


        return Response({'message': f'Request {action}d successfully'})
    except MentorshipRequest.DoesNotExist:
        return Response({'error': 'Request not found'}, status=404)


#API to cancel a request
@api_view(['POST'])
def cancel_mentorship_request(request):
    request_id = request.data.get('request_id')
    try:
        req = MentorshipRequest.objects.get(id=request_id)
        
        notification = Notification.objects.create(
            sender_id=req.sender.id,
            receiver_id=req.receiver.id,
            sender_name=req.sender.full_name,
            receiver_name=req.receiver.full_name,
            type="cancelled",
            status='pending',
        )
    
        push_notification(notification, req.receiver)
        # notification.status = 'sent'
        # notification.save()


        req.delete()
        return Response({'message': 'Request cancelled successfully'})
    except MentorshipRequest.DoesNotExist:
        return Response({'error': 'Request not found'}, status=404)

    
#  API to fetch requests (sent & received)
@api_view(['GET'])
def get_mentorship_requests(request, user_id):
    sent = MentorshipRequest.objects.filter(sender_id=user_id,status='pending')
    received = MentorshipRequest.objects.filter(receiver_id=user_id,status='pending')

    return Response({
        'sent_requests': MentorshipRequestSerializer(sent, many=True).data,
        'received_requests': MentorshipRequestSerializer(received, many=True).data,
    })

@api_view(['GET'])
def get_mentors_and_mentees(request, user_id):
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return Response({"error": "User not found"}, status=404)

    # Mentees: People this user is mentoring
    mentees_qs = Mentorship.objects.filter(mentor=user).select_related('mentee')
    mentees = [mentorship.mentee for mentorship in mentees_qs]

    # Mentors: People mentoring this user
    mentors_qs = Mentorship.objects.filter(mentee=user).select_related('mentor')
    mentors = [mentorship.mentor for mentorship in mentors_qs]

    # The mentee rows carry the folder their notes can be read from, so a
    # mentor learns that their mentee's device has granted access as part of a
    # list they fetch anyway — no extra request, and no finding out by trying.
    # Empty means "not shared yet", which is a different thing from "no notes"
    # and worth being able to say so.
    mentee_data = UserSerializer(mentees, many=True).data
    folders = {m.mentee_id: m.notes_folder_id for m in mentees_qs}
    for row in mentee_data:
        row["notes_folder_id"] = folders.get(row.get("id"), "")

    # And on the mentor rows, which folder this user has already published to
    # each of them. That makes the server the record of what has been shared,
    # so the sharing code needs no local bookkeeping to know what is already
    # done — and nothing to migrate when that code moves between languages.
    mentor_data = UserSerializer(mentors, many=True).data
    published = {m.mentor_id: m.notes_folder_id for m in mentors_qs}
    for row in mentor_data:
        row["notes_folder_id"] = published.get(row.get("id"), "")

    return Response({
        "mentors": mentor_data,
        "mentees": mentee_data
    })


@api_view(['POST'])
def notes_updated(request):
    """
    A mentee's device reporting that it has just uploaded new backup files.

    Only that device knows — the upload goes straight from the phone to their
    own Drive, never through here. Without being told, a mentor could only
    find out by asking Drive on a timer, which means asking many times per
    change and still being late. This says it once, when it happens.

    Nothing about the notes themselves passes through: only that there is
    something new to go and read.
    """
    user_id = request.data.get('user_id')
    if not user_id:
        return Response({'error': 'user_id is required.'}, status=400)

    # Only mentors who can actually read it. A mentorship whose folder has not
    # been published yet has nothing to fetch, and waking it would send the
    # worker to look at a folder it cannot open.
    mentorships = Mentorship.objects.filter(
        mentee_id=user_id
    ).exclude(notes_folder_id="").select_related('mentor')

    # Five minutes, because that is about how long this stays true. A mentor
    # only acts on it while they have this mentee's report open, and if they
    # were not looking when it was sent they will fetch on opening it anyway.
    # Kept short so a busy day's worth of these cannot fill the hundred-slot
    # queue FCM keeps for an offline device and take the grant with it.
    NOTES_UPDATED_TTL = 5 * 60

    woken = 0
    for mentorship in mentorships:
        wake_user(mentorship.mentor, {
            'type': 'notes_updated',
            'menteeId': str(user_id),
        }, ttl_seconds=NOTES_UPDATED_TTL)
        woken += 1

    return Response({'status': 'ok', 'woken': woken}, status=200)


@api_view(['POST'])
def publish_notes_folder(request):
    """
    A mentee's device reporting that it has shared its backup folder with one
    of its mentors.

    Only the mentee's device can know this — the grant happens there, against
    their own Drive — so this is the one moment the fact exists anywhere it can
    be written down. Storing it is what lets the mentor stop guessing; the push
    below is only so they do not have to wait for their next refresh to find
    out.
    """
    mentor_id = request.data.get('mentor_id')
    mentee_id = request.data.get('mentee_id')
    folder_id = request.data.get('folder_id') or ""

    if not mentor_id or not mentee_id:
        return Response(
            {'error': 'mentor_id and mentee_id are required.'}, status=400
        )

    try:
        mentorship = Mentorship.objects.get(
            mentor_id=mentor_id, mentee_id=mentee_id
        )
    except Mentorship.DoesNotExist:
        return Response({'error': 'No mentorship between these users.'}, status=404)

    # An unchanged value still returns 200, but pushes nothing: syncBackupSharing
    # runs on every connection refresh, and waking the mentor each time would
    # turn a one-off handshake into a recurring one.
    unchanged = mentorship.notes_folder_id == folder_id
    mentorship.notes_folder_id = folder_id
    mentorship.notes_shared_at = timezone.now() if folder_id else None
    mentorship.save(update_fields=['notes_folder_id', 'notes_shared_at'])

    if folder_id and not unchanged:
        # Silent: the mentor never asked about any of this. It wakes their app
        # so the notes are already downloaded by the time they look.
        wake_user(mentorship.mentor, {
            'type': 'notes_shared',
            'menteeId': str(mentee_id),
        })

    return Response({'status': 'ok', 'changed': not unchanged}, status=200)
    
# //////////////////////////////////////////////////////////////////
@api_view(['GET'])
def get_received_requests(request, user_id):
    requests = MentorshipRequest.objects.filter(receiver_id=user_id, status='pending')
    serializer = MentorshipRequestSerializer(requests, many=True)
    return Response(serializer.data)

# //////////////////////////////////////////////////////////////////


# @api_view(["POST"])
# def create_group(request):
#     mentee_ids = request.data.get("mentees", [])
#     if not mentee_ids or not isinstance(mentee_ids, list):
#         return Response(
#             {"error": "At least one mentee must be provided."},
#             status=status.HTTP_400_BAD_REQUEST
#         )

#     # Extract group data (without mentees)
#     group_data = {
#         "name": request.data.get("name"),
#         "mentor_id": request.data.get("mentor_id")
#     }
#     serializer = MentorGroupSerializer(data=group_data)

#     if serializer.is_valid():
#         group = serializer.save()

#         # Add mentees to group
#         memberships = []
#         for mentee_id in mentee_ids:
#             try:
#                 mentee = User.objects.get(pk=mentee_id)
#                 membership = GroupMembership.objects.create(group=group, mentee=mentee)
#                 memberships.append(membership)
#             except User.DoesNotExist:
#                 return Response(
#                     {"error": f"Mentee with id {mentee_id} does not exist."},
#                     status=status.HTTP_400_BAD_REQUEST
#                 )

#         response_data = MentorGroupSerializer(group).data
#         response_data["mentees"] = [GroupMembershipSerializer(m).data for m in memberships]

#         return Response(response_data, status=status.HTTP_201_CREATED)

#     return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

# # 2. Add a Mentee to a Group
# @api_view(["POST"])
# def add_mentee_to_group(request):
#     group_id = request.data.get("group_id")
#     mentee_ids = request.data.get("mentees", [])

#     if not group_id:
#         return Response({"error": "group_id is required."}, status=status.HTTP_400_BAD_REQUEST)

#     if not mentee_ids or not isinstance(mentee_ids, list):
#         return Response({"error": "At least one mentee must be provided."}, status=status.HTTP_400_BAD_REQUEST)

#     try:
#         group = MentorGroup.objects.get(pk=group_id)
#     except MentorGroup.DoesNotExist:
#         return Response({"error": f"Group with id {group_id} does not exist."}, status=status.HTTP_404_NOT_FOUND)

#     memberships = []
#     for mentee_id in mentee_ids:
#         try:
#             mentee = User.objects.get(pk=mentee_id)
#             membership, created = GroupMembership.objects.get_or_create(group=group, mentee=mentee)
#             memberships.append(membership)
#         except User.DoesNotExist:
#             return Response(
#                 {"error": f"Mentee with id {mentee_id} does not exist."},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#     return Response(
#         {
#             "group": MentorGroupSerializer(group).data,
#             "added_mentees": [GroupMembershipSerializer(m).data for m in memberships],
#         },
#         status=status.HTTP_201_CREATED
#     )

# @api_view(["GET"])
# def list_groups_with_mentees(request, mentor_id):
#     groups = MentorGroup.objects.filter(mentor_id=mentor_id).prefetch_related("memberships__mentee")
#     serializer = GroupWithMenteesSerializer(groups, many=True)
#     return Response(serializer.data, status=status.HTTP_200_OK)


# @api_view(["GET"])
# def list_groups(request, mentor_id):
#     groups = MentorGroup.objects.filter(mentor_id=mentor_id)
#     serializer = MentorGroupListSerializer(groups, many=True)
#     return Response(serializer.data, status=status.HTTP_200_OK)


# # 2. Get details of a single group (with mentees)
# @api_view(["GET"])
# def group_detail(request, group_id):
#     try:
#         group = MentorGroup.objects.prefetch_related("memberships__mentee").get(pk=group_id)
#     except MentorGroup.DoesNotExist:
#         return Response({"error": "Group not found"}, status=status.HTTP_404_NOT_FOUND)

#     serializer = GroupDetailSerializer(group)
#     return Response(serializer.data, status=status.HTTP_200_OK)

# @api_view(["DELETE"])
# def delete_group(request, group_id):
#     try:
#         group = MentorGroup.objects.get(pk=group_id)
#         group.delete()  # Cascade will remove memberships too
#         return Response(
#             {"message": f"Group {group_id} deleted successfully."},
#             status=status.HTTP_204_NO_CONTENT
#         )
#     except MentorGroup.DoesNotExist:
#         return Response({"error": "Group not found"}, status=status.HTTP_404_NOT_FOUND)
    
# @api_view(["DELETE"])
# def remove_mentee_from_group(request, group_id, mentee_id):
#     try:
#         membership = GroupMembership.objects.get(group_id=group_id, mentee_id=mentee_id)
#         membership.delete()
#         return Response(
#             {"message": f"Mentee {mentee_id} removed from group {group_id} successfully."},
#             status=status.HTTP_204_NO_CONTENT
#         )
#     except GroupMembership.DoesNotExist:
#         return Response(
#             {"error": f"Mentee {mentee_id} is not part of group {group_id}."},
#             status=status.HTTP_404_NOT_FOUND
#         )
