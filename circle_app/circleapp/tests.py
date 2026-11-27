"""Tests for the life-cycle rules of circles and topics, and smoke tests for pages and API."""
import re

from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from circleapp.models import Circle, Guest, Participant, Poll, Topic, TopicRelation, Voting
from members.models import Alien, Member


def add_topic(circle, headline):
    return Topic.objects.create(circle=circle, headline=headline, email='x@c-base.org')


class CircleLifeCycleTests(TestCase):
    def test_collection_bin_is_created_once(self):
        self.assertIsNone(Circle.objects.upcoming())
        circle = Circle.objects.collection_bin()
        self.assertEqual(Circle.objects.collection_bin(), circle)
        self.assertEqual(Circle.objects.count(), 1)
        self.assertIsNone(circle.name)
        self.assertEqual(str(circle), 'Upcoming...')

    def test_open_creates_next_collection_bin(self):
        circle = Circle.objects.collection_bin().open()
        self.assertTrue(circle.ongoing)
        self.assertEqual(circle.name, timezone.localdate().strftime('%Y-%m-%d'))
        self.assertEqual(Circle.objects.ongoing(), circle)
        self.assertNotEqual(Circle.objects.upcoming(), circle)
        self.assertEqual(Circle.objects.current(), circle)

    def test_close_is_saved(self):
        circle = Circle.objects.collection_bin().open().close()
        circle.refresh_from_db()
        self.assertTrue(circle.over)
        self.assertEqual(list(Circle.objects.over()), [circle])
        self.assertTrue(Circle.objects.current().upcoming)

    def test_invalid_transitions(self):
        circle = Circle.objects.collection_bin()
        with self.assertRaises(ValidationError):
            circle.close()
        circle.open()
        with self.assertRaises(ValidationError):
            circle.open()
        with self.assertRaises(ValidationError):
            Circle.objects.upcoming().open()  # another one is still ongoing
        add_topic(circle, 'bällebad').open_topic()
        with self.assertRaises(ValidationError):
            circle.close()  # a topic is still in discussion

    def test_database_rejects_second_upcoming_or_ongoing_circle(self):
        Circle.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Circle.objects.create()
        Circle.objects.create(opened=timezone.now())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Circle.objects.create(opened=timezone.now())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Circle.objects.create(closed=timezone.now())  # closed without ever being opened


class TopicLifeCycleTests(TestCase):
    def setUp(self):
        self.circle = Circle.objects.collection_bin().open()

    def test_create_for_member_and_alien(self):
        member = Member.objects.create_user('riot', email='riot@c-base.org')
        topic = Topic.create(member, 'euroshizzle')
        topic.save()
        self.assertEqual(topic.circle, Circle.objects.upcoming())
        self.assertEqual((topic.applicant, topic.email), (member, 'riot@c-base.org'))
        self.assertEqual(len(str(topic.uuid)), 36)

        alien = Alien.objects.create(first_name='bernd')
        topic = Topic.create(alien, 'besuch', email='bernd@example.org')
        topic.save()
        self.assertEqual(topic.applicant, alien)
        with self.assertRaises(TypeError):
            Topic.create('bernd', 'besuch')

    def test_open_and_close(self):
        first, second = add_topic(self.circle, 'a'), add_topic(self.circle, 'b')
        self.assertEqual(set(Topic.objects.upcoming(self.circle)), {first, second})
        first.open_topic()
        self.assertEqual(Topic.objects.ongoing(), first)
        with self.assertRaises(ValidationError):
            second.open_topic()  # only one topic at a time
        with self.assertRaises(ValidationError):
            second.close_topic()
        first.close_topic()
        self.assertTrue(first.locked)
        self.assertEqual(list(Topic.objects.over()), [first])
        self.assertEqual(list(Topic.objects.over(circle=self.circle)), [first])
        self.assertEqual(list(Topic.objects.over(circle=Circle.objects.upcoming())), [])
        second.open_topic()

    def test_topic_of_upcoming_circle_can_not_be_opened(self):
        with self.assertRaises(ValidationError):
            add_topic(Circle.objects.upcoming(), 'zu früh').open_topic()

    def test_database_rejects_second_ongoing_topic(self):
        Topic.objects.create(circle=self.circle, headline='a', email='x@c-base.org', opened=timezone.now())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Topic.objects.create(circle=self.circle, headline='b', email='x@c-base.org', opened=timezone.now())

    def test_relation_to_itself_is_rejected(self):
        topic = add_topic(self.circle, 'a')
        with self.assertRaises(ValidationError):
            TopicRelation.objects.create(topic_from=topic, topic_to=topic, relation=0)
        TopicRelation.objects.create(topic_from=topic, topic_to=add_topic(self.circle, 'b'), relation=1)

    def test_voting_is_valid_counts_attending_circle_members(self):
        for name, is_circle_member, gone in (('a', True, False), ('b', True, False), ('c', True, True),
                                             ('d', False, False)):
            member = Member.objects.create_user(name, is_circle_member=is_circle_member)
            Participant.objects.create(circle=self.circle, member=member,
                                       check_out=timezone.now() if gone else None)
        voting = Voting.create(add_topic(self.circle, 'a'), 'wir kaufen ein bällebad')
        voting.save()
        self.assertFalse(voting.is_valid)
        voting.positive, voting.abstentions = 1, 1
        self.assertTrue(voting.is_valid)

    def test_poll(self):
        topic = add_topic(self.circle, 'a')
        poll = Poll.create(topic, 'meinungsbild')
        poll.outcome = 1
        poll.save()
        self.assertEqual(topic.poll.get_outcome_display(), 'Positive')


