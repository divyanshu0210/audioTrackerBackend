import firebase_admin
from firebase_admin import credentials, messaging
import os
import json
import time
from decouple import config

# Path to the service account key
firebase_json = config("FIREBASE_SERVICE_ACCOUNT")
if not firebase_json:
    raise RuntimeError("FIREBASE_SERVICE_ACCOUNT env variable not set")

# Initialize only once
if not firebase_admin._apps:
    cred = credentials.Certificate(json.loads(firebase_json))
    firebase_admin.initialize_app(cred)

# Must match the notifee channel the app creates in notificationService.js.
# Without an explicit channel, a push delivered while the app is backgrounded
# lands in FCM's fallback channel, which is LOW importance on most devices: it
# arrives, but silently and collapsed, which reads as "no notification".
ANDROID_CHANNEL_ID = "default"


def send_fcm_notification(token, title, body, data=None):
    """
    Sends a push notification using Firebase Cloud Messaging.
    :param token: FCM registration token (device-specific).
    :param title: Notification title.
    :param body: Notification body text.
    :param data: Optional custom data (dict). Values are coerced to strings.
    """
    message = messaging.Message(
        notification=messaging.Notification(
            title=title,
            body=body,
        ),
        token=token,
        # FCM rejects a data payload containing any non-string value, and the
        # whole send fails rather than the offending key being dropped.
        data={k: str(v) for k, v in (data or {}).items()},
        android=messaging.AndroidConfig(
            priority="high",
            notification=messaging.AndroidNotification(
                channel_id=ANDROID_CHANNEL_ID,
                sound="default",
            ),
        ),
        apns=messaging.APNSConfig(
            payload=messaging.APNSPayload(
                aps=messaging.Aps(sound="default"),
            ),
        ),
    )

    try:
        response = messaging.send(message)
        print(f"✅ Successfully sent notification: {response}")
        return response
    except (messaging.UnregisteredError, messaging.SenderIdMismatchError) as e:
        # The token belongs to an uninstalled app, cleared app data, or another
        # Firebase project. It will never deliver again, so drop the row instead
        # of retrying it on every future push.
        print(f"🗑️ Dropping dead FCM token {token[:20]}…: {e}")
        _delete_token(token)
        return None
    except Exception as e:
        print(f"❌ Error sending notification: {e}")
        return None


def _delete_token(token):
    # Imported here rather than at module scope: this module is imported from
    # several views, and a top-level model import would run before the app
    # registry is ready in some start-up orders.
    from firebase.models import DeviceToken

    DeviceToken.objects.filter(token=token).delete()


def send_fcm_data(token, data, ttl_seconds=None):
    """
    A push with no notification block — it wakes the app and says nothing.

    For facts the app needs to act on but the user never asked about. A tray
    entry reading "Priya's notes are reachable" would be noise about plumbing;
    what it should do is quietly make the notes be there.

    `ttl_seconds` is worth setting for anything whose value expires. FCM holds
    at most 100 undelivered data messages per device and then throws away the
    whole queue — so a stream of messages that stopped mattering minutes ago
    can push out the one or two that still do. A short life means they expire
    instead of taking up a slot.

    Left unset, FCM's default is four weeks, which is right for the rare and
    important ones: a grant that could not be delivered still needs to be.
    """
    apns_headers = {"apns-priority": "5"}
    if ttl_seconds is not None:
        # APNs wants an absolute moment to give up at; FCM wants a duration.
        apns_headers["apns-expiration"] = str(int(time.time()) + ttl_seconds)

    message = messaging.Message(
        token=token,
        data={k: str(v) for k, v in (data or {}).items()},
        # Still high priority: the point is to be acted on now rather than
        # whenever the OS next feels like delivering it.
        android=messaging.AndroidConfig(priority="high", ttl=ttl_seconds),
        apns=messaging.APNSConfig(
            headers=apns_headers,
            payload=messaging.APNSPayload(
                aps=messaging.Aps(content_available=True),
            ),
        ),
    )

    try:
        return messaging.send(message)
    except (messaging.UnregisteredError, messaging.SenderIdMismatchError):
        # Same as above: a token for an app that is gone is not an error worth
        # raising, and the row is cleaned up by the notification path already.
        print("⚠️ Stale token on a silent push — ignoring")
        return None
    except Exception as e:
        print(f"❌ Silent push failed: {e}")
        return None


def wake_user(user, data, ttl_seconds=None):
    """Silent push to every device belonging to `user`."""
    from firebase.models import DeviceToken

    tokens = list(
        DeviceToken.objects.filter(user=user).values_list("token", flat=True)
    )
    sent = sum(1 for t in tokens if send_fcm_data(t, data, ttl_seconds))
    print(f"📨 Woke {sent}/{len(tokens)} devices for {user.email}")
    return sent


def notify_user(user, title, body, data=None):
    """
    Push to every device registered for `user`. Returns how many sends
    succeeded, so a caller can tell "delivered" from "nobody was reachable" —
    a distinction the old per-view loops threw away.
    """
    from firebase.models import DeviceToken

    tokens = list(
        DeviceToken.objects.filter(user=user).values_list("token", flat=True)
    )
    if not tokens:
        print(f"⚠️ No device tokens registered for {user.email} — nothing to push")
        return 0

    sent = 0
    for token in tokens:
        if send_fcm_notification(token=token, title=title, body=body, data=data):
            sent += 1

    print(f"📨 Pushed to {sent}/{len(tokens)} devices for {user.email}")
    return sent
