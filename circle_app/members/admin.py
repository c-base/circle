from django.contrib import admin

from .models import Alien, Member


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ('crew_name', 'is_member', 'is_circle_member', 'is_board_member', 'is_staff', 'is_active')
    list_filter = ('is_circle_member', 'is_board_member', 'is_staff', 'is_active')
    search_fields = ('crew_name', 'first_name', 'last_name', 'email')
    # Passwords are not edited here; `manage.py changepassword` sets one for local logins.
    exclude = ('password',)
    readonly_fields = ('last_login',)
    filter_horizontal = ('groups', 'user_permissions')


@admin.register(Alien)
class AlienAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'organization', 'compatibility')
    search_fields = ('first_name', 'last_name', 'organization')
