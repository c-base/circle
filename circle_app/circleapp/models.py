"""Dear Front-End Developer

In this module you'll find all models directly regarding the
circle-session, such as Circle, Topic, Voting, etc.

Also take a look at circleapp.managers for convenience access methods to circle
instances.

Note: There is always one upcoming circle session. When formally opening this
      session a new instance will be created on-the-fly to serve as a
      collection bin for new and postponed topics.
"""
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from members.models import Alien, Member

from .managers import CircleManager, TopicManager

CIRCLE_ROLES = (
    ('writer', 'Transcript Writer'),
    ('mod', 'Moderator')
)
POLL_OUTCOMES = (
    (0, 'Negative'),
    (1, 'Positive'),
    (2, 'Neutral'),
)
TOPIC_SELECTIONS = (
    ('proposed', 'Proposed'),
    ('accepted', 'Accepted'),
    ('declined', 'Declined'),
    ('postponed', 'Postponed'),
)
TOPIC_RELATIONS = (
    (0, 'verwandt mit'),
    (1, 'folge-topic von'),
    (2, 'blockiert durch'),
    (3, 'hebt auf'),
)

IS_UPCOMING = Q(opened__isnull=True)
IS_ONGOING = Q(opened__isnull=False, closed__isnull=True)
CLOSED_ONLY_AFTER_OPENED = Q(closed__isnull=True) | Q(opened__isnull=False)


def present_at(queryset, when):
    """Limit participants or guests to those who were present at the given time."""
    return queryset.filter(
        Q(check_in__isnull=True) | Q(check_in__lte=when),
        Q(check_out__isnull=True) | Q(check_out__gt=when),
    )


class Category(models.Model):
    class Meta:
        ordering = ['name']
        verbose_name_plural = 'categories'

    name = models.CharField(max_length=64, unique=True)

    def __str__(self):
        return self.name


class Circle(models.Model):
    class Meta:
        ordering = ['-date']
        constraints = [
            # There is exactly one collection bin and at most one session at a time.
            models.UniqueConstraint(models.Value(True), condition=IS_UPCOMING, name='one_upcoming_circle'),
            models.UniqueConstraint(models.Value(True), condition=IS_ONGOING, name='one_ongoing_circle'),
            models.CheckConstraint(condition=CLOSED_ONLY_AFTER_OPENED, name='circle_closed_only_after_opened'),
        ]

    # The circle takes place on a specific date.
    # There is only one circle on that date
    # The date of the circle is set when the circle is formally opened.
    date = models.DateField(unique=True, db_index=True, null=True, blank=True)

    # A circle is formally opened and closed by timestamp.
    opened = models.DateTimeField(null=True, blank=True)
    closed = models.DateTimeField(null=True, blank=True)

    # While a circle is upcoming, the circle-members may announce when it is
    # planned to take place and until when topics should be proposed.
    scheduled = models.DateField(null=True, blank=True)
    proposal_deadline = models.DateTimeField(null=True, blank=True)

    # When the protocol was sent to the mailing-list.
    protocol_sent = models.DateTimeField(null=True, blank=True)

    objects = CircleManager()

    def __str__(self):
        if self.date:
            return "Circle-{}".format(self.name)
        else:
            return "Upcoming..."

    @property
    def name(self):
        """The date of the circle as YYYY-MM-DD, or None while it is still upcoming."""
        return self.date.strftime('%Y-%m-%d') if self.date else None

    @property
    def upcoming(self):
        """Check if this circle is still upcoming."""
        return bool(not self.opened and not self.closed)

    @property
    def ongoing(self):
        """Is this circle currently ongoing?"""
        return bool(self.opened and not self.closed)

    @property
    def over(self):
        """Check if this circle is closed."""
        return bool(self.opened and self.closed)

    @property
    def deadline_passed(self):
        """Is it too late to propose topics for this circle in time?"""
        return bool(self.proposal_deadline and timezone.now() > self.proposal_deadline)

    def circle_members_present_at(self, when):
        """Participants that are circle-members and were present at the given time."""
        return present_at(self.participants.filter(member__is_circle_member=True), when)

    @property
    def attending_circle_members(self):
        """Participants that are circle-members and are present right now."""
        return self.circle_members_present_at(timezone.now())

    @transaction.atomic
    def open(self):
        """Formally open the circle session.

        Postponed topics are copied over into the new collection bin.
        """
        if not self.upcoming:
            raise ValidationError("nur ein kommender circle kann eröffnet werden.")
        if Circle.objects.ongoing():
            raise ValidationError("es läuft bereits ein circle.")
        if self.topics.filter(selection='proposed').exists():
            raise ValidationError("erst müssen alle topics angenommen, abgelehnt oder vertagt werden.")

        now = timezone.now()
        self.date = timezone.localdate(now)
        self.opened = now
        self.save()

        # Create a new instance to serve as collection bin for topics.
        collection_bin = Circle.objects.collection_bin()
        for topic in self.topics.filter(selection='postponed'):
            topic.copy_to(collection_bin)

        return self

    @transaction.atomic
    def close(self):
        """Formally close the circle session.

        Accepted topics that have not been discussed are postponed.
        """
        if not self.ongoing:
            raise ValidationError("nur ein laufender circle kann geschlossen werden.")
        if self.topics.filter(IS_ONGOING).exists():
            raise ValidationError("es ist noch ein topic in diskussion.")

        for topic in self.topics.filter(selection='accepted', opened__isnull=True):
            topic.select('postponed')

        self.closed = timezone.now()
        self.save()
        return self


