from django.contrib import admin

from .models import FollowUp, Task


class FollowUpInline(admin.TabularInline):
    model = FollowUp
    extra = 0
    raw_id_fields = ["author"]


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["title", "team", "status", "priority", "due_at"]
    list_filter = ["status", "priority", "team"]
    search_fields = ["title", "description"]
    raw_id_fields = ["created_by"]
    filter_horizontal = ["assignees"]
    inlines = [FollowUpInline]
