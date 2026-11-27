from django.contrib import admin
from django.urls import path, register_converter

from circleapp import views


class CircleDate:
    """The date a circle took place on, as it appears in URLs: YYYY-MM-DD."""
    regex = r'\d{4}-\d{2}-\d{2}'

    def to_python(self, value):
        return value

    def to_url(self, value):
        return str(value)


register_converter(CircleDate, 'circledate')

urlpatterns = [
    path('', views.home, name='home'),

    path('circle/current', views.current_circle, name='current_circle'),
    path('circle/current/plan', views.plan_circle, name='plan_circle'),
    path('circle/current/open', views.open_circle, name='open_circle'),
    path('circle/current/close', views.close_circle, name='close_circle'),
    path('circle/current/participants', views.add_participant, name='add_participant'),
    path('circle/current/guests', views.add_guest, name='add_guest'),
    path('participant/<int:pk>/<slug:verb>', views.change_participant, name='change_participant'),
    path('guest/<int:pk>/<slug:verb>', views.change_guest, name='change_guest'),
    path('circles', views.list_circles, name='list_circles'),
    path('circle/<circledate:circle_id>', views.show_circle, name='show_circle'),
    path('circle/<circledate:circle_id>/protocol', views.show_protocol, name='show_protocol'),
    path('circle/<circledate:circle_id>/protocol/send', views.send_protocol, name='send_protocol'),

    path('topics', views.list_topics, name='list_topics'),
    path('topics/new', views.propose_topic, name='propose_topic'),
    path('topic/<uuid:uuid>', views.show_topic, name='show_topic'),
    path('topic/<uuid:uuid>/select', views.select_topic, name='select_topic'),
    path('topic/<uuid:uuid>/open', views.open_topic, name='open_topic'),
    path('topic/<uuid:uuid>/close', views.close_topic, name='close_topic'),
    path('topic/<uuid:uuid>/protocol', views.save_protocol, name='save_protocol'),
    path('topic/<uuid:uuid>/voting', views.save_voting, name='save_voting'),
    path('topic/<uuid:uuid>/poll', views.save_poll, name='save_poll'),
    path('topic/<uuid:uuid>/relate', views.relate_topic, name='relate_topic'),

    path('subscription', views.subscription, name='subscription'),

    path('login', views.auth_login, name='auth_login'),
    path('logout', views.auth_logout, name='auth_logout'),

    path('admin/', admin.site.urls),
    path('healthz', views.healthz, name='healthz'),

    path('api/v1/circles/', views.circle_list, name='api-circle-list'),
    path('api/v1/circles/<int:pk>/', views.circle_detail, name='api-circle-detail'),
    path('api/v1/circles/current/', views.current_circle_detail, name='api-circle-current-detail'),
]
