"""Smoke tests: every existing page and the API respond after the Django upgrade."""
from django.test import TestCase
from django.urls import reverse

from circle.models import Member
from circleapp.models import Circle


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

    def test_show_circle(self):
        response = self.client.get(reverse('show_circle', args=['2014-10-24']))
        self.assertEqual(response.status_code, 200)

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
