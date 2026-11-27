from django.contrib.auth import authenticate
from django.contrib.auth import login as login_auth
from django.contrib.auth import logout as logout_auth
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.db import connection
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from rest_framework import viewsets

from members.models import Member

from .forms import LoginForm
from .models import Circle, Topic
from .serializers import CircleSerializer


def healthz(request):
    """Liveness probe for the container: the app runs and reaches its database."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
    return HttpResponse('ok', content_type='text/plain')


@login_required
def home(request):
    return render(request, 'home.django', {})


def render_circle(request, circle):
    """Render the overview of one circle session."""
    participants = list(circle.participants.select_related('member'))
    return render(request, 'circle_detail.django', {
        'circle': circle,
        'moderators': [p.member for p in participants if p.role == 'mod'],
        'writers': [p.member for p in participants if p.role == 'writer'],
        'members': [p.member for p in participants if not p.role],
        'guests': [guest.alien for guest in circle.guests.select_related('alien')],
        'topics': circle.topics.select_related('applicant_member', 'applicant_alien'),
    })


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
    topics = Topic.objects.select_related('circle')
    if query:
        topics = topics.filter(headline__icontains=query)
    # htmx only wants the table rows, a normal request the whole page.
    template = 'topic_rows.django' if request.headers.get('HX-Request') else 'list_topics.django'
    return render(request, template, {'topics': topics, 'query': query})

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


# API views
class CircleViewSet(viewsets.ModelViewSet):
    """
    Viewset for /api/v1/circles/ and /api/v1/circles/:id/
    """
    queryset = Circle.objects.all()
    serializer_class = CircleSerializer


circle_list = CircleViewSet.as_view({
    'get': 'list',
    'post': 'create'
})

circle_detail = CircleViewSet.as_view({
    'get': 'retrieve',
    'put': 'update',
    'patch': 'partial_update',
    'delete': 'destroy'
})


class CurrentCircleViewSet(viewsets.ModelViewSet):
    """
    Viewset for /api/v1/circles/current/: the ongoing circle, or else the upcoming one.
    """
    queryset = Circle.objects.all()
    serializer_class = CircleSerializer

    def get_object(self):
        circle = Circle.objects.current()
        self.check_object_permissions(self.request, circle)
        return circle


current_circle_detail = CurrentCircleViewSet.as_view({
    'get': 'retrieve',
    'put': 'update',
    'patch': 'partial_update',
})
