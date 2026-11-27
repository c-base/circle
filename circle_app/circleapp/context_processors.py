from .views import get_userlist


def userlist(request):
    """Provide the list of currently logged-in members for the sidebar."""
    if not request.user.is_authenticated:
        return {}
    return {'userlist': get_userlist()}