class MemberTests(TestCase):
    def test_superuser_can_log_in_and_use_the_admin(self):
        Member.objects.create_superuser('smile', 'geheim')
        response = self.client.post(reverse('auth_login'), {'username': 'smile', 'password': 'geheim'})
        self.assertRedirects(response, '/')
        for url in ('/admin/', '/admin/members/member/', '/admin/members/member/add/', '/admin/circleapp/circle/add/',
                    '/admin/circleapp/topic/'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_wrong_password_is_rejected(self):
        Member.objects.create_user('smile', 'geheim')
        response = self.client.post(reverse('auth_login'), {'username': 'smile', 'password': 'falsch'})
        self.assertContains(response, 'No such username/password exists.')

    def test_member_without_password_can_not_log_in_locally(self):
        Member.objects.create_user('smile')
        response = self.client.post(reverse('auth_login'), {'username': 'smile', 'password': ''})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)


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
        for name in ('home', 'current_circle', 'list_circles', 'list_topics'):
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
        self.assertContains(self.client.get(reverse('current_circle')), 'kommender circle')

    def test_current_circle_prefers_ongoing(self):
        ongoing = Circle.objects.collection_bin().open()  # also creates the next collection bin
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
        circle = Circle.objects.collection_bin().open()
        add_topic(circle, 'bällebad')
        response = self.client.get(reverse('show_circle', args=[circle.name]))
        self.assertContains(response, 'bällebad')
        self.assertEqual(self.client.get(reverse('show_circle', args=['2014-10-24'])).status_code, 404)

    def test_list_circles_links_only_dated_circles(self):
        circle = Circle.objects.collection_bin().open()
        response = self.client.get(reverse('list_circles'))
        self.assertContains(response, reverse('show_circle', args=[circle.name]))
        self.assertNotContains(response, 'None')

    def test_topic_search(self):
        circle = Circle.objects.collection_bin()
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
        circle = Circle.objects.collection_bin().open()
        response = self.client.get(reverse('api-circle-list'))
        self.assertEqual(response.status_code, 200)
        # Opening a circle creates the next collection bin.
        self.assertEqual(len(response.json()), 2)
        response = self.client.get(reverse('api-circle-detail', args=[circle.pk]))
        self.assertEqual(response.json()['date'], circle.date.isoformat())

    def test_current_circle(self):
        self.client.force_login(Member.objects.create(crew_name='smile'))
        response = self.client.get(reverse('api-circle-current-detail'))
        self.assertIsNone(response.json()['opened'])
        circle = Circle.objects.collection_bin().open()
        response = self.client.get(reverse('api-circle-current-detail'))
        self.assertEqual(response.json()['id'], circle.pk)
