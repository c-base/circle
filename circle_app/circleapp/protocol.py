"""Generate the written protocol of a circle session as plain text for an e-mail."""
from django.utils import timezone

SELECTION_LABELS = {'declined': 'abgelehnt', 'postponed': 'vertagt'}
POLL_LABELS = {0: 'negativ', 1: 'positiv', 2: 'neutral'}


def clock(when):
    return timezone.localtime(when).strftime('%H:%M') if when else '-'


def names(people):
    return ', '.join(str(person) for person in people) or '-'


def voting_deviation(voting):
    """Describe why the votes do not match the attending circle-members, or return None."""
    if voting.is_valid:
        return None
    return "{} stimmen bei {} anwesenden circle-membern".format(voting.total_votes, voting.expected_votes)


def attendance_events(circle):
    """Arrivals after the formal opening and departures before the formal closing, in order."""
    events = []
    attendees = [(p, p.member) for p in circle.participants.select_related('member')]
    attendees += [(g, g.alien) for g in circle.guests.select_related('alien')]
    for attendance, person in attendees:
        if attendance.check_in and attendance.check_in > circle.opened:
            events.append((attendance.check_in, "{} kommt".format(person)))
        if attendance.check_out:
            events.append((attendance.check_out, "{} geht".format(person)))
    return sorted(events)


def deviations(circle):
    """Everything that breaks the formal rules and therefore has to be made transparent."""
    found = []
    participants = list(circle.participants.select_related('member'))
    if not any(p.role == 'mod' for p in participants):
        found.append("der circle hatte keinen moderator.")
    if not any(p.role == 'writer' for p in participants):
        found.append("der circle hatte keinen protokollanten.")
    for topic in circle.topics.filter(opened__isnull=False).order_by('opened'):
        if topic.past_deadline:
            found.append("topic \"{}\" wurde nach der deadline eingereicht und trotzdem behandelt.".format(
                topic.headline))
        if topic.kind == 'voting':
            deviation = voting_deviation(topic.voting)
            if deviation:
                found.append("abstimmung zu \"{}\": {}.".format(topic.headline, deviation))
    return found


def render_protocol(circle):
    """Return subject and body of the protocol mail for an opened circle."""
    subject = "circle-protokoll vom {}".format(circle.name)
    participants = list(circle.participants.select_related('member'))
    regular = [p.member for p in participants if not p.role]

    lines = [subject, '=' * len(subject), '']
    if not circle.over:
        lines += ['ENTWURF: der circle ist noch nicht geschlossen.', '']
    lines += [
        "beginn:        {}".format(clock(circle.opened)),
        "ende:          {}".format(clock(circle.closed)),
        "moderator:     {}".format(names(p.member for p in participants if p.role == 'mod')),
        "protokoll:     {}".format(names(p.member for p in participants if p.role == 'writer')),
        "circle-member: {}".format(names(m for m in regular if m.is_circle_member)),
        "member:        {}".format(names(m for m in regular if not m.is_circle_member)),
        "aliens:        {}".format(names(g.alien for g in circle.guests.select_related('alien'))),
        '',
    ]

    found = deviations(circle)
    if found:
        lines += ['abweichungen von den regeln', '---------------------------']
        lines += ["* {}".format(deviation) for deviation in found]
        lines += ['']

    lines += ['topics', '------', '']
    events = attendance_events(circle)
    topics = circle.topics.filter(opened__isnull=False).order_by('opened')
    for number, topic in enumerate(topics, start=1):
        # Attendance changes are placed between the topics they happened between.
        while events and events[0][0] <= topic.opened:
            when, text = events.pop(0)
            lines += ["   -- {} {} --".format(clock(when), text), '']

        kind = {'voting': 'abstimmung', 'poll': 'meinungsbild', 'info': 'info-topic'}[topic.kind]
        lines.append("{}. {} ({})".format(number, topic.headline, kind))
        details = "   {} - {}, eingereicht von {}".format(
            clock(topic.opened), clock(topic.closed), topic.applicant or '-')
        if topic.category:
            details += ", kategorie {}".format(topic.category)
        lines.append(details)
        if topic.past_deadline:
            lines.append("   PAST-DEADLINE PROPOSAL")
        lines.append('')
        if topic.protocol.strip():
            lines += ["   {}".format(line).rstrip() for line in topic.protocol.strip().splitlines()]
            lines.append('')
        if topic.kind == 'voting':
            voting = topic.voting
            lines.append("   antrag: {}".format(voting.proposal))
            lines.append("   pro {} / contra {} / enthaltung {} -> {}".format(
                voting.positive, voting.negative, voting.abstentions,
                'angenommen' if voting.accepted else 'abgelehnt'))
            deviation = voting_deviation(voting)
            if deviation:
                lines.append("   ACHTUNG: {}".format(deviation))
            lines.append('')
        elif topic.kind == 'poll':
            lines.append("   meinungsbild: {}".format(topic.poll.proposal))
            lines.append("   ergebnis: {}".format(POLL_LABELS.get(topic.poll.outcome, '-')))
            lines.append('')
    if not topics:
        lines += ['es wurden keine topics behandelt.', '']
    for when, text in events:
        lines += ["   -- {} {} --".format(clock(when), text), '']

    skipped = circle.topics.filter(selection__in=SELECTION_LABELS).order_by('selection', 'headline')
    if skipped:
        lines += ['nicht behandelt', '---------------']
        lines += ["* {} ({})".format(topic.headline, SELECTION_LABELS[topic.selection]) for topic in skipped]
        lines += ['']

    return subject, '\n'.join(lines)
