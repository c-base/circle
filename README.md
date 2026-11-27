circle-app
==========

circle management and standardized protocol generation app

Request For Comments
====================

## Abstract

The circle-app is a web-application. It's primary focus is to provide a rich tool-set for organizing and running the
circle-event, as well as generating written transcript protocols of circle-events in standardized output formats.

The circle-app must help the circle-members organize the circle-event by providing useful and convenient
tool-chains, while not limiting the circle-members in their decisions how any special edge-case may be handled. Even
the possibility to overrule the fundamental rule-set of the formal protocol, must be possible under any circumstances.
However, breaking the formal rules must be made explicitly transparent within the end-result protocol and thus in any of
its standardized output formats.

The primary focus for the standardized output formats should be the generation of an e-mail body. This e-mail body
should be primarily designed to be sent to e.g. the mailing-list and should be targeted towards regular c-base members.
This means, it should be readable, clearly arranged and breaks from the rules should be made explicitly transparent.
Even members who do not know the formal protocol of the circle-event should intuitively be able to understand the
transcript protocol and its abstract outcomes.

The circle-app must provide search-ability wherever it makes sense. It also should provide abstract ways of
inter-connecting topics, such as follow-ups, abolishments, nullifications and others - making such relations easily
reachable from one another.

## Life-Cycles

### Circle Phasing

Let's talk about the life-cycle of a circle-event.

#### Collection phase

There is always exactly one upcoming circle-event. This event serves as topic collection bin (see: Topic Proposal
Phase).

#### Opening phase

The initial participation-list is created, transcript writers and moderator are selected and the formal list of topics
is selected. Finally, the circle-meeting is formally opened by the moderator.

At this point the date of the circle, as well as the timestamp of the formal opening, are written into the circle-event.
In the same moment a new upcoming circle-event is initialized as a collection bin for the upcoming meeting.

#### Meeting Phase

The circle-meeting takes place and goes through all the formally selected topics (see: Topic Phasing for the
life-cycles of topics).

#### Closing phase

The circle eventually reaches the point, where all topics have been discussed.

At this point the transcript writers have a last chance to edit the entire protocol. They should be able to edit
anything - such as text, votings, results, timestamps, etc. They should also be able to generate test outputs or
send test-mails to themselves while finalizing the protocol in this phase.

The circle ends when the moderator formally closes the event. At this point the entire protocol should be made
persistent in the database and unchangeable through the front-end.

There is now no more open circle-event in the database, thus the collection bin now may be formally opened at any time.

### Topic Phasing

Let's talk about the life-cycle of a topic.

#### Proposal Phase

Any carbon-unit can propose a topic for the next circle-event and when doing so should receive explicit instructions on
the further steps to take for pushing the topic towards a formal voting. These instructions should also include the
standard info-foobar, such as for instance the c-base video-/audio-recording policy.

A topic may be proposed at any given point in time. However, there should be a dead-line for topics. Proposals past that
dead-line should be explicitly marked as PAST-DEADLINE PROPOSAL and should be postponed to the next circle-meeting by
the circle-members (see: Circle Opening Phase).

It should be made possible to un-/subscribe to incoming proposals with an @c-base.org e-mail address. It should be made
possible to filter such subscriptions to only certain categories of topics.

New proposals are linked to the collection bin (see: Circle Collection Phase).

#### Selection Phase

During the opening phase of the circle-event, the topics for the event are formally selected upon. They may be either
accepted, declined or postponed.

* When a proposal is accepted it goes into discussion phase.
* When a proposal is declined it will be closed.
* When a proposal is postponed it is closed and an open copy of the proposal is copied over into the topic collection
  bin.

#### Discussion Phase

The discussion phase starts when the timestamp of the formal opening is written into the topic. There may only exist
one open topic at any given point in time.

During the discussion phase the transcript writers create a written protocol of the discussion. The interface should
behave like an etherpad text-area.

During discussion phase a topic may be closed, proposed for voting or proposed for a general poll.

* When a topic is closed without voting or poll, it would probably be called info-topic and explicitly mark as such.
* When a topic is proposed for voting it goes into voting phase.
* When a topic is proposed for general poll it goes into poll phase.

#### Voting Phase

This phase starts when a transcript writer creates a voting for a topic. The voting and its outcomes should be formally
and logically correct or explicitly and transparently marked if otherwise.

