"""
Who may manage a team.

Every "can this user change things in team X?" question in the project
goes through `can_manage_team`, so the rule lives in exactly one place.
"""


def can_manage_team(user, team_id) -> bool:
    """Organizers manage every team; a leader manages only their own team."""
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_organizer:
        return True
    return user.is_leader and team_id is not None and user.team_id == team_id