class Participant(models.Model):
    circle = models.ForeignKey(Circle, related_name='participants', on_delete=models.CASCADE)
    member = models.ForeignKey(Member, related_name='participations', on_delete=models.PROTECT)
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)

    # Participants may have a special role assigned to them.
    role = models.CharField(max_length=16, choices=CIRCLE_ROLES, blank=True, default="")

    def __str__(self):
        return "{} -> {}".format(self.member.crew_name, self.circle.date or "Upcoming...")


class Guest(models.Model):
    circle = models.ForeignKey(Circle, related_name='guests', on_delete=models.CASCADE)
    alien = models.ForeignKey(Alien, related_name='participations', on_delete=models.PROTECT)
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return "{} -> {}".format(self.alien, self.circle.date or "Upcoming...")


class Topic(models.Model):
    class Meta:
        unique_together = ['circle', 'headline']
        ordering = ['-created', 'headline']
        constraints = [
            # There may only exist one open topic at any given point in time.
            models.UniqueConstraint(models.Value(True), condition=IS_ONGOING, name='one_ongoing_topic'),
            models.CheckConstraint(condition=CLOSED_ONLY_AFTER_OPENED, name='topic_closed_only_after_opened'),
        ]

    # A topic is linked to a circle...
    circle = models.ForeignKey(Circle, related_name='topics', on_delete=models.CASCADE)

    # ... an applicant...
    applicant_member = models.ForeignKey(Member, related_name='topic_applications', null=True, blank=True,
                                         on_delete=models.SET_NULL)
    applicant_alien = models.ForeignKey(Alien, related_name='topic_applications', null=True, blank=True,
                                        on_delete=models.SET_NULL)

    # ... a creation timestamp...
    created = models.DateTimeField(auto_now_add=True)

    # ... and a headline.
    headline = models.CharField(max_length=128, db_index=True)

    # The applicant may explain the topic and sort it into a category.
    description = models.TextField(blank=True)
    category = models.ForeignKey(Category, related_name='topics', null=True, blank=True, on_delete=models.SET_NULL)

    # Proposals that came in after the deadline of their circle are marked.
    past_deadline = models.BooleanField(default=False)

    # The circle-members decide whether the topic is discussed.
    selection = models.CharField(max_length=16, choices=TOPIC_SELECTIONS, default='proposed')

    # The written transcript of the discussion. The version counter protects
    # transcript writers from overwriting each other.
    protocol = models.TextField(blank=True)
    protocol_version = models.PositiveIntegerField(default=0)

    # The applicant must provide an e-mail address.
    email = models.EmailField()

    # Some topics have a god-father member which we'll call the sponsor.
    sponsor = models.ForeignKey(Member, related_name='topic_sponsorships', null=True, blank=True,
                                on_delete=models.SET_NULL)

    # A topic is formally opened and closed.
    opened = models.DateTimeField(null=True, blank=True)
    closed = models.DateTimeField(null=True, blank=True)

    # Each topic also has a unique identifier. This comes in handy in several
    # use-cases, such as the pad-url.
    uuid = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)

    objects = TopicManager()

    @classmethod
    def create(cls, applicant, headline, email=None):
        """Create a new, unsaved topic in the collection bin.

        :param applicant:   object  - Instance of Member or Alien model
        :param headline:    str     - Subject of topic
        :param email:       str     - Contact address; defaults to the member's address
        """
        circle = Circle.objects.collection_bin()
        topic = cls(circle=circle, headline=headline, past_deadline=circle.deadline_passed)
        if isinstance(applicant, Member):
            topic.applicant_member = applicant
            topic.email = email or applicant.email
        elif isinstance(applicant, Alien):
            topic.applicant_alien = applicant
            topic.email = email or ''
        else:
            raise TypeError("The applicant must be a Member or an Alien.")
        return topic

    def __str__(self):
        return self.headline

    @property
    def applicant(self):
        """The member or alien who proposed this topic."""
        return self.applicant_member or self.applicant_alien

    @property
    def upcoming(self):
        """Check if this topic is still upcoming."""
        return bool(not self.opened and not self.closed)

    @property
    def ongoing(self):
        """Check if this topic is currently ongoing."""
        return bool(self.opened and not self.closed)

    @property
    def locked(self):
        """Check if this topic has been closed."""
        return bool(self.opened and self.closed)

    @property
    def status(self):
        """Where the topic is in its life-cycle, as shown to the users."""
        if self.locked:
            return 'abgeschlossen'
        if self.ongoing:
            return 'in diskussion'
        return {'proposed': 'vorgeschlagen', 'accepted': 'angenommen', 'declined': 'abgelehnt',
                'postponed': 'vertagt'}[self.selection]

    @property
    def kind(self):
        """How the topic was (or is going to be) closed: 'voting', 'poll' or 'info'."""
        if hasattr(self, 'voting'):
            return 'voting'
        if hasattr(self, 'poll'):
            return 'poll'
        return 'info'

    @property
    def editable(self):
        """Transcript, voting and poll can be edited until the circle is formally closed."""
        return bool(self.opened and self.circle.ongoing)

    def copy_to(self, circle):
        """Put an open copy of this topic into another circle and link it as follow-up."""
        headline = self.headline
        while circle.topics.filter(headline=headline).exists():
            headline = "{} (vertagt)".format(headline[:118])
        copy = Topic.objects.create(
            circle=circle, headline=headline, description=self.description, category=self.category,
            applicant_member=self.applicant_member, applicant_alien=self.applicant_alien, email=self.email,
            sponsor=self.sponsor,
        )
        TopicRelation.objects.create(topic_from=copy, topic_to=self, relation=1)
        return copy

    @transaction.atomic
    def select(self, selection):
        """Accept, decline or postpone this topic (or take the decision back with 'proposed').

        Before the circle is opened the decision can still be changed. Once the
        circle is ongoing, a postponed topic is copied into the collection bin
        right away, which is final.
        """
        if selection not in dict(TOPIC_SELECTIONS):
            raise ValidationError("unbekannte auswahl.")
        if self.opened:
            raise ValidationError("das topic wurde bereits eröffnet.")
        if self.circle.over:
            raise ValidationError("der circle ist geschlossen.")
        if self.circle.ongoing:
            if self.selection != 'accepted' or selection not in ('declined', 'postponed'):
                raise ValidationError("im laufenden circle können angenommene topics nur noch abgelehnt oder "
                                      "vertagt werden.")
            if selection == 'postponed':
                self.copy_to(Circle.objects.collection_bin())

        self.selection = selection
        self.save()
        return self

    def open_topic(self):
        """Formally open this topic."""
        if not self.upcoming:
            raise ValidationError("nur ein noch nicht behandeltes topic kann eröffnet werden.")
        if not self.circle.ongoing:
            raise ValidationError("topics können nur während ihres circles eröffnet werden.")
        if self.selection != 'accepted':
            raise ValidationError("nur angenommene topics können eröffnet werden.")
        if Topic.objects.ongoing():
            raise ValidationError("es ist bereits ein topic in diskussion.")

        self.opened = timezone.now()
        self.save()
        return self

    def close_topic(self):
        """Formally close this topic."""
        if not self.ongoing:
            raise ValidationError("nur ein topic in diskussion kann geschlossen werden.")

        self.closed = timezone.now()
        self.save()
        return self


