"""The carbon-units: members of c-base (who can log in) and aliens (who can not)."""
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

ALIEN_COMPATIBILITY_CHOICES = (
    ('dunno', 'The general compatibility of this alien is undecided.'),
    ('compat', 'This alien is generally compatible.'),
    ('incomp', 'This alien has seemed generally incompatible.'),
)


class MemberManager(BaseUserManager):
    def create_user(self, crew_name, password=None, **extra_fields):
        """Create a member. Without a password the member can only log in through the identity provider."""
        if not crew_name:
            raise ValueError('A member needs a crew name.')
        member = self.model(crew_name=crew_name, **extra_fields)
        member.set_password(password)
        member.save(using=self._db)
        return member

    def create_superuser(self, crew_name, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(crew_name, password, **extra_fields)


class Member(AbstractBaseUser, PermissionsMixin):
    crew_name = models.CharField(max_length=256, unique=True, db_index=True)
    first_name = models.CharField(max_length=64, blank=True)
    last_name = models.CharField(max_length=64, blank=True)
    email = models.EmailField(blank=True, db_index=True)

    is_active = models.BooleanField(default=True)
    # May log in to the admin site.
    is_staff = models.BooleanField(default=False)

    # Roles within c-base. They are meant to mirror the groups of the identity provider.
    is_member = models.BooleanField(default=False, verbose_name='crew member')
    is_circle_member = models.BooleanField(default=False, verbose_name='circle member')
    is_board_member = models.BooleanField(default=False, verbose_name='board member')

    objects = MemberManager()

    USERNAME_FIELD = 'crew_name'

    def __str__(self):
        return self.crew_name


class Alien(models.Model):
    first_name = models.CharField(max_length=64, verbose_name='Given-name')
    last_name = models.CharField(max_length=64, verbose_name='Sir-name', null=True, blank=True)
    organization = models.CharField(max_length=256, null=True, blank=True)
    compatibility = models.CharField(max_length=8, choices=ALIEN_COMPATIBILITY_CHOICES, default='dunno')

    def __str__(self):
        if self.first_name and self.last_name:
            return "{} {}".format(self.first_name.capitalize(), self.last_name.capitalize())
        else:
            return self.first_name.capitalize()
