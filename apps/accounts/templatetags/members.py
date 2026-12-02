import hashlib

from django import template
from django.urls import reverse

register = template.Library()


@register.inclusion_tag("accounts/_avatar.html")
def avatar(member, size="md"):
    """Render a member's photo, or their initials if they have none.

    Usage: {% load members %}{% avatar member "lg" %}   sizes: sm, md, lg
    """
    url = ""
    if member and member.avatar:
        # The version parameter makes browsers fetch the new photo after a change.
        version = hashlib.sha256(member.avatar.name.encode()).hexdigest()[:10]
        url = f"{reverse('accounts:avatar', args=[member.pk])}?v={version}"
    return {"member": member, "url": url, "size": size if size in {"sm", "md", "lg"} else "md"}
