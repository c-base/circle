"""Smoke tests: every existing page and the API respond."""
import re
import uuid

from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from circle.models import Alien, Member
from circleapp.models import Circle, Guest, Participant, Topic


def add_topic(circle, headline):
    return Topic.objects.create(circle=circle, headline=headline, email='x@c-base.org', uuid=uuid.uuid4())


class AnonymousTests(TestCase):
    def test_home_redirects_to_login(self):
        response = self.client.get(reverse('home'))
        self.assertRedirects(response, '/login?next=/')

    def test_login_page_renders(self):
        response = self.client.get(reverse('auth_login'))
        self.assertContains(response, 'name="username"')


class LoggedInTests(TestCase):
    def setUp(self):
        self.client.force_login(Member.objects.create(crew_name='smile'))

    def test_pages_render(self):
        Circle.objects.create()
        for name in ('home', 'current_circle', 'list_circles', 'list_topics', 'begin_circle', 'end_circle'):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                # The navbar knows the user, i.e. the request context is passed.
                self.assertContains(response, 'logout')

    def test_static_files_exist(self):
        """Every stylesheet, script and image the layout refers to is really there."""
        html = self.client.get(reverse('home')).content.decode()
        paths = re.findall(r'/static/([^"\')]+)', html)
        self.assertGreaterEqual(len(paths), 5)
        for path in paths:
            with self.subTest(path=path):
                self.assertIsNotNone(finders.find(path))

    def test_current_circle_without_any_circle(self):
        self.assertContains(self.client.get(reverse('current_circle')), 'es gibt noch keinen circle')

    def test_current_circle_prefers_ongoing(self):
        ongoing = Circle().open()  # also creates the upcoming collection bin
        add_topic(ongoing, 'bällebad')
        add_topic(Circle.objects.upcoming(), 'euroshizzle')
        Participant.objects.create(circle=ongoing, member=Member.objects.create(crew_name='cketti'), role='mod')
        Participant.objects.create(circle=ongoing, member=Member.objects.create(crew_name='xen'), role='writer')
        Guest.objects.create(circle=ongoing, alien=Alien.objects.create(first_name='bernd'))
        response = self.client.get(reverse('current_circle'))
        for text in ('läuft', 'bällebad', 'cketti', 'xen', 'Bernd'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'euroshizzle')

    def test_show_circle(self):
        circle = Circle().open()
        add_topic(circle, 'bällebad')
        response = self.client.get(reverse('show_circle', args=[circle.name]))
        self.assertContains(response, 'bällebad')
        self.assertEqual(self.client.get(reverse('show_circle', args=['2014-10-24'])).status_code, 404)

    def test_list_circles_links_only_dated_circles(self):
        circle = Circle().open()
        response = self.client.get(reverse('list_circles'))
        self.assertContains(response, reverse('show_circle', args=[circle.name]))
        self.assertNotContains(response, 'None')

    def test_topic_search(self):
        circle = Circle.objects.create()
        add_topic(circle, 'bällebad')
        add_topic(circle, 'euroshizzle')
        response = self.client.get(reverse('list_topics'), {'q': 'bälle'})
        self.assertContains(response, 'bällebad')
        self.assertNotContains(response, 'euroshizzle')
        self.assertContains(response, '<html')
        # htmx gets only the table rows.
        response = self.client.get(reverse('list_topics'), {'q': 'euro'}, headers={'HX-Request': 'true'})
        self.assertContains(response, 'euroshizzle')
        self.assertNotContains(response, '<html')

    def test_logout(self):
        response = self.client.get(reverse('auth_logout'))
        self.assertRedirects(response, '/', fetch_redirect_response=False)


class HealthTests(TestCase):
    def test_healthz(self):
        response = self.client.get(reverse('healthz'))
        self.assertEqual(response.content, b'ok')


class ApiTests(TestCase):
    def test_anonymous_is_rejected(self):
        circle = Circle.objects.create()
        self.assertEqual(self.client.get(reverse('api-circle-list')).status_code, 403)
        self.assertEqual(self.client.delete(reverse('api-circle-detail', args=[circle.pk])).status_code, 403)
        self.assertTrue(Circle.objects.filter(pk=circle.pk).exists())

    def test_circle_list_and_detail(self):
        self.client.force_login(Member.objects.create(crew_name='smile'))
        circle = Circle().open()
        response = self.client.get(reverse('api-circle-list'))
        self.assertEqual(response.status_code, 200)
        # Opening a circle creates the next collection bin.
        self.assertEqual(len(response.json()), 2)
        response = self.client.get(reverse('api-circle-detail', args=[circle.pk]))
        self.assertEqual(response.json()['date'], circle.date.isoformat())