class TopicRelation(models.Model):
    class Meta:
        unique_together = ['topic_from', 'topic_to', 'relation']

    topic_from = models.ForeignKey(Topic, related_name='relation_from', on_delete=models.CASCADE)
    topic_to = models.ForeignKey(Topic, related_name='relation_to', on_delete=models.CASCADE)
    relation = models.IntegerField(choices=TOPIC_RELATIONS, null=True, blank=True)

    def __str__(self):
        return "{} -> {}".format(self.topic_from, self.topic_to)

    def clean(self):
        super().clean()

        if self.topic_from_id and self.topic_from_id == self.topic_to_id:
            raise ValidationError("ein topic hängt immer mit sich selbst zusammen.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Voting(models.Model):
    # A voting is always connected to one and only one topic...
    topic = models.OneToOneField(Topic, related_name='voting', on_delete=models.CASCADE)

    # ... has a formal proposal...
    proposal = models.CharField(max_length=1024, db_index=True)

    # ... and a number of votes.
    positive = models.PositiveIntegerField(default=0)
    negative = models.PositiveIntegerField(default=0)
    abstentions = models.PositiveIntegerField(default=0)

    # When the voting was held; decides which circle-members count as attending.
    held = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.proposal

    @classmethod
    def create(cls, topic, proposal):
        """Create a new, unsaved voting without any votes."""
        return cls(
            topic=topic,
            proposal=proposal,
        )

    @property
    def total_votes(self):
        return self.positive + self.negative + self.abstentions

    @property
    def expected_votes(self):
        """The number of circle-members that attended when the voting was held."""
        return self.topic.circle.circle_members_present_at(self.held).count()

    @property
    def is_valid(self):
        """Do the votes sum up to the number of attending circle-members?"""
        return self.total_votes == self.expected_votes

    @property
    def accepted(self):
        """The proposal is accepted with more votes in favour than against."""
        return self.positive > self.negative


class Poll(models.Model):
    # A poll is always connected to one and only one topic...
    topic = models.OneToOneField(Topic, related_name='poll', on_delete=models.CASCADE)

    # ... has a formal proposal...
    proposal = models.CharField(max_length=1024, db_index=True)

    # ... and an outcome, once it has been held.
    outcome = models.IntegerField(choices=POLL_OUTCOMES, null=True, blank=True)

    def __str__(self):
        return self.proposal

    @classmethod
    def create(cls, topic, proposal):
        """Create a new, unsaved poll without an outcome."""
        return cls(
            topic=topic,
            proposal=proposal,
        )


class Subscription(models.Model):
    """A member who wants to be told about incoming topic proposals by e-mail."""
    member = models.OneToOneField(Member, related_name='subscription', on_delete=models.CASCADE)
    email = models.EmailField()

    # Without any category the member is told about every proposal.
    categories = models.ManyToManyField(Category, related_name='subscriptions', blank=True)

    def __str__(self):
        return self.email

    def clean(self):
        super().clean()
        domain = '@' + settings.SUBSCRIPTION_EMAIL_DOMAIN
        if self.email and not self.email.lower().endswith(domain):
            raise ValidationError({'email': "es sind nur {}-adressen möglich.".format(domain)})

    def wants(self, topic):
        categories = list(self.categories.all())
        return not categories or topic.category in categories
