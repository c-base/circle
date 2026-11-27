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
TOPIC_RELATIONS = (
    (0, 'related to'),
    (1, 'follow-up of'),
    (2, 'blocked by'),
    (3, 'overrules'),
)

IS_UPCOMING = Q(opened__isnull=True)
IS_ONGOING = Q(opened__isnull=False, closed__isnull=True)
CLOSED_ONLY_AFTER_OPENED = Q(closed__isnull=True) | Q(opened__isnull=False)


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
    def attending_circle_members(self):
        """Participants that are circle-members and have not checked out."""
        return self.participants.filter(member__is_circle_member=True, check_out__isnull=True)

    @transaction.atomic
    def open(self):
        """Formally open the circle session."""
        if not self.upcoming:
            raise ValidationError("Only an upcoming circle can be opened.")
        if Circle.objects.ongoing():
            raise ValidationError("There is already an ongoing circle.")

        now = timezone.now()
        self.date = timezone.localdate(now)
        self.opened = now
        self.save()

        # Create a new instance to serve as collection bin for topics.
        Circle.objects.collection_bin()

        return self

    def close(self):
        """Formally close the circle session."""
        if not self.ongoing:
            raise ValidationError("Only an ongoing circle can be closed.")
        if self.topics.filter(IS_ONGOING).exists():
            raise ValidationError("There is still a topic in discussion.")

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
        topic = cls(circle=Circle.objects.collection_bin(), headline=headline)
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

    def open_topic(self):
        """Formally open this topic."""
        if not self.upcoming:
            raise ValidationError("Only an upcoming topic can be opened.")
        if not self.circle.ongoing:
            raise ValidationError("Topics can only be opened during their circle session.")
        if Topic.objects.ongoing():
            raise ValidationError("There is already a topic in discussion.")

        self.opened = timezone.now()
        self.save()
        return self

    def close_topic(self):
        """Formally close this topic."""
        if not self.ongoing:
            raise ValidationError("Only a topic in discussion can be closed.")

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

        if self.topic_from == self.topic_to:
            raise ValidationError("A topic is always related to itself!")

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
    def is_valid(self):
        """Do the votes sum up to the number of attending circle-members?"""
        total_votes = self.positive + self.negative + self.abstentions
        return total_votes == self.topic.circle.attending_circle_members.count()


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
