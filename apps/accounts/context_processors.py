def pending_signups(request):
    """Number of sign-up requests shown next to "Sign-ups" in the navbar for leaders/organizers."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not (user.is_leader or user.is_organizer):
        return {}
    from .signup import reviewable_signups

    return {"pending_signups_count": reviewable_signups(user).count()}
