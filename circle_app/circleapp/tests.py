"""Tests for the life-cycle rules of circles and topics, and smoke tests for pages and API."""
import re
from datetime import timedelta

from django.contrib.staticfiles import finders
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from circleapp.models import Category, Circle, Guest, Participant, Poll, Subscription, Topic, TopicRelation, Voting
from circleapp.protocol import render_protocol
from members.models import Alien, Member


def add_topic(circle, headline, selection='accepted'):
    return Topic.objects.create(circle=circle, headline=headline, email='x@c-base.org', selection=selection)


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


class SelectionTests(TestCase):
    def test_undecided_topics_block_the_opening(self):
        circle = Circle.objects.collection_bin()
        topic = add_topic(circle, 'a', selection='proposed')
        with self.assertRaises(ValidationError):
            circle.open()
        topic.select('declined')
        circle.open()
        with self.assertRaises(ValidationError):
            topic.open_topic()  # declined topics are not discussed

    def test_postponed_topics_are_copied_into_the_next_collection_bin(self):
        circle = Circle.objects.collection_bin()
        category = Category.objects.create(name='infrastruktur')
        topic = add_topic(circle, 'bällebad', selection='proposed')
        topic.category, topic.past_deadline = category, True
        topic.select('postponed')
        topic.select('accepted')  # decisions can be changed before the opening
        topic.select('postponed')
        circle.open()
        copy = Circle.objects.upcoming().topics.get()
        self.assertEqual((copy.headline, copy.category, copy.selection, copy.past_deadline),
                         ('bällebad', category, 'proposed', False))
        relation = TopicRelation.objects.get()
        self.assertEqual((relation.topic_from, relation.topic_to, relation.relation), (copy, topic, 1))

    def test_postponing_during_the_session_and_at_closing(self):
        circle = Circle.objects.collection_bin()
        first, second, third = (add_topic(circle, name) for name in 'abc')
        circle.open()
        first.select('postponed')
        with self.assertRaises(ValidationError):
            first.select('accepted')  # final once the circle is ongoing
        second.open_topic()
        with self.assertRaises(ValidationError):
            second.select('postponed')  # already in discussion
        second.close_topic()
        circle.close()
        third.refresh_from_db()
        self.assertEqual(third.selection, 'postponed')  # accepted but never discussed
        self.assertEqual(set(Circle.objects.upcoming().topics.values_list('headline', flat=True)), {'a', 'c'})
        with self.assertRaises(ValidationError):
            third.select('accepted')

    def test_past_deadline_is_marked(self):
        circle = Circle.objects.collection_bin()
        member = Member.objects.create_user('riot', email='riot@c-base.org')
        self.assertFalse(Topic.create(member, 'pünktlich').past_deadline)
        circle.proposal_deadline = timezone.now() - timedelta(hours=1)
        circle.save()
        self.assertTrue(Topic.create(member, 'zu spät').past_deadline)

    def test_voting_counts_who_attended_when_it_was_held(self):
        circle = Circle.objects.collection_bin().open()
        now = timezone.now()
        present = Participant.objects.create(circle=circle,
                                             member=Member.objects.create_user('a', is_circle_member=True))
        Participant.objects.create(circle=circle, member=Member.objects.create_user('b', is_circle_member=True),
                                   check_in=now + timedelta(minutes=30))
        voting = Voting.objects.create(topic=add_topic(circle, 'x'), proposal='p', positive=1, held=now)
        self.assertEqual(voting.expected_votes, 1)
        self.assertTrue(voting.is_valid)
        present.check_out = now + timedelta(hours=1)  # leaving later does not change the past
        present.save()
        self.assertTrue(voting.is_valid)
        voting.held = now + timedelta(minutes=45)
        self.assertEqual(voting.expected_votes, 2)
        self.assertFalse(voting.is_valid)


