"""E-mails the app sends on its own."""
import logging

from django.conf import settings
from django.core.mail import EmailMessage

from .models import Subscription

logger = logging.getLogger(__name__)


def announce_proposal(topic, url):
    """Tell the subscribers about a new topic proposal. Never fails the proposal itself."""
    recipients = [s.email for s in Subscription.objects.prefetch_related('categories') if s.wants(topic)]
    lines = [
        "{} hat ein topic für den nächsten circle vorgeschlagen:".format(topic.applicant),
        '',
        topic.headline,
    ]
    if topic.category:
        lines.append("kategorie: {}".format(topic.category))
    if topic.past_deadline:
        lines.append("PAST-DEADLINE PROPOSAL")
    if topic.description:
        lines += ['', topic.description]
    lines += ['', url]
    for recipient in recipients:
        try:
            EmailMessage("[circle] neues topic: {}".format(topic.headline), '\n'.join(lines), to=[recipient]).send()
        except Exception:
            logger.exception("could not announce topic %s to a subscriber", topic.uuid)
    return len(recipients)


def send_protocol(subject, body, recipient):
    EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient]).send()
