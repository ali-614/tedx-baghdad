"""
Who may add or edit members.

  * Organizers add and edit anyone (any role, any team).
  * Team leaders add volunteers to their own team and edit the volunteers
    of their own team. They cannot change roles, teams or other leaders.
  * Only a superuser may edit a superuser (protects the Django admin).
  * Everyone edits their own profile on the "My profile" page.
"""

from .models import Role, User


def can_add_members(user) -> bool:
    return user.is_organizer or user.is_leader


def can_edit_member(user, member: User) -> bool:
    if not user.is_authenticated:
        return False
    if member.is_superuser and not user.is_superuser:
        return False  # only a superuser may change a superuser
    if user.is_organizer:
        return True
    return (
        user.is_leader
        and member.role == Role.VOLUNTEER
        and member.team_id is not None
        and member.team_id == user.team_id
    )