@override_settings(CIRCLE_MAILING_LIST='crew@c-base.org')
class WorkflowTests(TestCase):
    """One whole circle, clicked through the way people would do it."""

    def setUp(self):
        self.cketti = Member.objects.create_user('cketti', is_circle_member=True, email='cketti@c-base.org')
        self.ijon = Member.objects.create_user('ijon', is_circle_member=True)
        self.xen = Member.objects.create_user('xen')
        self.riot = Member.objects.create_user('riot', email='riot@c-base.org')
        self.category = Category.objects.create(name='infrastruktur')

    def post(self, name, *args, user=None, **data):
        self.client.force_login(user or self.cketti)
        return self.client.post(reverse(name, args=args), data, follow=True)

    def propose(self, headline, **data):
        response = self.post('propose_topic', user=self.riot, headline=headline, email='riot@c-base.org', **data)
        self.assertContains(response, 'dein topic ist vorgeschlagen')
        return Topic.objects.get(headline=headline)

    def test_whole_circle(self):
        # A subscriber for one category and one for everything.
        Subscription.objects.create(member=self.xen, email='xen@c-base.org').categories.add(self.category)
        Subscription.objects.create(member=self.ijon, email='ijon@c-base.org')

        # Collection phase: proposals, one of them after the deadline.
        ball = self.propose('bällebad', category=self.category.pk, description='wir brauchen eins')
        self.assertEqual({m.to[0] for m in mail.outbox}, {'xen@c-base.org', 'ijon@c-base.org'})
        self.assertIn('/topic/{}'.format(ball.uuid), mail.outbox[0].body)
        mail.outbox.clear()
        euro = self.propose('euroshizzle')
        self.assertEqual([m.to[0] for m in mail.outbox], ['ijon@c-base.org'])  # not in xen's category
        self.post('plan_circle', scheduled='2026-12-01',
                  proposal_deadline=(timezone.localtime() - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'))
        self.assertTrue(Circle.objects.upcoming().deadline_passed)
        late = self.propose('zu spät')
        self.assertTrue(late.past_deadline)
        self.assertContains(self.client.get(reverse('current_circle')), 'PAST-DEADLINE PROPOSAL')
        duplicate = self.post('propose_topic', user=self.riot, headline='bällebad', email='riot@c-base.org')
        self.assertContains(duplicate, 'schon vorgeschlagen')

        # Opening phase: attendance, roles, selection.
        for member, role in ((self.cketti, 'mod'), (self.xen, 'writer'), (self.ijon, '')):
            self.post('add_participant', member=member.pk, role=role)
        self.post('add_guest', first_name='bernd')
        self.assertContains(self.post('open_circle'), 'erst müssen alle topics')
        self.post('select_topic', ball.uuid, selection='accepted')
        self.post('select_topic', euro.uuid, selection='accepted')
        self.post('select_topic', late.uuid, selection='postponed')
        self.assertContains(self.post('open_circle'), 'läuft')
        circle = Circle.objects.ongoing()
        self.assertEqual(Circle.objects.upcoming().topics.get().headline, 'zu spät')

        # Meeting phase: xen is transcript writer and may run the topics although no circle-member.
        self.post('open_topic', ball.uuid, user=self.xen)
        self.assertContains(self.post('open_topic', euro.uuid), 'bereits ein topic in diskussion')
        self.post('save_protocol', ball.uuid, user=self.xen, protocol='alle wollen ein bällebad.', version=0)
        # A second writer saves an outdated copy: nothing is overwritten.
        response = self.post('save_protocol', ball.uuid, protocol='veralteter stand', version=0)
        self.assertContains(response, 'inzwischen von jemand anderem gespeichert')
        self.assertContains(response, 'veralteter stand')
        ball.refresh_from_db()
        self.assertEqual(ball.protocol, 'alle wollen ein bällebad.')
        # ijon leaves, riot arrives late; only one circle-member is left for the voting.
        self.post('change_participant', circle.participants.get(member=self.ijon).pk, 'checkout')
        self.post('add_participant', member=self.riot.pk, role='')
        response = self.post('save_voting', ball.uuid, **{
            'voting-proposal': 'c-base kauft ein bällebad', 'voting-positive': 2, 'voting-negative': 0,
            'voting-abstentions': 0})
        self.assertContains(response, 'ACHTUNG: 2 stimmen bei 1 anwesenden circle-membern')
        ball.refresh_from_db()
        self.assertTrue(ball.locked)  # the voting closed the topic
        self.assertContains(self.post('save_poll', ball.uuid, **{'poll-proposal': 'x', 'poll-outcome': 1}),
                            'entweder eine abstimmung oder ein meinungsbild')

        self.post('open_topic', euro.uuid)
        self.post('save_poll', euro.uuid, **{'poll-proposal': 'ist das wichtig?', 'poll-outcome': 2})
        euro.refresh_from_db()
        self.assertEqual((euro.kind, euro.locked), ('poll', True))

        # Closing phase: corrections are still possible, and a test mail.
        self.post('save_voting', ball.uuid, **{
            'voting-proposal': 'c-base kauft ein bällebad', 'voting-positive': 1, 'voting-negative': 0,
            'voting-abstentions': 0})
        self.assertTrue(ball.voting.is_valid)
        self.assertEqual(Voting.objects.count(), 1)
        self.post('save_protocol', ball.uuid, protocol='alle wollen ein bällebad.\nfarbe: bunt.', version=1)
        mail.outbox.clear()
        self.assertContains(self.post('send_protocol', circle.name, target='me'), 'test-mail an cketti@c-base.org')
        self.assertIn('ENTWURF', mail.outbox[0].body)
        self.assertContains(self.post('send_protocol', circle.name, target='list'), 'erst an die liste')

        # Formal closing: nothing can be changed any more.
        self.assertContains(self.post('close_circle'), 'sammelt topics')  # the next collection bin is current now
        circle.refresh_from_db()
        self.assertTrue(circle.over)
        response = self.post('save_protocol', ball.uuid, protocol='nachträglich geändert', version=2)
        self.assertContains(response, 'kann nur bearbeitet werden')
        response = self.post('save_voting', ball.uuid, **{'voting-proposal': 'x', 'voting-positive': 9,
                                                         'voting-negative': 0, 'voting-abstentions': 0})
        self.assertContains(response, 'kann nur bearbeitet werden')
        self.assertContains(self.post('change_participant', circle.participants.first().pk, 'checkout'),
                            'der circle ist geschlossen')
        ball.refresh_from_db()
        self.assertEqual((ball.protocol, ball.voting.positive), ('alle wollen ein bällebad.\nfarbe: bunt.', 1))
        page = self.client.get(reverse('show_topic', args=[ball.uuid]))
        self.assertNotContains(page, '<textarea')

        # The protocol.
        mail.outbox.clear()
        self.assertContains(self.post('send_protocol', circle.name, target='list'), 'an crew@c-base.org gesendet')
        self.assertEqual(mail.outbox[0].to, ['crew@c-base.org'])
        body = mail.outbox[0].body
        self.assertEqual(body, self.client.get(reverse('show_protocol', args=[circle.name])).content.decode())
        for expected in (
            'circle-protokoll vom ' + circle.name,
            'moderator:     cketti',
            'protokoll:     xen',
            'circle-member: ijon',
            'member:        riot',
            'aliens:        Bernd',
            '1. bällebad (abstimmung)',
            'eingereicht von riot, kategorie infrastruktur',
            '   alle wollen ein bällebad.\n   farbe: bunt.',
            'pro 1 / contra 0 / enthaltung 0 -> angenommen',
            'ijon geht --',
            'riot kommt --',
            '2. euroshizzle (meinungsbild)',
            'ergebnis: neutral',
            '* zu spät (vertagt)',
        ):
            self.assertIn(expected, body)
        self.assertNotIn('ENTWURF', body)
        self.assertNotIn('abweichungen', body)
        # Attendance changes stand between the topics they happened between.
        self.assertLess(body.index('1. bällebad'), body.index('ijon geht'))
        self.assertLess(body.index('riot kommt'), body.index('2. euroshizzle'))
        circle.refresh_from_db()
        self.assertIsNotNone(circle.protocol_sent)

    def test_rule_deviations_are_in_the_protocol(self):
        circle = Circle.objects.collection_bin()
        late = add_topic(circle, 'zu spät')
        late.past_deadline = True
        late.save()
        Participant.objects.create(circle=circle, member=self.cketti)
        circle.open()
        late.open_topic()
        Voting.objects.create(topic=late, proposal='p', positive=3)
        late.close_topic()
        circle.close()
        _subject, body = render_protocol(circle)
        for expected in ('abweichungen von den regeln', 'keinen moderator', 'keinen protokollanten',
                         'nach der deadline eingereicht', 'PAST-DEADLINE PROPOSAL',
                         'ACHTUNG: 3 stimmen bei 1 anwesenden circle-membern'):
            self.assertIn(expected, body)

    def test_ordinary_members_can_not_run_the_circle(self):
        topic = add_topic(Circle.objects.collection_bin(), 'a', selection='proposed')
        for name, args, data in (
            ('open_circle', (), {}), ('close_circle', (), {}), ('plan_circle', (), {}),
            ('add_participant', (), {'member': self.riot.pk}), ('add_guest', (), {'first_name': 'x'}),
            ('select_topic', (topic.uuid,), {'selection': 'accepted'}), ('open_topic', (topic.uuid,), {}),
            ('save_protocol', (topic.uuid,), {'protocol': 'x'}), ('relate_topic', (topic.uuid,), {}),
        ):
            with self.subTest(view=name):
                self.assertEqual(self.post(name, *args, user=self.riot, **data).status_code, 403)
        page = self.client.get(reverse('current_circle'))
        self.assertNotContains(page, 'circle eröffnen')
        self.assertContains(page, 'hx-trigger="every 5s"')  # watchers get live updates instead
        self.assertEqual(self.client.get(reverse('open_circle')).status_code, 405)

    def test_relations(self):
        circle = Circle.objects.collection_bin()
        old, new = add_topic(circle, 'alt'), add_topic(circle, 'neu')
        response = self.post('relate_topic', new.uuid, relation=3, topic_to=old.pk)
        self.assertContains(response, 'hebt auf')
        self.assertContains(self.client.get(reverse('show_topic', args=[old.uuid])), 'neu')
        self.assertContains(self.post('relate_topic', new.uuid, relation=3, topic_to=new.pk), 'geht nicht')

    def test_subscription(self):
        self.client.force_login(self.riot)
        self.assertContains(self.client.get(reverse('subscription')), 'riot@c-base.org')
        response = self.client.post(reverse('subscription'), {'email': 'riot@example.org'})
        self.assertContains(response, 'nur @c-base.org-adressen')
        self.client.post(reverse('subscription'), {'email': 'riot@c-base.org', 'categories': [self.category.pk]})
        self.assertEqual(list(self.riot.subscription.categories.all()), [self.category])
        self.client.post(reverse('subscription'), {'unsubscribe': '1'})
        self.assertFalse(Subscription.objects.exists())

    def test_attendance_list(self):
        self.post('add_participant', member=self.ijon.pk, role='')
        participant = Participant.objects.get()
        self.assertIsNone(participant.check_in)  # there from the start
        self.assertContains(self.post('add_participant', member=self.ijon.pk, role=''), 'steht schon auf der liste')
        self.post('change_participant', participant.pk, 'role', role='writer')
        self.assertEqual(Participant.objects.get().role, 'writer')
        self.assertContains(self.post('change_participant', participant.pk, 'checkout'), 'geht gerade nicht')
        self.post('add_guest', first_name='bernd')
        self.post('change_guest', Guest.objects.get().pk, 'remove')
        self.assertFalse(Guest.objects.exists())
        self.post('open_circle')
        self.assertContains(self.post('change_participant', participant.pk, 'remove'), 'nur noch aus- und einchecken')
        self.post('change_participant', participant.pk, 'checkout')
        self.assertIsNotNone(Participant.objects.get().check_out)
        self.post('change_participant', participant.pk, 'checkin')
        self.assertIsNone(Participant.objects.get().check_out)
