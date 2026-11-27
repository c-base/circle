from django.contrib import admin
from django.urls import path, re_path

from circleapp import views

urlpatterns = [
    path('', views.home, name='home'),
    path('circle/begin', views.begin_circle, name='begin_circle'),
    path('circle/end', views.end_circle, name='end_circle'),
    path('circle/current', views.current_circle, name='current_circle'),
    path('circles', views.list_circles, name='list_circles'),
    re_path(r'^circle/(?P<circle_id>\d{4}-\d{2}-\d{2})$', views.show_circle, name='show_circle'),
    path('topics', views.list_topics, name='list_topics'),

    path('login', views.auth_login, name='auth_login'),
    path('logout', views.auth_logout, name='auth_logout'),

    path('admin/', admin.site.urls),
    path('healthz', views.healthz, name='healthz'),

    path('api/v1/circles/', views.circle_list, name='api-circle-list'),
    path('api/v1/circles/<int:pk>/', views.circle_detail, name='api-circle-detail'),
    path('api/v1/circles/current/', views.current_circle_detail, name='api-circle-current-detail'),
]
