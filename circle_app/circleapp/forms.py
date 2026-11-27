from django import forms
from django.contrib.auth import authenticate

from .models import Circle, Poll, Subscription, Topic, TopicRelation, Voting


class LoginForm(forms.Form):
    username = forms.CharField(max_length=255)
    password = forms.CharField(max_length=255, widget=forms.PasswordInput)
    user_cache = None

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        if not username or not password:
            # The field errors already tell what is missing.
            return self.cleaned_data
        self.user_cache = authenticate(username=username, password=password)
        if self.user_cache is None:
            raise forms.ValidationError('No such username/password exists.')
        elif not self.user_cache.is_active:
            raise forms.ValidationError('This account has been blocked.')
        return self.cleaned_data

    def get_user(self):
        return self.user_cache


class TopicForm(forms.ModelForm):
    class Meta:
        model = Topic
        fields = ['headline', 'category', 'description', 'email']
        labels = {'headline': 'topic', 'category': 'kategorie', 'description': 'worum geht es?',
                  'email': 'e-mail für rückfragen'}
        widgets = {'description': forms.Textarea(attrs={'rows': 6})}

    def __init__(self, *args, circle, **kwargs):
        super().__init__(*args, **kwargs)
        self.circle = circle

    def clean_headline(self):
        headline = self.cleaned_data['headline'].strip()
        if self.circle.topics.filter(headline=headline).exists():
            raise forms.ValidationError('dieses topic ist für den nächsten circle schon vorgeschlagen.')
        return headline


class PlanForm(forms.ModelForm):
    class Meta:
        model = Circle
        fields = ['scheduled', 'proposal_deadline']
        labels = {'scheduled': 'geplant für', 'proposal_deadline': 'deadline für topics'}
        widgets = {
            'scheduled': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'proposal_deadline': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        }


class VotingForm(forms.ModelForm):
    class Meta:
        model = Voting
        fields = ['proposal', 'positive', 'negative', 'abstentions']
        labels = {'proposal': 'antrag', 'positive': 'pro', 'negative': 'contra', 'abstentions': 'enthaltung'}


class PollForm(forms.ModelForm):
    outcome = forms.TypedChoiceField(label='ergebnis', coerce=int,
                                     choices=((1, 'positiv'), (0, 'negativ'), (2, 'neutral')))

    class Meta:
        model = Poll
        fields = ['proposal', 'outcome']
        labels = {'proposal': 'frage'}


class RelationForm(forms.ModelForm):
    class Meta:
        model = TopicRelation
        fields = ['relation', 'topic_to']
        labels = {'relation': 'dieses topic ist', 'topic_to': 'topic'}

    def __init__(self, *args, topic, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.topic_from = topic
        self.fields['relation'].required = True
        self.fields['topic_to'].queryset = Topic.objects.exclude(pk=topic.pk).select_related('circle')
        self.fields['topic_to'].label_from_instance = lambda other: "{} ({})".format(
            other.headline, other.circle.name or 'kommender circle')


class SubscriptionForm(forms.ModelForm):
    class Meta:
        model = Subscription
        fields = ['email', 'categories']
        labels = {'email': 'e-mail', 'categories': 'nur diese kategorien (keine auswahl = alle)'}
        widgets = {'categories': forms.CheckboxSelectMultiple}
