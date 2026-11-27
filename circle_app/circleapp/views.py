import functools

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate
from django.contrib.auth import login as login_auth
from django.contrib.auth import logout as logout_auth
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework import viewsets

from members.models import Alien, Member

from . import notifications
from .forms import LoginForm, PlanForm, PollForm, RelationForm, SubscriptionForm, TopicForm, VotingForm
from .models import CIRCLE_ROLES, Circle, Guest, Participant, Subscription, Topic
from .protocol import deviations, render_protocol, voting_deviation
from .serializers import CircleSerializer


def healthz(request):
    """Liveness probe for the container: the app runs and reaches its database."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
    return HttpResponse('ok', content_type='text/plain')


# Who may do what

def can_manage(user, circle):
    """Circle-members and the moderator and transcript writers of a circle run it."""
    return bool(
        user.is_superuser or user.is_circle_member
        or circle.participants.filter(member=user).exclude(role='').exists()
    )


def require_manager(user, circle):
    if not can_manage(user, circle):
        raise PermissionDenied("nur circle-member, moderator und protokollanten dürfen das.")


def action(view):
    """A view that changes something: logged in, POST only, and back to where the user came from.

    The view returns the object to show afterwards (a topic, or None for the
    current circle). Broken rules are shown as a message instead of an error page.
    """
    @login_required
    @require_POST
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            target = view(request, *args, **kwargs)
        except ValidationError as error:
            messages.error(request, ' '.join(error.messages))
            target = Topic.objects.filter(uuid=kwargs['uuid']).first() if 'uuid' in kwargs else None
        if isinstance(target, Topic):
            return redirect('show_topic', uuid=target.uuid)
        if isinstance(target, Circle) and target.date:
            return redirect('show_circle', circle_id=target.name)
        return redirect('current_circle')
    return wrapper


# Pages

@login_required
def home(request):
    return render(request, 'home.django', {'circle': Circle.objects.current()})


def render_circle(request, circle):
    """Render the overview of one circle session."""
    manager = can_manage(request.user, circle)
    participants = list(circle.participants.select_related('member').order_by('member__crew_name'))
    context = {
        'circle': circle,
        'can_manage': manager,
        'participants': participants,
        'guests': circle.guests.select_related('alien').order_by('alien__first_name'),
        'topics': circle.topics.select_related('applicant_member', 'applicant_alien', 'category').order_by('created'),
        'ongoing_topic': Topic.objects.ongoing(),
        # People who only watch get the page refreshed while the circle is not over.
        'live': not manager and not circle.over,
    }
    if manager and not circle.over:
        context.update({
            'plan_form': PlanForm(instance=circle),
            'roles': CIRCLE_ROLES,
            'available_members': Member.objects.filter(is_active=True).exclude(
                id__in=[p.member_id for p in participants]).order_by('crew_name'),
        })
    if circle.opened:
        context['deviations'] = deviations(circle)
    return render(request, 'circle_detail.django', context)


@login_required
def current_circle(request):
    """Show the ongoing circle session, or else the upcoming one that collects topics."""
    return render_circle(request, Circle.objects.current())


@login_required
def show_circle(request, circle_id):
    return render_circle(request, get_object_or_404(Circle, date=circle_id))


@login_required
def list_circles(request):
    circles = Circle.objects.filter(date__isnull=False)
    return render(request, 'list_circles.django', {'circles': circles})


@login_required
def list_topics(request):
    query = request.GET.get('q', '').strip()
    topics = Topic.objects.select_related('circle', 'category')
    if query:
        topics = topics.filter(headline__icontains=query)
    # htmx only wants the table rows, a normal request the whole page.
    template = 'topic_rows.django' if request.headers.get('HX-Request') else 'list_topics.django'
    return render(request, template, {'topics': topics, 'query': query})


# Topics

@login_required
def propose_topic(request):
    """Propose a topic for the next circle. It lands in the collection bin."""
    circle = Circle.objects.collection_bin()
    topic = Topic.create(request.user, '', email=request.user.email)
    form = TopicForm(request.POST or None, instance=topic, circle=circle)
    if request.method == 'POST' and form.is_valid():
        topic = form.save()
        told = notifications.announce_proposal(topic, request.build_absolute_uri(
            redirect('show_topic', uuid=topic.uuid).url))
        messages.success(request, "dein topic ist vorgeschlagen ({} abonnenten informiert).".format(told))
        return redirect('show_topic', uuid=topic.uuid)
    return render(request, 'topic_form.django', {'form': form, 'circle': circle})


def render_topic(request, topic, protocol_draft=None):
    manager = can_manage(request.user, topic.circle)
    context = {
        'topic': topic,
        'can_manage': manager,
        'relations_from': topic.relation_from.select_related('topic_to__circle'),
        'relations_to': topic.relation_to.select_related('topic_from__circle'),
        'live': not manager and topic.ongoing,
        'protocol_draft': protocol_draft,
    }
    if topic.kind == 'voting':
        context['voting_deviation'] = voting_deviation(topic.voting)
    if manager and topic.editable:
        if topic.kind != 'poll':
            context['voting_form'] = VotingForm(instance=getattr(topic, 'voting', None), prefix='voting')
        if topic.kind != 'voting':
            context['poll_form'] = PollForm(instance=getattr(topic, 'poll', None), prefix='poll')
    if manager and not topic.circle.over:
        context['relation_form'] = RelationForm(topic=topic)
    return render(request, 'topic_detail.django', context)


@login_required
def show_topic(request, uuid):
    return render_topic(request, get_object_or_404(Topic.objects.select_related('circle', 'category'), uuid=uuid))


def managed_topic(request, uuid):
    topic = get_object_or_404(Topic.objects.select_related('circle'), uuid=uuid)
    require_manager(request.user, topic.circle)
    return topic


def editable_topic(request, uuid):
    topic = managed_topic(request, uuid)
    if not topic.editable:
        raise ValidationError("das topic kann nur bearbeitet werden, während es behandelt wird oder bis der "
                              "circle geschlossen ist.")
    return topic


@action
def select_topic(request, uuid):
    topic = managed_topic(request, uuid)
    topic.select(request.POST.get('selection', ''))
    return topic if request.POST.get('stay') else None


@action
def open_topic(request, uuid):
    return managed_topic(request, uuid).open_topic()


@action
def close_topic(request, uuid):
    """Close the topic without voting or poll, as an info-topic."""
    return managed_topic(request, uuid).close_topic()


@login_required
@require_POST
def save_protocol(request, uuid):
    """Save the transcript, unless another writer has saved in the meantime."""
    try:
        topic = editable_topic(request, uuid)
    except ValidationError as error:
        messages.error(request, ' '.join(error.messages))
        return redirect('show_topic', uuid=uuid)
    text = request.POST.get('protocol', '')
    version = request.POST.get('version', '')
    updated = Topic.objects.filter(pk=topic.pk, protocol_version=int(version) if version.isdigit() else -1).update(
        protocol=text, protocol_version=topic.protocol_version + 1)
    if not updated:
        messages.error(request, "das protokoll wurde inzwischen von jemand anderem gespeichert. unten steht der "
                                "aktuelle stand, dein text ist im eingabefeld erhalten: bitte zusammenführen und "
                                "noch einmal speichern.")
        return render_topic(request, topic, protocol_draft=text)
    messages.success(request, "protokoll gespeichert.")
    return redirect('show_topic', uuid=uuid)


def save_outcome(request, uuid, form_class, prefix, other):
    topic = editable_topic(request, uuid)
    if topic.kind == other:
        raise ValidationError("ein topic hat entweder eine abstimmung oder ein meinungsbild.")
    form = form_class(request.POST, instance=getattr(topic, prefix, None), prefix=prefix)
    form.instance.topic = topic
    if not form.is_valid():
        raise ValidationError("bitte alle felder ausfüllen: " + ' '.join(
            message for errors in form.errors.values() for message in errors))
    form.save()
    # The successful voting or poll automatically closes the topic.
    if topic.ongoing:
        topic.close_topic()
    return topic


@action
def save_voting(request, uuid):
    return save_outcome(request, uuid, VotingForm, 'voting', other='poll')


@action
def save_poll(request, uuid):
    return save_outcome(request, uuid, PollForm, 'poll', other='voting')


@action
def relate_topic(request, uuid):
    topic = managed_topic(request, uuid)
    if topic.circle.over:
        raise ValidationError("der circle ist geschlossen.")
    form = RelationForm(request.POST, topic=topic)
    if not form.is_valid():
        raise ValidationError("diese verknüpfung geht nicht: " + ' '.join(
            message for errors in form.errors.values() for message in errors))
    form.save()
    return topic


# Running the circle

def managed_current_circle(request):
    circle = Circle.objects.current()
    require_manager(request.user, circle)
    return circle


@action
def plan_circle(request):
    circle = managed_current_circle(request)
    if not circle.upcoming:
        raise ValidationError("der circle läuft bereits.")
    form = PlanForm(request.POST, instance=circle)
    if not form.is_valid():
        raise ValidationError("datum oder deadline sind ungültig.")
    form.save()


@action
def open_circle(request):
    managed_current_circle(request).open()


@action
def close_circle(request):
    managed_current_circle(request).close()


@action
def add_participant(request):
    """Put a member on the attendance list. During the session that is a late arrival."""
    circle = managed_current_circle(request)
    member = get_object_or_404(Member, pk=request.POST.get('member') or 0)
    role = request.POST.get('role', '')
    if role not in dict(CIRCLE_ROLES) and role != '':
        raise ValidationError("unbekannte rolle.")
    if circle.participants.filter(member=member).exists():
        raise ValidationError("{} steht schon auf der liste.".format(member))
    Participant.objects.create(circle=circle, member=member, role=role,
                               check_in=timezone.now() if circle.ongoing else None)


@action
def add_guest(request):
    circle = managed_current_circle(request)
    first_name = request.POST.get('first_name', '').strip()
    if not first_name:
        raise ValidationError("ein alien braucht einen namen.")
    alien, _created = Alien.objects.get_or_create(
        first_name=first_name, last_name=request.POST.get('last_name', '').strip() or None)
    if circle.guests.filter(alien=alien).exists():
        raise ValidationError("{} steht schon auf der liste.".format(alien))
    Guest.objects.create(circle=circle, alien=alien, check_in=timezone.now() if circle.ongoing else None)


def change_attendance(request, attendance, verb):
    """Check somebody out or in again, change the role or take them off the list."""
    circle = attendance.circle
    require_manager(request.user, circle)
    if circle.over:
        raise ValidationError("der circle ist geschlossen.")
    if verb == 'remove':
        if not circle.upcoming:
            raise ValidationError("nach der eröffnung kann niemand mehr von der liste gestrichen werden, "
                                  "nur noch aus- und einchecken.")
        attendance.delete()
    elif verb == 'role' and isinstance(attendance, Participant):
        role = request.POST.get('role', '')
        if role not in dict(CIRCLE_ROLES) and role != '':
            raise ValidationError("unbekannte rolle.")
        attendance.role = role
        attendance.save()
    elif verb == 'checkout' and circle.ongoing and not attendance.check_out:
        attendance.check_out = timezone.now()
        attendance.save()
    elif verb == 'checkin' and circle.ongoing and attendance.check_out:
        # Coming and going several times: the range is first check-in to last check-out.
        attendance.check_out = None
        attendance.save()
    else:
        raise ValidationError("das geht gerade nicht.")


@action
def change_participant(request, pk, verb):
    change_attendance(request, get_object_or_404(Participant.objects.select_related('circle'), pk=pk), verb)


@action
def change_guest(request, pk, verb):
    change_attendance(request, get_object_or_404(Guest.objects.select_related('circle'), pk=pk), verb)


# Protocol

@login_required
def show_protocol(request, circle_id):
    """The protocol as it is (or would be) sent by e-mail."""
    circle = get_object_or_404(Circle, date=circle_id)
    _subject, body = render_protocol(circle)
    return HttpResponse(body, content_type='text/plain; charset=utf-8')


@action
def send_protocol(request, circle_id):
    """Send the protocol to oneself as a test, or to the mailing-list once the circle is closed."""
    circle = get_object_or_404(Circle, date=circle_id)
    require_manager(request.user, circle)
    subject, body = render_protocol(circle)
    if request.POST.get('target') == 'list':
        if not circle.over:
            raise ValidationError("das protokoll geht erst an die liste, wenn der circle geschlossen ist.")
        if not settings.CIRCLE_MAILING_LIST:
            raise ValidationError("es ist keine mailingliste konfiguriert (CIRCLE_MAILING_LIST).")
        notifications.send_protocol(subject, body, settings.CIRCLE_MAILING_LIST)
        circle.protocol_sent = timezone.now()
        circle.save()
        messages.success(request, "protokoll an {} gesendet.".format(settings.CIRCLE_MAILING_LIST))
    else:
        if not request.user.email:
            raise ValidationError("für dich ist keine e-mail-adresse hinterlegt.")
        notifications.send_protocol("[test] " + subject, body, request.user.email)
        messages.success(request, "test-mail an {} gesendet.".format(request.user.email))
    return circle


# Subscriptions

@login_required
def subscription(request):
    """Subscribe to incoming topic proposals, change the subscription or end it."""
    current = Subscription.objects.filter(member=request.user).first()
    if request.method == 'POST' and 'unsubscribe' in request.POST:
        if current:
            current.delete()
        messages.success(request, "abo beendet.")
        return redirect('subscription')
    instance = current or Subscription(
        member=request.user,
        email="{}@{}".format(request.user.crew_name, settings.SUBSCRIPTION_EMAIL_DOMAIN))
    form = SubscriptionForm(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, "abo gespeichert.")
        return redirect('subscription')
    return render(request, 'subscription.django', {'form': form, 'subscribed': current is not None})


# Login

def auth_login(request):
    redirect_to = request.GET.get('next', '') or '/'
    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            user = authenticate(username=username, password=password)
            if user is not None:
                if user.is_active:
                    login_auth(request, user)
                    return HttpResponseRedirect(redirect_to)
    else:
        form = LoginForm()
    return render(request, 'login.django', {'form': form, 'redirect_to': redirect_to})


def auth_logout(request):
    redirect_to = request.GET.get('next', '') or '/'
    logout_auth(request)
    return HttpResponseRedirect(redirect_to)


def get_userlist():
    """Return the members that currently have a session.

    Session data is stored encoded, so every non-expired session has to be
    decoded. That is fine for the few dozen people using this app.
    """
    sessions = Session.objects.filter(expire_date__gte=timezone.now())
    uid_list = [session.get_decoded().get('_auth_user_id') for session in sessions]
    return Member.objects.filter(id__in=[uid for uid in uid_list if uid])


# API views: read-only, every change goes through the views above and their rules.

class CircleViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Viewset for /api/v1/circles/ and /api/v1/circles/:id/
    """
    queryset = Circle.objects.all()
    serializer_class = CircleSerializer


circle_list = CircleViewSet.as_view({'get': 'list'})
circle_detail = CircleViewSet.as_view({'get': 'retrieve'})


class CurrentCircleViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Viewset for /api/v1/circles/current/: the ongoing circle, or else the upcoming one.
    """
    queryset = Circle.objects.all()
    serializer_class = CircleSerializer

    def get_object(self):
        circle = Circle.objects.current()
        self.check_object_permissions(self.request, circle)
        return circle


current_circle_detail = CurrentCircleViewSet.as_view({'get': 'retrieve'})