Every voting has a formal proposal. The number of votes should sum up to the number of attending circle-members or be
explicitly and transparently marked if otherwise.

Circle-members can vote for either pro, contra or neutral.

The successful voting automatically closes the topic.

#### Poll Phase

This phase starts when a transcript writer creates a poll for a topic.

Any attending member can participate in a general poll and vote for either pro, contra or neutral.

The successful poll automatically closes the topic.

#### Closing Phase

The timestamp of the formal closing is written to the database. This leaves no open topic allowing for another topic to
be formally opened.

## Attendance

During the opening phase of a circle-event an attendance-list is compiled. This list splits all attendees into
categories. There are aliens, members, circle-members, transcript-writers and the moderator.

Once the circle-event has been formally opened the attendance list should be persisted. Attendees showing up after
formal opening or leaving before formal closing should be stored in two separate lists together with human-readable
timestamps. If they come and go several times, the two timestamps should range from the first check-in all the way until
the last check-out.

Un-/Presence should also be transparently marked within the transcript protocol chronology - as in: between what two
topics, did the change in attendance occur.

## Running

Configuration is read from environment variables; `.env.example` lists all of them.

### Container

The stack consists of the Django app (gunicorn) and PostgreSQL. TLS is expected to be terminated by a reverse proxy
that forwards to `127.0.0.1:$APP_PORT` and sets the `X-Forwarded-Proto` header.

    git submodule update --init
    cp .env.example .env        # and fill in the values
    docker compose up -d --build

Database migrations are applied on every start of the app container. `GET /healthz` reports whether the app is up and
reaches its database.

For development with debug mode and auto-reload:

    docker compose -f compose.yaml -f compose.dev.yaml up --build

Backup and restore of the database:

    docker compose exec -T db pg_dump -U circle circle > circle.sql
    docker compose exec -T db psql -U circle circle < circle.sql

### Without a container

Needs [uv](https://docs.astral.sh/uv/). Without `DATABASE_URL` a local SQLite file is used.

    git submodule update --init
    uv sync
    cd circle_app
    DJANGO_DEBUG=1 uv run manage.py migrate
    DJANGO_DEBUG=1 uv run manage.py test
    DJANGO_DEBUG=1 uv run manage.py runserver

## Development

The code lives in `circle_app/`:

* `circle/` – project configuration: settings (all from environment variables) and URLs.
* `members/` – who takes part: `Member` (can log in, has the roles circle-member and board-member) and `Alien`.
* `circleapp/` – everything about the circle session:
    * `models.py` – `Circle`, `Topic`, `Participant`, `Guest`, `Voting`, `Poll`, `TopicRelation`, `Category`,
      `Subscription`. The life-cycle rules of this document are methods here (`Circle.open()`, `Circle.close()`,
      `Topic.select()`, `Topic.open_topic()`, `Topic.close_topic()`); they raise `ValidationError` when a rule would
      be broken, and the database enforces the most important ones as constraints.
    * `managers.py` – convenience access: `Circle.objects.current()`, `.ongoing()`, `.upcoming()`,
      `.collection_bin()`, `.over()`; `Topic.objects.ongoing()`, `.upcoming(circle)`, `.over(circle)`.
    * `views.py` – pages and actions. Every change is a POST to a view wrapped in `@action`.
    * `protocol.py` – the protocol as e-mail text; `notifications.py` – outgoing mail.
    * `templates/` – Django templates with Bootstrap 5 (`static/c-base-bootstrap`, a git submodule) and
      [htmx](https://htmx.org) (`static/vendor/`). There is no JavaScript build step.

There is always exactly one upcoming circle: the collection bin for new and postponed topics. Formally opening it
creates the next one.

Checks that also run in CI (`.github/workflows/ci.yml`):

    uv run ruff check .
    cd circle_app
    DJANGO_DEBUG=1 uv run manage.py test
    DJANGO_DEBUG=1 uv run manage.py makemigrations --check --dry-run

Dependabot (`.github/dependabot.yml`) proposes updates for Python packages, container images, GitHub Actions and the
theme submodule every week. htmx is a single vendored file and has to be replaced by hand.

### Logging in without the identity provider

Create a local account with a password and log in with it. The account may also use the admin site at `/admin/`.

    DJANGO_DEBUG=1 uv run manage.py createsuperuser
    docker compose exec app python manage.py createsuperuser    # in the container
