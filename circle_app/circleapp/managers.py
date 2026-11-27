from django.db import models


class CircleManager(models.Manager):
    def upcoming(self):
        """Return the instance of the upcoming circle session.

        :returns: object    - The upcoming circle session or None.
        """
        return self.filter(opened__isnull=True).first()

    def ongoing(self):
        """Return the instance of the ongoing circle session.

        :returns: object    - The ongoing circle session or None.
        """
        return self.filter(opened__isnull=False, closed__isnull=True).first()

    def over(self):
        """Return a queryset of all past circle sessions."""
        return self.filter(opened__isnull=False, closed__isnull=False)

    def collection_bin(self):
        """Return the upcoming circle session, creating it if there is none yet."""
        circle, _created = self.get_or_create(opened__isnull=True)
        return circle

    def current(self):
        """Return the ongoing circle session, or else the upcoming one."""
        return self.ongoing() or self.collection_bin()


class TopicManager(models.Manager):
    def _of(self, circle):
        return self.all() if circle is None else self.filter(circle=circle)

    def upcoming(self, circle=None):
        """Return the upcoming topics.

        :param circle:  object  - Limit to topics of this circle instance.
        :returns: queryset      - Topics that have not been opened yet.
        """
        return self._of(circle).filter(opened__isnull=True)

    def ongoing(self):
        """Return the ongoing topic.

        :returns: object    - The topic currently in discussion or None.
        """
        return self.filter(opened__isnull=False, closed__isnull=True).first()

    def over(self, circle=None):
        """Return all past (locked) topics.

        :param circle:  object  - Limit to topics of this circle instance.
        :returns: queryset      - Topics that have been opened and closed.
        """
        return self._of(circle).filter(opened__isnull=False, closed__isnull=False)
