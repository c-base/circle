from django.contrib import admin

from .models import Circle, Guest, Participant, Poll, Topic, TopicRelation, Voting


class ParticipantInline(admin.TabularInline):
    model = Participant
    extra = 0


class GuestInline(admin.TabularInline):
    model = Guest
    extra = 0


@admin.register(Circle)
class CircleAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'opened', 'closed')
    inlines = [ParticipantInline, GuestInline]


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ('headline', 'circle', 'applicant', 'created', 'opened', 'closed')
    list_filter = ('circle',)
    search_fields = ('headline',)
    readonly_fields = ('uuid',)


admin.site.register([TopicRelation, Voting, Poll])
